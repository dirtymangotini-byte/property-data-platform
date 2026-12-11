"""Resolve place names, postcodes and outcodes to Rightmove identifiers.

Rightmove searches are not keyed on text; they use an opaque
``locationIdentifier`` such as ``REGION^87490``, ``OUTCODE^2118``,
``POSTCODE^1234567`` or ``STATION^9491``.  The public autocomplete endpoint
returns those, and the values are stable, so they are cached on disk.
"""

from __future__ import annotations

import json
import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .errors import FetchError
from .http import HttpClient
from .urls import typeahead_url

log = logging.getLogger(__name__)

#: locationIdentifier shapes accepted straight from the user.
_IDENTIFIER_RE = re.compile(r"^(REGION|OUTCODE|POSTCODE|STATION|BRANCH|STREET|AREA)\^\d+$", re.I)


@dataclass
class Location:
    identifier: str
    type: str
    id: str
    display_name: str | None = None
    postcode: str | None = None
    country: str | None = None

    def to_dict(self) -> dict:
        return {
            "location_identifier": self.identifier,
            "type": self.type,
            "id": self.id,
            "display_name": self.display_name,
            "postcode": self.postcode,
            "country": self.country,
        }


class LocationResolver:
    """Typeahead lookups, memoised in memory and in ``data/locations.json``."""

    def __init__(self, client: HttpClient, cache_path: Path | None = None):
        self.client = client
        self.cache_path = cache_path
        self._memory: dict[str, list[Location]] = {}
        self._disk: dict[str, list[dict]] = {}
        if cache_path and cache_path.exists():
            try:
                self._disk = json.loads(cache_path.read_text("utf-8"))
            except (OSError, ValueError):
                self._disk = {}

    # -- public API ------------------------------------------------------
    def lookup(self, query: str, limit: int = 10) -> list[Location]:
        query = (query or "").strip()
        if not query:
            raise ValueError("empty location query")

        if _IDENTIFIER_RE.match(query):
            kind, _, ident = query.partition("^")
            return [Location(identifier=query, type=kind.upper(), id=ident, display_name=query)]

        key = query.lower()
        if key in self._memory:
            return self._memory[key]

        if key in self._disk:
            locations = [Location(**item) for item in self._disk[key]]
            self._memory[key] = locations
            return locations

        locations = self._fetch(query, limit)
        self._memory[key] = locations
        self._disk[key] = [location.to_dict() for location in locations]
        self._persist()
        return locations

    def resolve(self, query: str) -> Location:
        """Return the single best match, or raise with the candidates listed."""
        matches = self.lookup(query)
        if not matches:
            raise FetchError(
                f"no Rightmove location matched {query!r}. "
                "Try a postcode, an outcode (e.g. SW1A) or a town name."
            )
        # Prefer a real region/town over a station or street.
        for wanted in ("REGION", "POSTCODE", "OUTCODE"):
            for match in matches:
                if match.type.upper() == wanted:
                    return match
        return matches[0]

    # -- internals -------------------------------------------------------
    def _fetch(self, query: str, limit: int) -> list[Location]:
        url = typeahead_url(query, limit=limit)
        response = self.client.get(
            url,
            headers={"Referer": "https://www.rightmove.co.uk/", "Accept": "application/json"},
            accept="application/json",
        )
        if not response.ok:
            raise FetchError(f"typeahead returned HTTP {response.status} for {query!r}")

        return parse_typeahead_text(response.text)

    def _persist(self) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._disk, indent=2), "utf-8")
        except OSError as exc:  # pragma: no cover
            log.debug("could not persist location cache: %s", exc)


def parse_typeahead_text(text: str) -> list[Location]:
    """Parse Rightmove's typeahead in any shape a fetch route returns.

    Direct requests get JSON.  Reader proxies may return the same DTO as XML
    (Jina renders it as ``<TypeaheadDTO><matches>...``) or as a markdown
    document, so all three forms are accepted.
    """
    text = (text or "").strip()
    if not text:
        return []

    if text[0] in "[{":
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if payload is not None:
            return _parse_json_typeahead(payload)

    lowered = text[:400].lower()
    if "<matches" in text.lower() or "typeaheaddto" in lowered:
        return _parse_xml_typeahead(text)

    # Older builds answered with a ``^``-delimited string.
    return _parse_legacy_typeahead(text)


def _location_from_item(item: dict) -> Location | None:
    kind = str(item.get("type") or "").upper()
    ident = str(item.get("id") or "").strip()
    if not kind or not ident:
        return None
    return Location(
        identifier=f"{kind}^{ident}",
        type=kind,
        id=ident,
        display_name=item.get("displayName") or item.get("displayname") or item.get("name"),
        postcode=item.get("postcode"),
        country=item.get("country"),
    )


def _parse_json_typeahead(payload: object) -> list[Location]:
    matches = payload.get("matches") if isinstance(payload, dict) else payload
    if not isinstance(matches, list):
        return []
    locations = []
    for item in matches:
        if not isinstance(item, dict):
            continue
        location = _location_from_item(item)
        if location is not None:
            locations.append(location)
    return locations


def _parse_xml_typeahead(text: str) -> list[Location]:
    """Parse ``<TypeaheadDTO><matches><matches>...`` from a reader."""
    locations: list[Location] = []
    seen: set[str] = set()

    def tag(element) -> str:
        return element.tag.rsplit("}", 1)[-1].lower()

    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        root = None

    if root is not None:
        for element in root.iter():
            if tag(element) != "matches":
                continue
            fields = {
                tag(child): (child.text or "").strip()
                for child in element
                if child.text
            }
            location = _location_from_item(
                {
                    "id": fields.get("id"),
                    "type": fields.get("type"),
                    "displayName": fields.get("displayname"),
                    "postcode": fields.get("postcode"),
                    "country": fields.get("country"),
                }
            )
            if location is not None and location.identifier not in seen:
                seen.add(location.identifier)
                locations.append(location)
        if locations:
            return locations

    # Malformed or truncated XML: read the inner match blocks directly.
    for block in re.finditer(r"<matches\b[^>]*>(.*?)</matches>", text, re.S | re.I):
        body = block.group(1)
        fields = {}
        for name in ("id", "type", "displayName", "displayname", "postcode", "country"):
            match = re.search(rf"<{name}\b[^>]*>([^<]*)", body, re.I)
            if match:
                fields[name.lower()] = match.group(1).strip()
        location = _location_from_item(
            {
                "id": fields.get("id"),
                "type": fields.get("type"),
                "displayName": fields.get("displayname"),
                "postcode": fields.get("postcode"),
                "country": fields.get("country"),
            }
        )
        if location is not None and location.identifier not in seen:
            seen.add(location.identifier)
            locations.append(location)
    return locations


def _parse_legacy_typeahead(text: str) -> list[Location]:
    """Handle ``^``-delimited typeahead responses from older builds."""
    locations: list[Location] = []
    for line in text.splitlines():
        parts = line.split("^")
        if len(parts) < 3:
            continue
        kind, ident, name = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if not kind or not ident:
            continue
        locations.append(
            Location(identifier=f"{kind.upper()}^{ident}", type=kind.upper(), id=ident, display_name=name)
        )
    return locations
