"""Runtime configuration for the scraper."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ[name])
    except (KeyError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


@dataclass
class Settings:
    """Everything tunable, in one object.

    All fields can be set from the environment so a cron job can be configured
    without touching code:

    ============================  ==========================================
    RIGHTMOVE_DATA_DIR            where SQLite, media and the HTTP cache live
    RIGHTMOVE_DB                  path to the SQLite file
    RIGHTMOVE_PROXY               http(s) proxy, e.g. http://user:pass@host:8080
    RIGHTMOVE_DELAY_MIN/MAX       polite pause between requests, in seconds
    RIGHTMOVE_TIMEOUT             per-request timeout, in seconds
    RIGHTMOVE_RETRIES             attempts per URL before giving up
    RIGHTMOVE_FETCH_MODE          auto | direct | reader (default auto)
    RIGHTMOVE_READER_URL          reader base URL (default https://r.jina.ai)
    RIGHTMOVE_READER_API_KEY      optional bearer token for the reader
    RIGHTMOVE_READER_TIMEOUT      reader request timeout, in seconds
    RIGHTMOVE_USER_AGENT          override the browser User-Agent
    RIGHTMOVE_ENGINE              auto | curl_cffi | httpx
    RIGHTMOVE_IMPERSONATE         curl_cffi TLS profile, e.g. chrome131
    RIGHTMOVE_CACHE               use the on-disk HTTP cache (default on)
    RIGHTMOVE_CACHE_TTL           cache freshness in seconds (default 24h)
    RIGHTMOVE_CAPTURE             record every fetched page into this directory
    RIGHTMOVE_REPLAY              serve pages from this capture instead of the network
    RIGHTMOVE_OCR_BACKEND         auto | rapidocr | tesseract | none
    ============================  ==========================================
    """

    data_dir: Path = field(default_factory=lambda: Path("data"))
    db_path: Path | None = None

    # --- HTTP behaviour -------------------------------------------------
    delay_min: float = 1.5
    delay_max: float = 3.5
    timeout: float = 30.0
    retries: int = 4
    proxy: str | None = None
    user_agent: str = DEFAULT_USER_AGENT
    engine: str = "auto"          # auto | curl_cffi | httpx
    impersonate: str = "chrome"   # curl_cffi TLS fingerprint profile
    cache: bool = True
    cache_ttl: int = 24 * 60 * 60

    # --- fetch fallback -------------------------------------------------
    # auto: direct, then the reader, then the proxy (if one is configured).
    # direct: only Rightmove.  reader: only the reader.
    fetch_mode: str = "auto"      # auto | direct | reader
    reader_url: str = "https://r.jina.ai"
    reader_api_key: str | None = None
    reader_timeout: float = 90.0

    # --- capture and replay ---------------------------------------------
    capture_dir: Path | None = None
    replay_dir: Path | None = None

    # --- what to collect ------------------------------------------------
    download_images: bool = True
    download_floorplans: bool = True
    download_brochures: bool = False
    ocr_floorplans: bool = True
    ocr_backend: str = "auto"     # auto | rapidocr | tesseract | none
    keep_raw: bool = False        # store the full page payload JSON per listing
    sold_pages: int | None = None  # None: follow pagination up to the cap
    detail_workers: int = 1       # >1 sends concurrent detail requests
    max_pages: int | None = None  # cap on search pagination

    # ------------------------------------------------------------------
    @property
    def db(self) -> Path:
        return self.db_path or (self.data_dir / "rightmove.sqlite3")

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.media_dir, self.cache_dir):
            path.mkdir(parents=True, exist_ok=True)
        if self.capture_dir:
            self.capture_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        settings = cls(
            data_dir=Path(os.environ.get("RIGHTMOVE_DATA_DIR", "data")),
            db_path=_env_path("RIGHTMOVE_DB"),
            delay_min=_env_float("RIGHTMOVE_DELAY_MIN", 1.5),
            delay_max=_env_float("RIGHTMOVE_DELAY_MAX", 3.5),
            timeout=_env_float("RIGHTMOVE_TIMEOUT", 30.0),
            retries=_env_int("RIGHTMOVE_RETRIES", 4),
            proxy=os.environ.get("RIGHTMOVE_PROXY") or None,
            user_agent=os.environ.get("RIGHTMOVE_USER_AGENT", DEFAULT_USER_AGENT),
            engine=os.environ.get("RIGHTMOVE_ENGINE", "auto"),
            impersonate=os.environ.get("RIGHTMOVE_IMPERSONATE", "chrome"),
            cache=_env_bool("RIGHTMOVE_CACHE", True),
            cache_ttl=_env_int("RIGHTMOVE_CACHE_TTL", 24 * 60 * 60),
            fetch_mode=os.environ.get("RIGHTMOVE_FETCH_MODE", "auto"),
            reader_url=os.environ.get("RIGHTMOVE_READER_URL", "https://r.jina.ai"),
            reader_api_key=os.environ.get("RIGHTMOVE_READER_API_KEY") or None,
            reader_timeout=_env_float("RIGHTMOVE_READER_TIMEOUT", 90.0),
            capture_dir=_env_path("RIGHTMOVE_CAPTURE"),
            replay_dir=_env_path("RIGHTMOVE_REPLAY"),
            ocr_backend=os.environ.get("RIGHTMOVE_OCR_BACKEND", "auto"),
        )
        for key, value in overrides.items():
            if value is not None and hasattr(settings, key):
                setattr(settings, key, value)
        return settings
