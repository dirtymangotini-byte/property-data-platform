"""Record every page the scraper fetches, and replay a recording offline.

Capturing is how you turn a real crawl on your own connection into a test
corpus: run once with ``--capture corpus/``, then replay it anywhere with
``--replay corpus/`` or from a test.

Recordings mirror the URL as a file path so they are browsable::

    corpus/
      manifest.jsonl
      www.rightmove.co.uk/
        properties/12345678.html
        property-for-sale/find.html--locationIdentifier-REGION-219-index-0.html
        house-prices/bs1-4aa.html

The manifest is the source of truth (URL -> file, status, kind, timestamp);
file names are only for humans.  Replaying matches on the exact URL first,
then on the URL with its query parameters sorted, so a re-ordered query string
still finds its page.

Text pages and binary assets are captured.  Listing photos, floor plans and
brochures are written next to the pages, under the host that served them, so a
replayed listing downloads the same bytes and can be re-OCR'd exactly as it was
on the live run.  Asset entries carry ``"binary": true`` and the media kind
(``image`` / ``floorplan`` / ``brochure``) in the manifest.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlsplit, urlunsplit

from .errors import FetchError
from .http import Fetched
from .store import utcnow

log = logging.getLogger(__name__)

MANIFEST = "manifest.jsonl"

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def classify(url: str) -> str:
    """Label a URL with the parser that understands it."""
    path = urlparse(url).path
    if "/properties/" in path:
        return "property"
    if "find.html" in path:
        return "search"
    if path.startswith("/house-prices"):
        return "sold"
    if "typeahead" in url:
        return "location"
    return "other"


def _clean(text: str, limit: int = 150) -> str:
    return _UNSAFE.sub("-", text).strip("-")[:limit]


def asset_kind(url: str, kind: str | None = None) -> str:
    """Label a binary asset: image, floorplan or brochure.

    The media downloader knows which field an asset came from and passes
    ``kind``; otherwise the URL is the only clue.
    """
    if kind:
        # A listing payload calls the field "floorplans"; accept either form.
        singular = kind.strip().lower().rstrip("s")
        if singular in {"image", "floorplan", "brochure"}:
            return singular
    path = urlparse(url).path.lower()
    if path.endswith(".pdf"):
        return "brochure"
    if "floorplan" in path or "floor-plan" in path:
        return "floorplan"
    return "image"


def corpus_path(url: str) -> Path:
    """Mirror a URL to a relative file path inside the corpus.

    Path segments are sanitised and ``..`` is dropped, so a hostile or odd URL
    can never write outside the corpus directory.
    """
    parsed = urlparse(url)
    host = _clean(parsed.netloc) or "unknown"
    path = parsed.path or "/"

    parts = [_clean(part) for part in Path(path).parent.parts if part != ".."]

    name = _clean(Path(path).name)
    if name in {"", ".", ".."}:
        name = "index"
    if "." not in name:
        name = f"{name}.html"

    if parsed.query:
        _stem, dot, suffix = name.rpartition(".")
        suffix = suffix if dot else "html"
        name = f"{name}--{_clean(parsed.query)}.{suffix}"

    return Path(host, *parts, name)


def normalise_url(url: str) -> str:
    """Sort query parameters and drop the fragment."""
    parsed = urlsplit(url.split("#", 1)[0])
    pairs = sorted(
        (key, value)
        for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
        for value in values
    )
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(pairs), "")
    )


class CaptureWriter:
    """Appends responses to a corpus directory."""

    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.manifest_path = self.root / MANIFEST
        # Detail workers may capture concurrently; keep the manifest append
        # and the body write together.
        self._lock = threading.Lock()

    def _destination(self, url: str) -> tuple[Path, Path]:
        relative = corpus_path(url)
        destination = self.root / relative
        if not destination.resolve().is_relative_to(self.root.resolve()):
            raise ValueError(f"refusing to write outside the corpus: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        return relative, destination

    def _append(self, entry: dict) -> None:
        with self.manifest_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    def _store(
        self,
        url: str,
        status: int,
        content: str | bytes,
        *,
        kind: str,
        binary: bool = False,
        from_cache: bool = False,
    ) -> Path | None:
        if not content:
            return None
        with self._lock:
            relative, destination = self._destination(url)
            if binary:
                destination.write_bytes(content)
            else:
                destination.write_text(content, encoding="utf-8")

            entry = {
                "url": url,
                "status": status,
                "file": str(relative),
                "bytes": len(content),
                "kind": kind,
                "from_cache": from_cache,
                "fetched_at": utcnow(),
            }
            if binary:
                entry["binary"] = True
            self._append(entry)
        return destination

    def save(
        self, url: str, status: int, text: str, *, from_cache: bool = False
    ) -> Path | None:
        return self._store(
            url, status, text, kind=classify(url), from_cache=from_cache
        )

    def save_binary(
        self, url: str, status: int, content: bytes, *, kind: str | None = None
    ) -> Path | None:
        """Store an image, floor plan or brochure so a replay can download it."""
        return self._store(url, status, content, kind=asset_kind(url, kind), binary=True)


class ReplayHttp:
    """Drop-in replacement for :class:`~rightmove.http.HttpClient`.

    Serves captured text responses and refuses everything else, so a replay
    run can never touch the network by accident.
    """

    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.manifest_path = self.root / MANIFEST
        #: Page URLs the capture did not contain.
        self.misses: list[str] = []
        #: Image / floor-plan / brochure URLs the capture did not contain.
        self.asset_misses: list[str] = []
        #: How many page requests the run made, hit or miss.
        self.requests = 0
        self._lock = threading.Lock()
        self.responses: dict[str, tuple[int, str]] = {}
        self.assets: dict[str, bytes] = {}
        self._by_normalised: dict[str, tuple[int, str]] = {}
        self._by_normalised_asset: dict[str, bytes] = {}
        self._load()

    def _load(self) -> None:
        if not self.manifest_path.exists():
            raise FetchError(
                f"no capture manifest at {self.manifest_path}. "
                "Record one with --capture DIR on a live run first."
            )
        for line in self.manifest_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            path = self.root / entry["file"]
            url = entry["url"]
            # Later entries win, so a re-capture refreshes a page.
            if entry.get("binary"):
                try:
                    self.assets[url] = path.read_bytes()
                except OSError:
                    log.debug("captured asset missing: %s", path)
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                log.debug("captured file missing: %s", path)
                continue
            self.responses[url] = (int(entry["status"]), text)

        if not self.responses:
            raise FetchError(f"capture at {self.root} contains no readable pages")

        self._by_normalised = {
            normalise_url(url): response for url, response in self.responses.items()
        }
        self._by_normalised_asset = {
            normalise_url(url): content for url, content in self.assets.items()
        }
        log.info(
            "replay: %d captured pages and %d assets from %s",
            len(self.responses),
            len(self.assets),
            self.root,
        )

    # -- HttpClient interface -------------------------------------------
    def get(self, url: str, **_kwargs) -> Fetched:
        # Detail pages may be fetched by several threads at once.
        with self._lock:
            self.requests += 1
        response = self.responses.get(url) or self._by_normalised.get(normalise_url(url))
        if response is None:
            self.misses.append(url)
            log.warning("replay miss (not captured): %s", url)
            return Fetched(url=url, status=404, text="")
        status, text = response
        return Fetched(url=url, status=status, text=text, from_cache=True)

    def get_json(self, url: str, **kwargs):
        response = self.get(url, **kwargs)
        try:
            return json.loads(response.text)
        except ValueError as exc:
            raise FetchError(f"captured response for {url} is not JSON") from exc

    def download(
        self, url: str, destination: Path, *, kind: str | None = None
    ) -> bool:
        """Write a captured asset to ``destination``.

        Returns ``False`` when the capture has no such asset, which the media
        downloader treats as a failed download; the URL is remembered so a
        partial replay can be reported instead of looking complete.
        """
        content = self.assets.get(url) or self._by_normalised_asset.get(
            normalise_url(url)
        )
        if content is None:
            self.asset_misses.append(url)
            log.warning("replay miss (asset not captured): %s", url)
            return False
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        return True

    def close(self) -> None:
        pass

    def __enter__(self) -> "ReplayHttp":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
