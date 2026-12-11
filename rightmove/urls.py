"""URL construction for Rightmove endpoints, and media URL handling.

Only URLs that a normal browser loads are built here:

* ``/property-for-sale/find.html`` and ``/property-to-rent/find.html`` (search)
* ``/properties/<id>`` (a single listing)
* ``/house-prices/<area>.html`` (sold prices)
* ``los.rightmove.co.uk/typeahead`` (location lookup, used by the search box)

Rightmove's internal ``/api/_search`` JSON declares in its own ``termsOfUse``
that it is for Rightmove Group Limited only, so it is not used by default.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import quote, urlencode

BASE = "https://www.rightmove.co.uk"
LOS_BASE = "https://los.rightmove.co.uk"

RESULTS_PER_PAGE = 25
# Rightmove stops serving search results beyond 42 pages (~1050 listings),
# whatever the result count says.
MAX_SEARCH_PAGES = 42
MAX_SEARCH_INDEX = RESULTS_PER_PAGE * MAX_SEARCH_PAGES

CHANNEL_PATHS = {
    "buy": "/property-for-sale/find.html",
    "sale": "/property-for-sale/find.html",
    "rent": "/property-to-rent/find.html",
    "let": "/property-to-rent/find.html",
}

CHANNEL_QUERY = {
    "buy": "RES_BUY",
    "sale": "RES_BUY",
    "rent": "RES_LET",
    "let": "RES_LET",
}


def normalise_channel(channel: str | None) -> str:
    channel = (channel or "buy").strip().lower()
    if channel in {"rent", "let", "lettings", "rental", "to-rent"}:
        return "rent"
    return "buy"


def property_url(listing_id: str | int) -> str:
    return f"{BASE}/properties/{str(listing_id).strip()}"


def property_id_from_url(url_or_id: str | int) -> str:
    """Accept ``12345678``, ``/properties/12345678`` or a full URL."""
    text = str(url_or_id).strip()
    match = re.search(r"/properties/(\d+)", text)
    if match:
        return match.group(1)
    match = re.search(r"\b(\d{6,})\b", text)
    if match:
        return match.group(1)
    raise ValueError(f"cannot find a Rightmove listing id in {url_or_id!r}")


def search_url(
    location_identifier: str,
    *,
    channel: str = "buy",
    index: int = 0,
    radius: float | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    min_bedrooms: int | None = None,
    max_bedrooms: int | None = None,
    property_types: str | None = None,
    sort_type: int | None = None,
    include_sstc: bool = True,
    include_let_agreed: bool = False,
    keywords: str | None = None,
    max_days_since_added: int | None = None,
    area_size_unit: str = "sqft",
    extra: dict | None = None,
) -> str:
    """Build a search results URL.

    ``location_identifier`` is the opaque ``REGION^1234`` / ``OUTCODE^567``
    value returned by :func:`typeahead_url`; get one with
    :func:`rightmove.locations.resolve_location`.
    """
    channel_key = normalise_channel(channel)
    params: list[tuple[str, object]] = [
        ("locationIdentifier", location_identifier),
        ("index", max(0, index)),
        ("channel", CHANNEL_QUERY[channel_key]),
        ("viewType", "LIST"),
        ("sortType", 6 if sort_type is None else sort_type),
    ]
    if radius is not None:
        params.append(("radius", radius))
    if min_price is not None:
        params.append(("minPrice", min_price))
    if max_price is not None:
        params.append(("maxPrice", max_price))
    if min_bedrooms is not None:
        params.append(("minBedrooms", min_bedrooms))
    if max_bedrooms is not None:
        params.append(("maxBedrooms", max_bedrooms))
    if property_types:
        params.append(("propertyTypes", property_types))
    if keywords:
        params.append(("keywords", keywords))
    if max_days_since_added is not None:
        params.append(("maxDaysSinceAdded", max_days_since_added))
    if channel_key == "buy":
        params.append(("includeSSTC", str(bool(include_sstc)).lower()))
    else:
        params.append(("includeLetAgreed", str(bool(include_let_agreed)).lower()))
    params.extend([
        ("areaSizeUnit", area_size_unit),
        ("currencyCode", "GBP"),
        ("isFetching", "false"),
    ])
    if extra:
        params.extend(extra.items())
    return f"{BASE}{CHANNEL_PATHS[channel_key]}?{urlencode(params)}"


def typeahead_url(query: str, *, limit: int = 10) -> str:
    """Rightmove's location autocomplete.

    The endpoint needs a ``Referer`` of rightmove.co.uk and
    ``Accept: application/json`` or it returns XML / a not-found page.
    """
    cleaned = re.sub(r"[^0-9A-Za-z ]+", " ", query or "").strip()
    return (
        f"{LOS_BASE}/typeahead?query={quote(cleaned)}"
        f"&limit={limit}&exclude="
    )


_HOUSE_PRICE_SLUG = re.compile(r"[^a-z0-9]+")


def sold_prices_slug(area: str) -> str:
    """``SW1A 1AA`` -> ``sw1a-1aa``, ``Bristol`` -> ``bristol``."""
    text = unicodedata.normalize("NFKD", (area or "").strip().lower())
    text = text.replace("&", " and ")
    text = _HOUSE_PRICE_SLUG.sub("-", text).strip("-")
    if not text:
        raise ValueError(f"cannot build a sold-prices slug from {area!r}")
    return text


def sold_prices_url(area: str, *, page: int = 1, params: dict | None = None) -> str:
    """Sold-price area page, optionally paginated."""
    slug = sold_prices_slug(area)
    query: list[tuple[str, object]] = []
    if page and page > 1:
        query.append(("page", page))
    if params:
        query.extend(params.items())
    suffix = f"?{urlencode(query)}" if query else ""
    return f"{BASE}/house-prices/{slug}.html{suffix}"


_MAX_SUFFIX = re.compile(r"_max_\d+x\d+(?=\.[A-Za-z]{2,5}$)")


def original_media_url(url: str) -> str:
    """Return the full-resolution media URL.

    Rightmove thumbnails carry a ``_max_296x197`` style suffix; dropping it
    yields the original upload, which is the largest copy available.
    """
    if not url:
        return url
    cut = url.split("?", 1)[0]
    return _MAX_SUFFIX.sub("", cut) if _MAX_SUFFIX.search(cut) else cut
