"""Sold-price harvesting from Rightmove's ``/house-prices/`` pages.

Those pages carry HM Land Registry (and Registers of Scotland) sales, so they
answer "what did this actually sell for, and when" independently of the live
listings feed.  Each card also keeps the property's earlier sales, which gives
a per-address transaction history.

Rightmove's sold-price *detail* pages (``/house-prices/details/<uuid>``) are
disallowed in robots.txt, so this module never follows them: the uuid is kept
as an identifier only.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Iterator, Any

from .extract import extract_next_data, iter_json_objects
from .http import HttpClient
from .normalize import _iso_date, parse_price, strip_html, to_float, to_int
from .urls import sold_prices_url

log = logging.getLogger(__name__)

#: How many sold-price pages to walk when no explicit limit is given.
MAX_SOLD_PAGES = 10

_BED_RE = re.compile(r"(\d+)\s*(?:bed|bedroom)", re.I)
_BATH_RE = re.compile(r"(\d+)\s*(?:bath|bathroom)", re.I)
_PROPERTY_TYPES = (
    "detached",
    "semi-detached",
    "semi detached",
    "terraced",
    "end of terrace",
    "flat",
    "apartment",
    "bungalow",
    "cottage",
    "maisonette",
    "land",
    "other",
)


@dataclass
class SoldPage:
    records: list[dict]
    total: int | None = None
    has_next: bool = False


def _blank_record() -> dict:
    return {
        "sold_id": None,
        "address": None,
        "postcode": None,
        "outcode": None,
        "incode": None,
        "price": None,
        "price_amount": None,
        "date_sold": None,
        "property_type": None,
        "bedrooms": None,
        "bathrooms": None,
        "tenure": None,
        "new_build": None,
        "latitude": None,
        "longitude": None,
        "image_url": None,
        "transactions": [],
        "area": None,
        "source_url": None,
    }


# ---------------------------------------------------------------------------
# JSON first: Rightmove increasingly ships the cards as data
# ---------------------------------------------------------------------------
_SOLD_MARKERS = ("transactions", "dateSold", "displayPrice", "pricePaid", "soldPrice")


def _looks_sold(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    if "address" not in row and "displayAddress" not in row:
        return False
    return any(marker in row for marker in _SOLD_MARKERS)


def _collect_sold_rows(node: Any, depth: int = 0) -> list[dict]:
    found: list[dict] = []
    if depth > 10:
        return found
    if isinstance(node, list):
        for item in node:
            found.extend(_collect_sold_rows(item, depth + 1))
        return found
    if isinstance(node, dict):
        if _looks_sold(node):
            found.append(node)
            return found
        for value in node.values():
            if isinstance(value, (dict, list)):
                found.extend(_collect_sold_rows(value, depth + 1))
    return found


def _from_json_row(row: dict) -> dict:
    record = _blank_record()
    address = row.get("address")
    if isinstance(address, dict):
        record["address"] = strip_html(
            address.get("displayAddress") or address.get("line1") or address.get("address")
        )
        record["postcode"] = address.get("postcode") or " ".join(
            part for part in (address.get("outcode"), address.get("incode")) if part
        ) or None
        record["outcode"] = address.get("outcode")
        record["incode"] = address.get("incode")
        record["latitude"] = to_float(address.get("latitude"))
        record["longitude"] = to_float(address.get("longitude"))
    else:
        record["address"] = strip_html(address)

    record["sold_id"] = row.get("uuid") or row.get("id")
    record["property_type"] = row.get("propertyType") or row.get("propertySubType")
    record["bedrooms"] = to_int(row.get("bedrooms"))
    record["bathrooms"] = to_int(row.get("bathrooms"))
    record["tenure"] = row.get("tenure") or row.get("tenureType")
    record["new_build"] = row.get("newBuild")
    record["latitude"] = record["latitude"] or to_float(
        (row.get("location") or {}).get("latitude") if isinstance(row.get("location"), dict) else None
    )
    record["longitude"] = record["longitude"] or to_float(
        (row.get("location") or {}).get("longitude") if isinstance(row.get("location"), dict) else None
    )
    images = row.get("images")
    if isinstance(images, list) and images:
        first = images[0]
        record["image_url"] = first.get("url") if isinstance(first, dict) else str(first)

    transactions = row.get("transactions") or row.get("transactionHistory") or []
    parsed: list[dict] = []
    if isinstance(transactions, list):
        for item in transactions:
            if not isinstance(item, dict):
                continue
            price = parse_price(item.get("displayPrice") or item.get("price") or item.get("amount"))
            parsed.append(
                {
                    "date": _iso_date(item.get("dateSold") or item.get("date")),
                    "price": price["display"],
                    "price_amount": price["amount"],
                    "tenure": item.get("tenure"),
                    "new_build": item.get("newBuild"),
                }
            )
    record["transactions"] = parsed
    if parsed:
        latest = max(parsed, key=lambda item: (item["date"] or ""))
        record["price"] = latest["price"]
        record["price_amount"] = latest["price_amount"]
        record["date_sold"] = latest["date"]
        record["tenure"] = record["tenure"] or latest.get("tenure")
    return record


# ---------------------------------------------------------------------------
# DOM fallback
# ---------------------------------------------------------------------------
def _card_records_from_html(html: str) -> list[dict]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    cards = soup.select('[data-testid="propertyCard"]') or soup.select(".sold-property-listing")

    records: list[dict] = []
    for card in cards:
        record = _blank_record()

        heading = card.select_one("h2, .sold-property-listing__heading, [data-testid='propertyCardAddress']")
        record["address"] = strip_html(heading.get_text(" ", strip=True)) if heading else None

        subheading = card.select_one(".sold-property-listing__subheading, [data-testid='propertyCardSubheading']")
        sub_text = subheading.get_text(" ", strip=True) if subheading else ""
        if sub_text:
            bed = _BED_RE.search(sub_text)
            bath = _BATH_RE.search(sub_text)
            record["bedrooms"] = int(bed.group(1)) if bed else None
            record["bathrooms"] = int(bath.group(1)) if bath else None
            lowered = sub_text.lower()
            for candidate in _PROPERTY_TYPES:
                if candidate in lowered:
                    record["property_type"] = candidate.title()
                    break

        for badge in card.select("[aria-label]"):
            label = badge.get("aria-label") or ""
            value = badge.get_text(" ", strip=True)
            if label.startswith("Property Type:") and value:
                record["property_type"] = value
            elif label.startswith("Tenure:") and value:
                record["tenure"] = value
            elif label.startswith("Bedrooms:") and value:
                record["bedrooms"] = to_int(value)
            elif label.startswith("Bathrooms:") and value:
                record["bathrooms"] = to_int(value)

        transactions = []
        for row in card.select("table tbody tr"):
            cells = [cell.get_text(" ", strip=True) for cell in row.select("td")]
            if len(cells) < 2:
                continue
            date = None
            price = None
            for cell in cells:
                if date is None and re.search(r"\d{4}", cell) and re.search(r"[A-Za-z]{3}", cell):
                    date = _iso_date(cell)
                elif price is None and "£" in cell:
                    price = parse_price(cell)
            if price is None:
                continue
            transactions.append(
                {
                    "date": date,
                    "price": price["display"],
                    "price_amount": price["amount"],
                }
            )
        record["transactions"] = transactions
        if transactions:
            latest = max(transactions, key=lambda item: (item["date"] or ""))
            record["price"] = latest["price"]
            record["price_amount"] = latest["price_amount"]
            record["date_sold"] = latest["date"]

        link = card.select_one('a[href*="/house-prices/details"]')
        if link:
            match = re.search(r"/details/([0-9a-zA-Z-]+)", link.get("href", ""))
            record["sold_id"] = match.group(1) if match else None

        image = card.select_one("img[src]")
        if image:
            record["image_url"] = image.get("src")

        postcode = card.select_one("[data-testid='propertyCardPostcode']")
        if postcode:
            record["postcode"] = strip_html(postcode.get_text(" ", strip=True))

        for attribute, key in (("data-latitude", "latitude"), ("data-lat", "latitude"),
                               ("data-longitude", "longitude"), ("data-lng", "longitude")):
            value = card.get(attribute)
            if value:
                record[key] = to_float(value)

        if record["address"]:
            records.append(record)
    return records


def _page_total(soup) -> int | None:
    match = re.search(r"([\d,]+)\s+results?", soup.get_text(" ", strip=True), re.I)
    if match:
        value = to_int(match.group(1))
        if value is not None:
            return value
    return None


def has_next_page(html: str) -> bool:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    nav = soup.select_one('nav[aria-label*="Pagination" i]')
    scope = nav or soup
    for link in scope.select("a[href]"):
        href = link.get("href") or ""
        rel = (link.get("rel") or [])
        if "page=" in href and "next" in (link.get_text(" ", strip=True).lower() + " ".join(rel)):
            return True
    return False


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def parse_sold_page(html: str, *, area: str | None = None, url: str | None = None) -> SoldPage:
    """Parse one sold-prices page, preferring embedded JSON over the DOM."""
    records: list[dict] = []
    total: int | None = None

    next_data = extract_next_data(html)
    root: Any = next_data
    if root is None:
        for blob in iter_json_objects(html):
            if _collect_sold_rows(blob):
                root = blob
                break
    if isinstance(root, dict):
        rows = _collect_sold_rows(root)
        if rows:
            records = [_from_json_row(row) for row in rows]
            total = to_int(root.get("resultCount") or root.get("totalResults"))

    if not records:
        records = _card_records_from_html(html)

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    if total is None:
        total = _page_total(soup)

    for record in records:
        record["area"] = area
        record["source_url"] = url
        if record.get("postcode") and not record.get("outcode"):
            parts = str(record["postcode"]).split()
            if len(parts) >= 2:
                record["outcode"], record["incode"] = parts[0], " ".join(parts[1:])

    records = [record for record in records if record.get("price_amount") or record.get("address")]
    return SoldPage(records=records, total=total, has_next=has_next_page(html))


def iter_sold_pages(
    client: HttpClient,
    area: str,
    *,
    pages: int | None = None,
    params: dict | None = None,
) -> Iterator[SoldPage]:
    """Yield one :class:`SoldPage` per page of sold prices for ``area``.

    ``pages=None`` follows Rightmove's pagination up to :data:`MAX_SOLD_PAGES`.
    """
    limit = MAX_SOLD_PAGES if pages is None else max(1, pages)
    for page_number in range(1, limit + 1):
        url = sold_prices_url(area, page=page_number, params=params)
        response = client.get(url)
        if not response.ok:
            log.warning("sold-prices page %s returned HTTP %s", url, response.status)
            return
        parsed = parse_sold_page(response.text, area=area, url=url)
        if not parsed.records:
            log.debug("no sold records on %s, stopping", url)
            return
        yield parsed
        if not parsed.has_next:
            return


def scrape_sold(
    client: HttpClient,
    area: str,
    *,
    pages: int | None = None,
    params: dict | None = None,
) -> list[dict]:
    """Collect sold-price records for an area, de-duplicated."""
    results: list[dict] = []
    seen: set[tuple] = set()
    for page in iter_sold_pages(client, area, pages=pages, params=params):
        for record in page.records:
            signature = (
                (record.get("address") or "").lower(),
                record.get("date_sold"),
                record.get("price_amount"),
            )
            if signature in seen:
                continue
            seen.add(signature)
            results.append(record)
    log.info("sold prices for %s: %d records", area, len(results))
    return results
