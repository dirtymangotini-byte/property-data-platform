"""Turn raw Rightmove payloads into one flat, JSON-safe record.

Rightmove's payloads differ slightly between builds (``text`` vs ``texts``,
``propertyHistory`` vs ``listingHistory``, ``prices.primaryPrice`` string vs
object), so every field is read through :func:`dig`, which tries a list of
paths and returns the first one that exists.  That keeps the scraper working
when Rightmove reshuffles their JSON.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import re
import unicodedata
from typing import Any

from .urls import original_media_url, property_url

SQFT_PER_SQM = 10.763910416709722
SQM_PER_SQFT = 1.0 / SQFT_PER_SQM

_MISSING = object()


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------
def dig(payload: Any, *paths: str, default=None):
    """Return the first non-empty value found at any of the dotted ``paths``."""
    for path in paths:
        current = payload
        for part in path.split("."):
            if isinstance(current, dict):
                if part not in current:
                    current = _MISSING
                    break
                current = current[part]
            elif isinstance(current, (list, tuple)) and part.isdigit():
                index = int(part)
                if index >= len(current):
                    current = _MISSING
                    break
                current = current[index]
            else:
                current = _MISSING
                break
        if current is not _MISSING and current is not None and current != "" and current != []:
            return current
    return default


_NUMBER_RE = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUMBER_RE.search(str(value))
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return None


def to_int(value: Any) -> int | None:
    number = to_float(value)
    return int(number) if number is not None else None


_TAG_RE = re.compile(r"<[^>]+>")
_BREAK_RE = re.compile(r"<\s*(br|/p|/li|/div)\s*/?\s*>", re.I)


def property_key(address: str | None, postcode: str | None = None) -> str | None:
    """Stable identity for a property, for matching a sale to a listing.

    Exact and conservative: punctuation, accents, case and the postcode are
    normalised, but the street text must agree.  Two listings at the same
    address and postcode map to the same key; anything fuzzier is left alone.
    """
    if not address:
        return None
    text = str(address)
    code = re.sub(r"[^a-z0-9]", "", str(postcode or "").lower())
    if postcode:
        text = re.sub(re.escape(str(postcode).strip()), " ", text, flags=re.I)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    return f"{text}|{code}" if code else text


def strip_html(value: Any) -> str | None:
    if not value:
        return None
    text = _BREAK_RE.sub("\n", str(value))
    text = _TAG_RE.sub("", text)
    text = _html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or None


def _iso_date(value: Any) -> str | None:
    """Best-effort ISO-8601 date from Rightmove's several date formats."""
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        stamp = float(value)
        if stamp > 1e11:      # milliseconds
            stamp /= 1000.0
        try:
            return _dt.datetime.utcfromtimestamp(stamp).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    match = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if match:
        return f"{match.group(3)}-{int(match.group(2)):02d}-{int(match.group(1)):02d}"
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %Y", "%b %Y", "%d-%b-%Y"):
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return text


# ---------------------------------------------------------------------------
# price
# ---------------------------------------------------------------------------
_PRICE_QUALIFIERS = (
    "offers in excess of",
    "offers in the region of",
    "offers over",
    "auction guide price",
    "guide price",
    "fixed price",
    "shared ownership",
    "sale by auction",
    "price on application",
    "offers around",
    "from",
    "poa",
)

_PRICE_PERIODS = (
    ("per calendar month", "month"),
    ("per month", "month"),
    ("per week", "week"),
    ("per annum", "year"),
    ("pcm", "month"),
    ("pw", "week"),
    ("pa", "year"),
)


