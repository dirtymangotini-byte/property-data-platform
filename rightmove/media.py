"""Download listing media (photos, floor plans, brochures) to disk."""

from __future__ import annotations

import logging
import re
from urllib.parse import unquote, urlparse

from .config import Settings
from .http import HttpClient

log = logging.getLogger(__name__)

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")

KIND_DIRS = {
    "images": "photos",
    "floorplans": "floorplans",
    "brochures": "brochures",
}


def _filename(url: str, index: int, kind: str) -> str:
    path = urlparse(url).path
    name = unquote(path.rsplit("/", 1)[-1]) or f"{kind}-{index}"
    stem, dot, suffix = name.rpartition(".")
    stem = _SAFE.sub("-", stem)[:60] or f"{kind}-{index}"
    suffix = ("." + _SAFE.sub("", suffix).lower()[:5]) if dot and suffix else ""
    return f"{index:02d}-{stem}{suffix}"


def download_listing_media(
    client: HttpClient,
    settings: Settings,
    record: dict,
    *,
    include_brochures: bool | None = None,
) -> dict:
    """Download every asset for one listing and record local paths.

    The record is updated in place (``images[i]["local_path"]`` etc.) and
    returned for convenience.  Failures are logged and skipped, never fatal.
    """
    listing_id = str(record.get("listing_id") or "unknown")
    base = settings.media_dir / listing_id
    brochures_enabled = (
        settings.download_brochures if include_brochures is None else include_brochures
    )

    plan = [
        ("images", settings.download_images),
        ("floorplans", settings.download_floorplans),
        ("brochures", brochures_enabled),
    ]

    for key, enabled in plan:
        items = record.get(key) or []
        if not enabled or not items:
            continue
        folder = base / KIND_DIRS[key]
        for index, item in enumerate(items):
            url = item.get("url")
            if not url:
                continue
            destination = folder / _filename(url, index, key)
            if client.download(url, destination, kind=key):
                item["local_path"] = str(destination)
            else:
                log.debug("could not download %s", url)

    record["media_dir"] = str(base)
    return record
