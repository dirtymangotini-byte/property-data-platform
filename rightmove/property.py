"""Scrape a single listing page into a normalised record."""

from __future__ import annotations

import logging

from .config import Settings
from .errors import FetchError, ListingGone, ParseError
from .extract import extract_property_payload
from .floorplan import enrich_record
from .http import HttpClient
from .media import download_listing_media
from .normalize import normalize_property
from .store import utcnow
from .urls import property_id_from_url, property_url

log = logging.getLogger(__name__)


def scrape_property(
    client: HttpClient,
    settings: Settings,
    listing_id_or_url: str | int,
    *,
    download_media: bool | None = None,
    ocr: bool | None = None,
    keep_raw: bool | None = None,
    cache=None,
) -> dict:
    """Fetch one listing and return the full normalised record.

    Raises :class:`FetchError` when the listing is gone (HTTP 404/410), which
    the caller can treat as a delisting rather than a failure.
    """
    listing_id = property_id_from_url(listing_id_or_url)
    url = property_url(listing_id)

    response = client.get(url)
    if response.status in (404, 410):
        raise ListingGone(f"listing {listing_id} no longer exists (HTTP {response.status})")
    if not response.ok:
        raise FetchError(f"listing {listing_id} returned HTTP {response.status}")

    try:
        payload = extract_property_payload(response.text)
        record = normalize_property(
            payload,
            listing_id=listing_id,
            url=url,
            keep_raw=settings.keep_raw if keep_raw is None else keep_raw,
            html=response.text,
        )
    except (ParseError, ValueError) as exc:
        log.info("no JSON payload for %s (%s), falling back to the DOM", listing_id, exc)
        record = _record_from_dom(response.text, listing_id, url)

    record["observed_at"] = utcnow()

    wants_media = settings.download_images or settings.download_floorplans
    if download_media if download_media is not None else wants_media:
        download_listing_media(client, settings, record)

    if record.get("floorplans") or not record.get("size_sqft"):
        enrich_record(record, settings, ocr=ocr, cache=cache)

    return record


# ---------------------------------------------------------------------------
# DOM fallback, used when the embedded JSON is missing or renamed
# ---------------------------------------------------------------------------
def _first_text(soup, *selectors) -> str | None:
    for selector in selectors:
        node = soup.select_one(selector)
        if node:
            text = node.get_text(" ", strip=True)
            if text:
                return text
    return None


def _record_from_dom(html: str, listing_id: str, url: str) -> dict:
    """Rebuild a payload-shaped dict from visible HTML."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")

    price_text = _first_text(
        soup,
        '[data-testid="price"]',
        ".property-header-price",
        ".property-price",
        "h1 + div",
    )
    address = _first_text(soup, "h1", '[data-testid="addressLabel"]')
    description = _first_text(
        soup,
        '[data-testid="truncated_text_container"]',
        "#description",
        ".property-description",
    )
    features = [
        node.get_text(" ", strip=True)
        for node in soup.select(
            "#keyFeatures ul li, [data-testid='keyFeatures'] li, .key-features li"
        )
        if node.get_text(strip=True)
    ]

    images: list[dict] = []
    seen_images: set[str] = set()
    for img in soup.select("img[src*='media.rightmove'], img[data-src*='media.rightmove']"):
        src = img.get("src") or img.get("data-src")
        if not src or src in seen_images:
            continue
        seen_images.add(src)
        images.append({"url": src, "caption": img.get("alt")})

    floorplans = []
    seen_plans: set[str] = set()
    for link in soup.select("a[href*='floorplan'], a[href*='floor-plan']"):
        href = link.get("href")
        if not href or href in seen_plans:
            continue
        seen_plans.add(href)
        floorplans.append({"url": href})

    payload = {
        "id": listing_id,
        "prices": {"primaryPrice": price_text},
        "address": {"displayAddress": address},
        "text": {"description": description},
        "keyFeatures": features,
        "images": images,
        "floorplans": floorplans,
    }
    record = normalize_property(payload, listing_id=listing_id, url=url)
    record["parse_mode"] = "dom"
    return record