def parse_price(value: Any) -> dict:
    """Split a Rightmove price into display text, integer amount and qualifier.

    >>> parse_price("Guide price £450,000")
    {'display': 'Guide price £450,000', 'amount': 450000, 'qualifier': 'guide price', 'period': None}
    >>> parse_price("£1,250 pcm")["period"]
    'month'
    >>> parse_price("POA")["amount"] is None
    True
    """
    result = {"display": None, "amount": None, "qualifier": None, "period": None}
    if value is None or value == "":
        return result
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        result["amount"] = int(value)
        result["display"] = f"£{int(value):,}"
        return result

    if isinstance(value, dict):
        amount = dig(value, "amount", "price", "value")
        display = dig(value, "displayPrice", "display", "primaryPrice")
        if display is None and amount is not None:
            display = f"£{int(to_float(amount) or 0):,}"
        parsed = parse_price(display if display is not None else amount)
        if parsed["amount"] is None:
            parsed["amount"] = to_int(amount)
        return parsed

    text = str(value).strip()
    if not text:
        return result
    result["display"] = text
    lowered = text.lower()
    for qualifier in sorted(_PRICE_QUALIFIERS, key=len, reverse=True):
        if qualifier in lowered:
            result["qualifier"] = qualifier
            break
    for needle, unit in _PRICE_PERIODS:
        if re.search(rf"\b{re.escape(needle)}\b", lowered):
            result["period"] = unit
            break
    result["amount"] = to_int(text)
    return result


# ---------------------------------------------------------------------------
# size
# ---------------------------------------------------------------------------
_UNIT_KEYS_IMPERIAL = {"sqft", "ft2", "sqfeet", "squarefeet", "squarefoot"}
_UNIT_KEYS_METRIC = {"sqm", "m2", "sqmetres", "sqmeters", "squaremetres", "squaremeters"}


def _unit_key(unit: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(unit or "").lower())


def normalise_size(sizings: Any) -> dict:
    """Normalise Rightmove's ``sizings`` array into ``{sqft, sqm, source}``."""
    result: dict[str, Any] = {"sqft": None, "sqm": None, "source": None, "raw": sizings}
    if isinstance(sizings, dict):
        entries: list = [sizings]
    elif isinstance(sizings, list):
        entries = sizings
    else:
        entries = []

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key = _unit_key(dig(entry, "unit", "sizeUnit", "units", default=""))
        value = to_float(
            dig(entry, "maximumSize", "maximum", "max", "minimumSize", "minimum", "min", "size", "value")
        )
        if value is None or value <= 0:
            continue
        if key in _UNIT_KEYS_IMPERIAL:
            result["sqft"] = value
        elif key in _UNIT_KEYS_METRIC:
            result["sqm"] = value
        else:
            continue
        result["source"] = "rightmove_sizings"

    if result["sqft"] and not result["sqm"]:
        result["sqm"] = round(result["sqft"] * SQM_PER_SQFT, 1)
    elif result["sqm"] and not result["sqft"]:
        result["sqft"] = round(result["sqm"] * SQFT_PER_SQM)
    return result


# ---------------------------------------------------------------------------
# status and history
# ---------------------------------------------------------------------------
def derive_status(status: Any, tags: Any) -> str:
    """Reduce Rightmove's status flags into one canonical state."""
    tag_set = {str(tag).upper() for tag in (tags or []) if tag}
    status = status if isinstance(status, dict) else {}

    if dig(status, "archived") is True or "ARCHIVED" in tag_set:
        return "archived"
    if dig(status, "soldSTC", "soldStc", "soldStcStatus") is True or "SOLD_STC" in tag_set:
        return "sold_stc"
    if dig(status, "underOffer") is True or "UNDER_OFFER" in tag_set:
        return "under_offer"
    if dig(status, "letAgreed") is True or "LET_AGREED" in tag_set:
        return "let_agreed"
    if dig(status, "stc") is True or "STC" in tag_set:
        return "stc"
    if "SOLD" in tag_set:
        return "sold"
    if dig(status, "published") is False:
        return "unpublished"
    return "available"


_HISTORY_KEYS = (
    "propertyHistory",
    "priceHistory",
    "listingHistory",
    "listingUpdates",
    "history",
    "listingUpdate",
)
_EVENT_KEYS = ("event", "listingUpdateReason", "transactionType", "status", "type", "eventType")


