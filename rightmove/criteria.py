"""Saved flat-hunting criteria, loaded from ``search_criteria.yaml``.

A criterion is either a place (``location: Bristol``) or a full Rightmove
search URL copied out of the browser (``url: https://www.rightmove.co.uk/...``),
plus the filters and must-have keywords that matter.  The YAML is the only
place a search is defined, so a scheduled hunt and a manual run look at exactly
the same listings.

Matching is intentionally conservative: a listing is reported only when every
criterion it is checked against agrees, and an unknown price (``POA``) never
satisfies a price bound.  The same functions are used for the report and for
the unit tests, so what is tested is what runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .normalize import to_float, to_int
from .search import SearchQuery
from .urls import normalise_channel

#: Friendly names -> Rightmove's current ``propertyTypes`` values.
#: Rightmove now expects the full word (``flat``), not the old ``f`` code;
#: sending a letter makes find.html answer "we couldn't find the place".
PROPERTY_TYPE_CODES = {
    "detached": "detached",
    "semi-detached": "semi-detached",
    "semi": "semi-detached",
    "terraced": "terraced",
    "terrace": "terraced",
    "flat": "flat",
    "apartment": "flat",
    "other": "other",
    "link-detached": "link-detached",
    "park-home": "park-home",
    "park home": "park-home",
    "bungalow": "bungalow",
}

#: Single-letter codes from older bookmarked Rightmove URLs still work here.
LEGACY_PROPERTY_TYPE_CODES = {
    "d": "detached",
    "s": "semi-detached",
    "t": "terraced",
    "f": "flat",
    "o": "other",
    "l": "link-detached",
    "p": "park-home",
    "b": "bungalow",
}

#: Words that count as a match for each type when reading a listing back.
PROPERTY_TYPE_WORDS = {
    "flat": ("flat", "apartment", "studio"),
    "terraced": ("terrace",),
    "semi-detached": ("semi",),
    "detached": ("detached",),
    "bungalow": ("bungalow",),
    "link-detached": ("link detached", "link-detached"),
    "park-home": ("park home", "park-home"),
    "other": ("other",),
}

#: Keys accepted under one entry of ``searches:``.
_ALLOWED_KEYS = {
    "name",
    "location",
    "url",
    "channel",
    "radius",
    "min_price",
    "max_price",
    "min_bedrooms",
    "max_bedrooms",
    "property_types",
    "keywords",
    "sort_type",
    "must_have_keywords",
    "exclude_keywords",
    "max_days_since_added",
    "max_pages",
    "details",
}


class CriteriaError(ValueError):
    """The criteria file is missing, unreadable or malformed."""


def _as_list(value: Any, *, key: str) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, (list, tuple)):
        out = []
        for item in value:
            if item is None:
                continue
            text = str(item).strip()
            if text:
                out.append(text)
        return out
    raise CriteriaError(f"{key} must be a list or a comma-separated string")


def _optional_int(value: Any, *, key: str) -> int | None:
    if value in (None, ""):
        return None
    number = to_int(value)
    if number is None:
        raise CriteriaError(f"{key} must be a whole number (got {value!r})")
    return number


def _optional_float(value: Any, *, key: str) -> float | None:
    if value in (None, ""):
        return None
    number = to_float(value)
    if number is None:
        raise CriteriaError(f"{key} must be a number (got {value!r})")
    return number


def property_types_filter(values: list[str]) -> str | None:
    """Turn friendly type names into Rightmove's ``propertyTypes`` argument."""
    if not values:
        return None
    codes = []
    for value in values:
        key = str(value).strip().lower()
        code = PROPERTY_TYPE_CODES.get(key) or LEGACY_PROPERTY_TYPE_CODES.get(key, key)
        if code and code not in codes:
            codes.append(code)
    return ",".join(codes) or None


def _type_matches(record_type: Any, wanted: str) -> bool:
    text = str(record_type or "").lower()
    if not text:
        return False
    key = str(wanted).strip().lower()
    code = (
        PROPERTY_TYPE_CODES.get(key)
        or LEGACY_PROPERTY_TYPE_CODES.get(key)
        or (key if key in PROPERTY_TYPE_WORDS else None)
    )
    if code is None:
        # An unrecognised value is treated as a word to look for.
        return key in text
    if code == "detached":
        return "detached" in text and "semi" not in text
    return any(word in text for word in PROPERTY_TYPE_WORDS.get(code, (code,)))


