"""Polite, retrying HTTP layer with a browser TLS fingerprint.

Rightmove sits behind a CDN that fingerprints TLS.  Plain ``requests`` is
usually refused even with a correct User-Agent, so this module prefers
``curl_cffi`` with a Chrome impersonation profile and only falls back to
``httpx`` when ``curl_cffi`` is not installed.

Requests are serialised through a lock with a jittered delay, because the
fastest way to get blocked is to send twenty requests at once.

Every response body can be recorded to a corpus directory (``--capture``) for
offline replay; see :mod:`rightmove.capture`.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from .config import Settings
from .errors import BlockedError, FetchError

log = logging.getLogger(__name__)

#: Markers that mean "this is a block page, not data".
BLOCK_MARKERS = (
    "pardon our interruption",
    "access denied",
    "captcha",
    "unusual traffic",
    "request blocked",
    "error 54113",
    "<title>403 forbidden</title>",
    "verify you are a human",
    "enable javascript and cookies",
)

#: Longest Retry-After a run will honour before retrying anyway.
MAX_RETRY_AFTER = 300.0

BROWSER_HEADERS = {
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-GB,en;q=0.9",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}


@dataclass
class Fetched:
    """A response, normalised across the two possible HTTP backends."""

    url: str
    status: int
    text: str
    from_cache: bool = False
    via: str = "direct"

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class _RouteFailed(Exception):
    """One route (direct, reader, proxy) could not serve the page."""

    def __init__(self, status: int, reason: str = ""):
        super().__init__(reason or f"HTTP {status}")
        self.status = status
        self.reason = reason


def _retry_after(headers) -> float | None:
    """Seconds to wait from a ``Retry-After`` header, capped at the maximum."""
    if not headers:
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw is None:
        return None
    try:
        seconds = float(str(raw).strip())
    except ValueError:
        try:
            when = parsedate_to_datetime(str(raw))
        except (TypeError, ValueError, OverflowError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        seconds = (when - datetime.now(timezone.utc)).total_seconds()
    return min(MAX_RETRY_AFTER, max(0.0, seconds))


class HttpClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.Lock()
        # curl_cffi sessions are not safe to use from several threads; detail
        # workers may parse and OCR in parallel, but requests stay serialised.
        self._request_lock = threading.Lock()
        self._next_allowed = 0.0
        self._backend, self._session = self._build_session()
        # Binary assets cannot go through a text reader, so they use a
        # separate proxy session only when one is configured.
        self._proxy_backend = None
        self._proxy_session = None
        if settings.proxy:
            self._proxy_backend, self._proxy_session = self._build_session(
                proxy=settings.proxy
            )

        self._capture = None
        if settings.capture_dir:
            from .capture import CaptureWriter  # local import avoids a cycle

            self._capture = CaptureWriter(settings.capture_dir)
            log.info("capturing every fetched page into %s", settings.capture_dir)

    # -- session ---------------------------------------------------------
    def _build_session(self, proxy: str | None = None):
        headers = {"User-Agent": self.settings.user_agent, **BROWSER_HEADERS}
        if self.settings.engine in {"auto", "curl_cffi"}:
            try:
                from curl_cffi import requests as curl_requests
            except ImportError:
                if self.settings.engine == "curl_cffi":
                    raise FetchError(
                        "RIGHTMOVE_ENGINE=curl_cffi but curl_cffi is not installed; "
                        "run: pip install curl_cffi"
                    )
            else:
                try:
                    session = curl_requests.Session(
                        impersonate=self.settings.impersonate, headers=headers
                    )
                except Exception:  # unknown profile name -> let the lib pick
                    session = curl_requests.Session(impersonate="chrome", headers=headers)
                if proxy:
                    session.proxies = {"http": proxy, "https": proxy}
                log.debug("HTTP backend: curl_cffi (impersonate=%s)", self.settings.impersonate)
                return "curl_cffi", session

        try:
            import httpx
        except ImportError as exc:  # pragma: no cover - dependency error
            raise FetchError("neither curl_cffi nor httpx is installed") from exc

        kwargs: dict[str, Any] = {
            "headers": headers,
            "follow_redirects": True,
            "http2": True,
            "timeout": self.settings.timeout,
        }
        if proxy:
            try:
                client = httpx.Client(proxy=proxy, **kwargs)
            except TypeError:  # httpx < 0.28
                client = httpx.Client(proxies=proxy, **kwargs)
        else:
            client = httpx.Client(**kwargs)
        log.debug("HTTP backend: httpx")
        return "httpx", client

    # -- caching ---------------------------------------------------------
    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.settings.cache_dir / f"{digest}.json"

    def _cache_read(self, url: str) -> Fetched | None:
        if not self.settings.cache:
            return None
        path = self._cache_path(url)
        try:
            payload = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - payload.get("ts", 0) > self.settings.cache_ttl:
            return None
        return Fetched(url=url, status=payload["status"], text=payload["text"], from_cache=True)

    def _cache_write(self, url: str, status: int, text: str) -> None:
        if not self.settings.cache:
            return
        try:
            self.settings.cache_dir.mkdir(parents=True, exist_ok=True)
            self._cache_path(url).write_text(
                json.dumps({"url": url, "status": status, "text": text, "ts": time.time()}),
                "utf-8",
            )
        except OSError as exc:  # pragma: no cover - disk issue
            log.debug("cache write failed for %s: %s", url, exc)

    # -- capture ---------------------------------------------------------
    def _record(self, url: str, status: int, text: str, *, from_cache: bool) -> None:
        if self._capture is None:
            return
        try:
            self._capture.save(url, status, text, from_cache=from_cache)
        except (OSError, ValueError) as exc:  # pragma: no cover - disk issue
            log.debug("capture failed for %s: %s", url, exc)

    def _record_asset(
        self, url: str, status: int, content: bytes, *, kind: str | None
    ) -> None:
        if self._capture is None:
            return
        try:
            self._capture.save_binary(url, status, content, kind=kind)
        except (OSError, ValueError) as exc:  # pragma: no cover - disk issue
            log.debug("asset capture failed for %s: %s", url, exc)

    # -- throttling ------------------------------------------------------
    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            if self._next_allowed > now:
                time.sleep(self._next_allowed - now)
            gap = random.uniform(self.settings.delay_min, self.settings.delay_max)
            self._next_allowed = time.monotonic() + max(0.0, gap)

    @staticmethod
    def _looks_blocked(status: int, text: str) -> bool:
        if status in {403, 429, 503}:
            return True
        if not text:
            return False
        head = text[:8000].lower()
        return any(marker in head for marker in BLOCK_MARKERS)

    # -- routes ----------------------------------------------------------
    def _mode(self) -> str:
        mode = (self.settings.fetch_mode or "auto").strip().lower()
        if mode not in {"auto", "direct", "reader"}:
            log.warning("unknown RIGHTMOVE_FETCH_MODE=%r; using auto", mode)
            return "auto"
        return mode

    def _modes(self) -> list[str]:
        """The fetch routes to try, in order."""
        mode = self._mode()
        if mode == "direct":
            return ["direct"]
        if mode == "reader":
            return ["reader"]
        routes = ["direct", "reader"]
        if self._proxy_session is not None:
            routes.append("proxy")
        return routes

    def reader_target(self, url: str) -> str:
        """The URL a reader proxy should fetch for ``url``."""
        base = (self.settings.reader_url or "https://r.jina.ai").strip()
        if "{url}" in base:
            return base.replace("{url}", url)
        return f"{base.rstrip('/')}/{url}"

    def _reader_headers(self) -> dict:
        headers = {
            "Accept": "text/html,application/xhtml+xml",
            "x-return-format": "html",
        }
        if self.settings.reader_api_key:
            headers["Authorization"] = f"Bearer {self.settings.reader_api_key}"
        return headers

    @staticmethod
    def _reader_broken(status: int, text: str) -> bool:
        """A 200 from a reader that is really the reader's own error page."""
        if not 200 <= status < 300:
            return False
        stripped = (text or "").strip()
        if len(stripped) < 12:
            return True
        head = stripped[:600].lower()
        return any(
            marker in head
            for marker in (
                "warning: target url returned error",
                "failed to fetch the target",
                "could not fetch the target",
                "the requested url was not found",
            )
        )

    # -- transport -------------------------------------------------------
    def _raw_get(
        self, url: str, headers: dict | None
    ) -> tuple[int, str, str, float | None]:
        return self._raw_get_with(
            self._session, self._backend, url, headers, self.settings.timeout
        )

    def _raw_get_with(
        self,
        session,
        backend: str,
        url: str,
        headers: dict | None,
        timeout: float,
    ) -> tuple[int, str, str, float | None]:
        try:
            with self._request_lock:
                if backend == "curl_cffi":
                    response = session.get(
                        url, headers=headers, timeout=timeout, allow_redirects=True
                    )
                else:
                    response = session.get(url, headers=headers, timeout=timeout)
                return (
                    response.status_code,
                    response.text,
                    str(response.url),
                    _retry_after(getattr(response, "headers", None)),
                )
        except Exception as exc:
            raise FetchError(f"request to {url} failed: {exc}") from exc

    def _raw_get_proxy(
        self, url: str, headers: dict | None
    ) -> tuple[int, str, str, float | None]:
        if self._proxy_session is None:
            raise FetchError("no RIGHTMOVE_PROXY is configured")
        return self._raw_get_with(
            self._proxy_session,
            self._proxy_backend or "httpx",
            url,
            headers,
            self.settings.timeout,
        )

    def _raw_get_reader(
        self, url: str, headers: dict | None = None
    ) -> tuple[int, str, str, float | None]:
        # The reader takes the target URL as part of its path; headers meant
        # for Rightmove itself would only confuse it.
        return self._raw_get_with(
            self._session,
            self._backend,
            self.reader_target(url),
            self._reader_headers(),
            self.settings.reader_timeout,
        )

    def _fetch_route(self, url: str, headers: dict | None, route: str) -> Fetched:
        attempts = max(1, self.settings.retries)
        if route == "direct" and self._mode() == "auto":
            # In auto, one retry is enough: an IP-level 403 falls through to
            # the reader at once, while a 429 can honour its Retry-After.
            attempts = min(2, attempts)

        last_status = 0
        last_reason = ""
        for attempt in range(1, attempts + 1):
            self._throttle()
            try:
                if route == "reader":
                    status, text, final_url, retry_after = self._raw_get_reader(url, headers)
                elif route == "proxy":
                    status, text, final_url, retry_after = self._raw_get_proxy(url, headers)
                else:
                    status, text, final_url, retry_after = self._raw_get(url, headers)
            except FetchError:
                if route == "direct":
                    raise
                # A reader/network failure should not stop the proxy route.
                raise _RouteFailed(0, "could not connect") from None
            last_status = status

            if status in (404, 410):
                if route == "direct":
                    return Fetched(url=final_url, status=status, text=text, via=route)
                raise _RouteFailed(status, f"HTTP {status} via {route}")

            blocked = self._looks_blocked(status, text) or (
                route == "reader" and self._reader_broken(status, text)
            )
            if blocked:
                last_reason = f"HTTP {status}"
                if route == "direct" and self._mode() == "auto" and status == 403:
                    # The exit IP is refused; retrying changes nothing.
                    break
                pause = (
                    retry_after
                    if retry_after is not None
                    else min(90.0, 4.0 * (2 ** (attempt - 1))) * random.uniform(0.75, 1.35)
                )
                log.warning(
                    "blocked (%s) via %s for %s, attempt %d/%d, waiting %.1fs%s",
                    status, route, url, attempt, attempts, pause,
                    " (Retry-After)" if retry_after is not None else "",
                )
                if attempt == attempts:
                    break
                time.sleep(pause)
                continue

            if status >= 500:
                last_reason = f"HTTP {status}"
                if attempt < attempts:
                    pause = (
                        retry_after
                        if retry_after is not None
                        else min(60.0, 2.0 * (2 ** (attempt - 1)))
                    )
                    log.warning(
                        "server error %s via %s for %s, retrying in %.1fs%s",
                        status, route, url, pause,
                        " (Retry-After)" if retry_after is not None else "",
                    )
                    time.sleep(pause)
                    continue
                break

            if 200 <= status < 300:
                return Fetched(url=final_url, status=status, text=text, via=route)

            raise FetchError(f"GET {url} returned HTTP {status}")

        raise _RouteFailed(last_status, last_reason)

    def _blocked_message(self, url: str, routes: list[str], status: int) -> str:
        tried = " then ".join(routes)
        lines = [f"GET {url} was blocked via {tried} (last status {status})."]
        if routes == ["direct"]:
            lines.append(
                "Rightmove blocks datacenter/cloud IPs. Set RIGHTMOVE_FETCH_MODE=reader "
                "(or auto) so requests can fall back to a reader, or set "
                "RIGHTMOVE_PROXY to a UK proxy, and raise RIGHTMOVE_DELAY_MIN."
            )
        elif "reader" in routes and "proxy" in routes:
            lines.append(
                "Rightmove, the reader and the configured proxy all failed. The public "
                "reader is rate limited: set RIGHTMOVE_READER_API_KEY for more, or point "
                "RIGHTMOVE_READER_URL at another reader service."
            )
        else:
            lines.append(
                "Rightmove and the reader both failed. The public reader is rate "
                "limited and may be temporarily unavailable: set "
                "RIGHTMOVE_READER_API_KEY for a higher limit, point "
                "RIGHTMOVE_READER_URL at another reader, or set RIGHTMOVE_PROXY to a "
                "UK proxy."
            )
        return "\n".join(lines)

    def get(
        self,
        url: str,
        *,
        headers: dict | None = None,
        accept: str | None = None,
        use_cache: bool = True,
    ) -> Fetched:
        """GET a URL with throttling, retries, caching and optional capture.

        Routes are tried in the order the fetch mode selects: direct with a
        browser profile, then a reader proxy, then RIGHTMOVE_PROXY when one is
        configured.  Raises :class:`BlockedError` when every route failed and
        :class:`FetchError` for unrecoverable client errors.  404/410 from
        Rightmove are returned so the caller can record a delisted listing.
        """
        if accept:
            headers = {**(headers or {}), "Accept": accept}

        if use_cache:
            cached = self._cache_read(url)
            if cached is not None:
                log.debug("cache hit %s", url)
                self._record(url, cached.status, cached.text, from_cache=True)
                return cached

        modes = self._modes()
        last_status = 0
        for route in modes:
            try:
                fetched = self._fetch_route(url, headers, route)
            except _RouteFailed as exc:
                last_status = exc.status
                log.warning("fetch via %s failed for %s: %s", route, url, exc)
                continue

            if fetched.status in (404, 410):
                self._record(url, fetched.status, fetched.text, from_cache=False)
                return fetched

            self._cache_write(url, fetched.status, fetched.text)
            self._record(url, fetched.status, fetched.text, from_cache=False)
            if route != "direct":
                log.info("fetched %s via the %s route", url, route)
            return fetched

        raise BlockedError(self._blocked_message(url, modes, last_status))

    def get_json(self, url: str, **kwargs) -> Any:
        response = self.get(url, accept="application/json", **kwargs)
        try:
            return json.loads(response.text)
        except ValueError as exc:
            raise FetchError(
                f"expected JSON from {url} but got {response.text[:200]!r}"
            ) from exc

    def download(
        self, url: str, destination: Path, *, kind: str | None = None
    ) -> bool:
        """Download a binary asset (image / PDF) to ``destination``.

        Returns ``True`` when the file is present afterwards.  Existing
        non-empty files are left alone so re-runs are cheap, but their bytes
        are still recorded when capturing, so the corpus stays replayable.
        ``kind`` is the listing field the asset came from (``images``,
        ``floorplans``, ``brochures``) and only labels the capture.
        """
        if destination.exists() and destination.stat().st_size > 0:
            self._record_asset(url, 200, destination.read_bytes(), kind=kind)
            return True

        destination.parent.mkdir(parents=True, exist_ok=True)
        # Readers return text (Jina wraps images in an HTML viewer), so binary
        # assets stay direct and fall back to the proxy only.  A failure is
        # reported to the caller, which keeps the floor-plan gap visible.
        routes = ["direct"]
        if self._proxy_session is not None:
            routes.append("proxy")

        for route in routes:
            self._throttle()
            try:
                status, content = self._raw_download(route, url)
            except Exception as exc:
                log.warning("download via %s failed for %s: %s", route, url, exc)
                continue
            if status != 200 or not content:
                log.warning("download via %s for %s returned HTTP %s", route, url, status)
                continue
            if content[:64].lstrip().lower().startswith(b"<"):
                log.warning(
                    "download via %s for %s returned a text page, not binary data",
                    route, url,
                )
                continue
            destination.write_bytes(content)
            self._record_asset(url, status, content, kind=kind)
            return True
        return False

    def _raw_download(self, route: str, url: str) -> tuple[int, bytes]:
        if route == "proxy":
            if self._proxy_session is None:
                raise FetchError("no RIGHTMOVE_PROXY is configured")
            session, backend = self._proxy_session, self._proxy_backend or "httpx"
        else:
            session, backend = self._session, self._backend
        with self._request_lock:
            if backend == "curl_cffi":
                response = session.get(
                    url, timeout=self.settings.timeout, allow_redirects=True
                )
            else:
                response = session.get(url)
            return response.status_code, response.content

    def close(self) -> None:
        for session in (self._session, self._proxy_session):
            if session is None:
                continue
            try:
                session.close()
            except Exception:  # pragma: no cover
                pass

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