def _as_history_list(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    if isinstance(raw, dict):
        for key in ("listingUpdate", "propertyHistory", "history", "events", "updates"):
            nested = raw.get(key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
        if any(key in raw for key in ("date", "price", "event", "listingUpdateDate")):
            return [raw]
    return []


def normalise_history(payload: dict) -> list[dict]:
    """Collect every dated price/status event in the payload, de-duplicated.

    Rightmove keeps both a Land-Registry-style sale history and an
    advertising history (listed, reduced, under offer); both matter for
    "what changed and when".
    """
    entries: list[dict] = []
    for key in _HISTORY_KEYS:
        entries.extend(_as_history_list(payload.get(key)))

    collected: list[dict] = []
    seen: set[tuple] = set()
    seen_dates: set[str] = set()
    for entry in entries:
        date = _iso_date(
            dig(entry, "date", "listingUpdateDate", "priceChangeDate", "dateSold", "dateChanged", "dateAdded")
        )
        price = parse_price(dig(entry, "price", "displayPrice", "primaryPrice", "priceValue", "newPrice"))
        event = None
        for key in _EVENT_KEYS:
            value = dig(entry, key)
            if isinstance(value, str) and value.strip():
                event = value.strip()
                break
        if event is None:
            event = "Listed"
        # Rightmove often reports the same event twice (once in the property
        # history, once in listingUpdate) with different wording. Same date and
        # same price means the same event, so the first wording wins.
        signature = (date, price["amount"])
        if signature in seen:
            continue
        # A listingUpdate row carries no price; if that date is already
        # covered by a priced entry, it is the same event.
        if price["amount"] is None and date is not None and date in seen_dates:
            continue
        seen.add(signature)
        if date is not None:
            seen_dates.add(date)
        collected.append(
            {
                "date": date,
                "price": price["display"],
                "price_amount": price["amount"],
                "event": event,
            }
        )

    collected.sort(key=lambda item: (item["date"] or "", item["price_amount"] or 0))
    return collected


# ---------------------------------------------------------------------------
# media
# ---------------------------------------------------------------------------
def _media_list(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, str):
            url = item
            caption = None
            width = height = None
        elif isinstance(item, dict):
            url = dig(item, "url", "srcUrl", "src", "path")
            caption = strip_html(dig(item, "caption", "alt", "description", "name"))
            width = to_int(dig(item, "width", "maxWidth"))
            height = to_int(dig(item, "height", "maxHeight"))
        else:
            continue
        if not url:
            continue
        out.append(
            {
                "url": original_media_url(str(url)),
                "caption": caption,
                "width": width,
                "height": height,
            }
        )
    return out


def _stations(raw: Any) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "name": dig(item, "name", "stationName"),
                "distance": to_float(dig(item, "distance", "distanceValue")),
                "unit": dig(item, "unit", "distanceUnit", default="miles"),
                "types": dig(item, "types", "stationTypes", default=[]),
            }
        )
    return [station for station in out if station["name"]]