def _haystack(record: dict) -> str:
    parts: list[Any] = [
        record.get("title"),
        record.get("property_phrase"),
        record.get("display_address"),
        record.get("description"),
        record.get("property_type"),
    ]
    for key in ("key_features", "tags"):
        value = record.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, (list, tuple)):
            parts.extend(value)
    return " \n ".join(str(part) for part in parts if part).lower()


@dataclass
class Criterion:
    """One saved search and the rules a listing must satisfy."""

    name: str
    location: str | None = None
    url: str | None = None
    channel: str = "buy"
    radius: float | None = None
    min_price: int | None = None
    max_price: int | None = None
    min_bedrooms: int | None = None
    max_bedrooms: int | None = None
    property_types: list[str] = field(default_factory=list)
    keywords: str | None = None
    sort_type: int | None = None
    must_have_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    max_days_since_added: int | None = None
    max_pages: int | None = None
    details: bool = True

    # -- search construction ---------------------------------------------
    def filters(self) -> dict:
        """Keyword arguments for :class:`~rightmove.search.SearchQuery`."""
        return {
            "radius": self.radius,
            "min_price": self.min_price,
            "max_price": self.max_price,
            "min_bedrooms": self.min_bedrooms,
            "max_bedrooms": self.max_bedrooms,
            "property_types": property_types_filter(self.property_types),
            "keywords": self.keywords,
            "sort_type": self.sort_type,
            "max_days_since_added": self.max_days_since_added,
        }

    def query_from_url(self) -> SearchQuery:
        """Rebuild the search represented by a Rightmove results URL."""
        if not self.url:
            raise CriteriaError(f"{self.name}: no search URL to parse")
        parsed = urlparse(self.url)
        params = {
            key: values[-1] for key, values in parse_qs(parsed.query).items() if values
        }
        identifier = params.get("locationIdentifier")
        if not identifier:
            raise CriteriaError(
                f"{self.name}: the search URL has no locationIdentifier; "
                "copy the URL from Rightmove's results page"
            )
        return SearchQuery(
            location_identifier=identifier,
            channel=normalise_channel(self.channel),
            radius=_optional_float(params.get("radius"), key="radius"),
            min_price=_optional_int(params.get("minPrice"), key="minPrice"),
            max_price=_optional_int(params.get("maxPrice"), key="maxPrice"),
            min_bedrooms=_optional_int(params.get("minBedrooms"), key="minBedrooms"),
            max_bedrooms=_optional_int(params.get("maxBedrooms"), key="maxBedrooms"),
            property_types=(
                property_types_filter(
                    [part for part in params.get("propertyTypes", "").split(",") if part]
                )
                if params.get("propertyTypes")
                else None
            ),
            keywords=params.get("keywords"),
            # A results URL carries its sort in ``sortType``. Dropping it would
            # rebuild the search as "newest first" and lose the keyword
            # ranking that makes ``keywords=hmo`` useful (sortType=18).
            sort_type=_optional_int(params.get("sortType"), key="sortType"),
            max_days_since_added=_optional_int(
                params.get("maxDaysSinceAdded"), key="maxDaysSinceAdded"
            ),
        )

    def apply_to(self, query: SearchQuery) -> SearchQuery:
        """Overlay the YAML's explicit filters on top of a URL-derived search."""
        overrides = {
            key: value for key, value in self.filters().items() if value is not None
        }
        return replace(query, **overrides) if overrides else query

    # -- matching ---------------------------------------------------------
    def rejection(self, record: dict) -> str | None:
        """Why a listing does not qualify, or ``None`` when it does."""
        if record.get("is_active") == 0:
            return "no longer active"

        amount = record.get("price_amount")
        if self.min_price is not None:
            if amount is None:
                return "price unknown"
            if int(amount) < self.min_price:
                return "below the minimum price"
        if self.max_price is not None:
            if amount is None:
                return "price unknown"
            if int(amount) > self.max_price:
                return "above the maximum price"

        bedrooms = record.get("bedrooms")
        if self.min_bedrooms is not None:
            if bedrooms is None:
                return "bedrooms unknown"
            if int(bedrooms) < self.min_bedrooms:
                return "too few bedrooms"
        if self.max_bedrooms is not None:
            if bedrooms is None:
                return "bedrooms unknown"
            if int(bedrooms) > self.max_bedrooms:
                return "too many bedrooms"

        if self.property_types and not any(
            _type_matches(record.get("property_type"), wanted)
            for wanted in self.property_types
        ):
            return "property type does not match"

        text = _haystack(record)
        for keyword in self.must_have_keywords:
            if keyword.lower() not in text:
                return f"missing must-have keyword {keyword!r}"
        for keyword in self.exclude_keywords:
            if keyword.lower() in text:
                return f"contains excluded keyword {keyword!r}"
        return None

    def matches(self, record: dict) -> bool:
        return self.rejection(record) is None

    # -- display ----------------------------------------------------------
    @property
    def label(self) -> str:
        return self.location or self.url or "search"

    @property
    def describe(self) -> str:
        bits = [self.channel]
        if self.min_price or self.max_price:
            low = f"£{self.min_price:,}" if self.min_price else "any"
            high = f"£{self.max_price:,}" if self.max_price else "any"
            bits.append(f"{low}–{high}")
        if self.min_bedrooms:
            bits.append(f"{self.min_bedrooms}+ bed")
        if self.property_types:
            bits.append("/".join(self.property_types))
        return ", ".join(bits)