# ---------------------------------------------------------------------------
# the main normaliser
# ---------------------------------------------------------------------------
def normalize_property(
    payload: dict,
    *,
    listing_id: str | int | None = None,
    url: str | None = None,
    channel: str | None = None,
    observed_at: str | None = None,
    keep_raw: bool = False,
    html: str | None = None,
) -> dict:
    """Flatten a Rightmove listing payload into one record.

    Every field is optional: a missing value becomes ``None`` rather than an
    exception, so a schema change degrades rather than breaks the crawl.
    """
    if not isinstance(payload, dict):
        raise ValueError("normalize_property expects a dict payload")

    resolved_id = str(
        listing_id
        or dig(payload, "id", "propertyId", "listingId", "propertyNumber", default="")
        or ""
    ).strip()
    if not resolved_id:
        raise ValueError("payload has no listing id")

    prices = dig(payload, "prices", "price", default={}) or {}
    if not isinstance(prices, dict):
        prices = {"primaryPrice": prices}
    primary = dig(prices, "primaryPrice", "displayPrice", "primaryPriceDisplay", "amount")
    price = parse_price(primary)
    secondary = dig(prices, "secondaryPrice", "secondaryPriceDisplay")
    price_per_sqft = parse_price(dig(prices, "pricePerSqFt", "pricePerSquareFoot"))["amount"]

    address = dig(payload, "address", default={}) or {}
    if not isinstance(address, dict):
        address = {"displayAddress": str(address)}
    display_address = strip_html(dig(address, "displayAddress", "displayAddressLine", "address1"))
    outcode = dig(address, "outcode", "outCode")
    incode = dig(address, "incode", "inCode")
    postcode = " ".join(part for part in (outcode, incode) if part) or dig(
        address, "postcode", "postCode"
    )

    latitude = to_float(
        dig(payload, "location.latitude", "address.latitude", "address.location.latitude", "latitude")
    )
    longitude = to_float(
        dig(payload, "location.longitude", "address.longitude", "address.location.longitude", "longitude")
    )

    description = strip_html(dig(payload, "text.description", "texts.description", "description", "summary"))
    page_title = dig(payload, "text.pageTitle", "texts.pageTitle", "pageTitle")
    phrase = dig(payload, "text.propertyPhrase", "texts.propertyPhrase", "propertyPhrase")

    key_features = dig(payload, "keyFeatures", "features", default=[]) or []
    if isinstance(key_features, str):
        key_features = [key_features]
    key_features = [strip_html(item) for item in key_features if item]

    tenure_raw = dig(payload, "tenure", default={}) or {}
    if not isinstance(tenure_raw, dict):
        tenure_raw = {"tenureType": str(tenure_raw)}
    tenure_type = dig(tenure_raw, "tenureType", "type")
    if tenure_type:
        tenure_type = str(tenure_type).strip().lower()

    epc = dig(payload, "epc", "energyPerformance", "epcData", default={}) or {}
    if not isinstance(epc, dict):
        epc = {}

    customer = dig(payload, "customer", "agent", "branch", default={}) or {}
    if not isinstance(customer, dict):
        customer = {}

    telephone = dig(payload, "contactInfo.telephoneNumbers.localNumber", "contactInfo.telephoneNumber")
    if not telephone:
        telephone = dig(customer, "telephoneNumber", "phone")

    transaction = dig(payload, "transactionType", "channel")
    resolved_channel = channel or ("rent" if str(transaction).upper().startswith("RENT") else "buy")

    size = normalise_size(dig(payload, "sizings", "sizing", "size", default=None))
    history = normalise_history(payload)
    tags = dig(payload, "tags", default=[]) or []

    status = derive_status(dig(payload, "status", default={}), tags)

    images = _media_list(dig(payload, "images", "propertyImages.images", default=[]))
    floorplans = _media_list(dig(payload, "floorplans", "floorPlan", default=[]))
    brochures = _media_list(dig(payload, "brochures", "brochure", default=[]))
    virtual_tours = _media_list(dig(payload, "virtualTours", "virtualTour", default=[]))

    first_visible = _iso_date(
        dig(payload, "firstVisibleDate", "listingUpdate.listingUpdateDate", "addedOrReduced", "listingDate")
    )

    record: dict[str, Any] = {
        "listing_id": resolved_id,
        "url": url or property_url(resolved_id),
        "channel": resolved_channel,
        "observed_at": observed_at,
        "status": status,
        "tags": [str(tag) for tag in tags] if isinstance(tags, list) else [],

        # price
        "price": price["display"],
        "price_amount": price["amount"],
        "price_qualifier": price["qualifier"],
        "price_period": price["period"],
        "secondary_price": secondary,
        "price_per_sqft": price_per_sqft,

        # place
        "display_address": display_address,
        "postcode": postcode,
        "outcode": outcode,
        "incode": incode,
        "latitude": latitude,
        "longitude": longitude,
        "uk_country": dig(address, "ukCountry", "country"),
        "country_code": dig(address, "countryCode"),

        # description
        "property_type": dig(payload, "propertySubType", "propertyType", "propertyStyle"),
        "bedrooms": to_int(dig(payload, "bedrooms", "bedroomCount")),
        "bathrooms": to_int(dig(payload, "bathrooms", "bathroomCount")),
        "receptions": to_int(dig(payload, "receptions", "receptionRooms", "livingRooms")),
        "title": page_title,
        "property_phrase": phrase,
        "description": description,
        "key_features": key_features,

        # size / tenure / tax / energy
        "size_sqft": size["sqft"],
        "size_sqm": size["sqm"],
        "size_source": size["source"],
        "tenure": tenure_type,
        "lease_years_remaining": to_int(dig(tenure_raw, "yearsRemaining", "leaseYearsRemaining")),
        "ground_rent": dig(tenure_raw, "groundRent", "groundRentPerAnnum"),
        "service_charge": dig(tenure_raw, "serviceCharge", "serviceChargePerAnnum"),
        "council_tax_band": dig(payload, "councilTaxBand", "councilTax.band", "councilTaxBands.0"),
        "epc_current": dig(epc, "currentRating", "current", "currentEnergyRating"),
        "epc_potential": dig(epc, "potentialRating", "potential", "potentialEnergyRating"),

        # agent
        "agent_name": dig(customer, "branchName", "name"),
        "agent_company": dig(customer, "companyName", "company"),
        "agent_address": dig(customer, "displayAddress", "address"),
        "agent_phone": telephone,
        "agent_branch_id": dig(customer, "branchId", "id"),

        # media
        "image_count": len(images),
        "images": images,
        "floorplans": floorplans,
        "brochures": brochures,
        "virtual_tours": virtual_tours,

        # geography
        "nearest_stations": _stations(dig(payload, "nearestStations", "stations", default=[])),

        # history
        "first_visible_date": first_visible,
        "history": history,

        # rentals
        "let_available_date": _iso_date(dig(payload, "letAvailableDate", "availableDate")),
        "furnish_type": dig(payload, "furnishType", "furnishing"),
        "deposit": dig(payload, "deposit", "depositAmount"),
        "let_type": dig(payload, "letType"),

        # provenance
        "nearby_sold_url": dig(payload, "nearbySoldPropertiesUrl", "soldPropertiesUrl"),
    }

    if keep_raw:
        record["raw"] = payload
        if html:
            record["raw_html"] = html
    return record


# ---------------------------------------------------------------------------
# search cards
# ---------------------------------------------------------------------------
def normalize_search_card(card: dict, *, channel: str = "buy") -> dict:
    """Flatten one result card from a ``find.html`` page."""
    if not isinstance(card, dict):
        raise ValueError("search card must be a dict")

    nested = dig(card, "propertyData", default=None)
    source = nested if isinstance(nested, dict) else card

    listing_id = str(dig(source, "id", "propertyId", "listingId", default="") or "").strip()
    raw_url = dig(source, "propertyUrl", "url", "propertyUrlPath", default="")
    if not listing_id:
        match = re.search(r"/properties/(\d+)", str(raw_url))
        if match:
            listing_id = match.group(1)

    price_value = dig(source, "price", "prices.primaryPrice", "displayPrice", "price.displayPrices.0.displayPrice")
    if isinstance(price_value, dict):
        price_value = dig(price_value, "displayPrices.0.displayPrice", "amount", "primaryPrice")
    price = parse_price(price_value)

    image_url = dig(
        source,
        "propertyImages.images.0.srcUrl",
        "propertyImages.images.0.url",
        "images.0.url",
        "images.0.srcUrl",
        "image.url",
        "photo",
    )

    return {
        "listing_id": listing_id,
        "url": property_url(listing_id) if listing_id else None,
        "channel": channel,
        "display_address": strip_html(dig(source, "displayAddress", "address.displayAddress", "address")),
        "price": price["display"],
        "price_amount": price["amount"],
        "price_qualifier": price["qualifier"],
        "price_period": price["period"],
        "bedrooms": to_int(dig(source, "bedrooms", "bedroomCount")),
        "bathrooms": to_int(dig(source, "bathrooms", "bathroomCount")),
        "property_type": dig(source, "propertySubType", "propertyType"),
        "summary": strip_html(dig(source, "summary", "text.description")),
        "first_visible_date": _iso_date(dig(source, "firstVisibleDate", "listingUpdate.listingUpdateDate")),
        "added_or_reduced": dig(source, "listingUpdate.listingUpdateReason", "addedOrReduced"),
        "status": derive_status(dig(source, "status", default={}), dig(source, "tags", default=[])),
        "agent_name": dig(source, "customer.branchName", "customer.name", "agent.name"),
        "agent_company": dig(source, "customer.companyName", "agent.company"),
        "image_url": original_media_url(str(image_url)) if image_url else None,
        "postcode": dig(source, "address.outcode", "postcode"),
        "latitude": to_float(dig(source, "location.latitude", "address.latitude", "latitude")),
        "longitude": to_float(dig(source, "location.longitude", "address.longitude", "longitude")),
    }