def _parse_entry(raw: Any, index: int) -> Criterion:
    if not isinstance(raw, dict):
        raise CriteriaError(f"searches[{index}] must be a mapping")
    unknown = sorted(set(raw) - _ALLOWED_KEYS)
    if unknown:
        raise CriteriaError(
            f"searches[{index}] has unknown key(s): {', '.join(unknown)}. "
            f"Allowed: {', '.join(sorted(_ALLOWED_KEYS))}"
        )

    location = raw.get("location")
    url = raw.get("url")
    location = str(location).strip() if location not in (None, "") else None
    url = str(url).strip() if url not in (None, "") else None
    if not location and not url:
        raise CriteriaError(f"searches[{index}] needs a location or a url")

    channel = raw.get("channel")
    if channel in (None, ""):
        channel = "rent" if url and "/property-to-rent" in url else "buy"
    channel = normalise_channel(str(channel))

    name = raw.get("name")
    name = str(name).strip() if name not in (None, "") else (location or f"search {index + 1}")

    details = raw.get("details", True)
    if isinstance(details, str):
        details = details.strip().lower() not in {"0", "false", "no", "off"}

    return Criterion(
        name=name,
        location=location,
        url=url,
        channel=channel,
        radius=_optional_float(raw.get("radius"), key="radius"),
        min_price=_optional_int(raw.get("min_price"), key="min_price"),
        max_price=_optional_int(raw.get("max_price"), key="max_price"),
        min_bedrooms=_optional_int(raw.get("min_bedrooms"), key="min_bedrooms"),
        max_bedrooms=_optional_int(raw.get("max_bedrooms"), key="max_bedrooms"),
        property_types=_as_list(raw.get("property_types"), key="property_types"),
        keywords=(
            str(raw["keywords"]).strip() if raw.get("keywords") not in (None, "") else None
        ),
        sort_type=_optional_int(raw.get("sort_type"), key="sort_type"),
        must_have_keywords=_as_list(
            raw.get("must_have_keywords"), key="must_have_keywords"
        ),
        exclude_keywords=_as_list(raw.get("exclude_keywords"), key="exclude_keywords"),
        max_days_since_added=_optional_int(
            raw.get("max_days_since_added"), key="max_days_since_added"
        ),
        max_pages=_optional_int(raw.get("max_pages"), key="max_pages"),
        details=bool(details),
    )


def load_criteria(path: Path | str) -> list[Criterion]:
    """Read ``search_criteria.yaml`` into a list of :class:`Criterion`.

    Accepts either a ``searches:`` mapping (the documented form) or a bare
    YAML list, so a trimmed file is still valid.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CriteriaError(f"cannot read {path}: {exc}") from exc
    if not text.strip():
        raise CriteriaError(f"{path} is empty")

    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise CriteriaError(
            "PyYAML is required to read search criteria; install it with "
            "`pip install pyyaml`"
        ) from exc

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise CriteriaError(f"{path} is not valid YAML: {exc}") from exc

    if isinstance(data, dict):
        entries = data.get("searches")
        extras = sorted(set(data) - {"searches"})
        if extras:
            raise CriteriaError(
                f"{path} has unknown top-level key(s): {', '.join(extras)}"
            )
    else:
        entries = data
    if not isinstance(entries, list) or not entries:
        raise CriteriaError(f"{path} must contain a non-empty 'searches:' list")

    criteria = [_parse_entry(raw, index) for index, raw in enumerate(entries)]
    names = [criterion.name for criterion in criteria]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise CriteriaError(f"duplicate search name(s): {', '.join(duplicates)}")
    return criteria
