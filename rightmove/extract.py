"""Pull the JSON payloads Rightmove embeds in its page source.

Rightmove ships data three ways, all of which appear in the initial HTML:

* ``<script id="__NEXT_DATA__" type="application/json">{...}</script>`` on
  search pages (Next.js).
* ``window.__PAGE_MODEL = {...}`` on property pages, holding ``propertyData``.
  Older/alternate builds use ``window.PROPERTY_DATA`` or ``window.jsonModel``.
* ``<script type="application/ld+json">`` schema.org blocks alongside both.

Nothing here renders JavaScript; it only reads what the server already sent.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Iterator

from .errors import ParseError

log = logging.getLogger(__name__)

_DECODER = json.JSONDecoder()

#: Variable names seen carrying the listing model, most specific first.
PROPERTY_MODEL_VARS = (
    "__PAGE_MODEL",
    "PAGE_MODEL",
    "PROPERTY_DATA",
    "jsonModel",
    "__INITIAL_STATE__",
    "__PRELOADED_STATE__",
)

NEXT_DATA_RE = re.compile(
    r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', re.S | re.I
)
LD_JSON_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I
)


def _decode_at(text: str, index: int) -> Any:
    """json-decode starting at ``index``, skipping whitespace."""
    length = len(text)
    while index < length and text[index] in " \t\r\n":
        index += 1
    if index >= length:
        raise ValueError("nothing to decode")
    value, _ = _DECODER.raw_decode(text, index)
    return value


def iter_json_objects(text: str) -> Iterator[dict]:
    """Yield every top-level JSON object embedded in a blob of JavaScript."""
    position = 0
    length = len(text)
    while position < length:
        start = text.find("{", position)
        if start == -1:
            return
        try:
            value, end = _DECODER.raw_decode(text, start)
        except ValueError:
            position = start + 1
            continue
        if isinstance(value, dict):
            yield value
        position = start + max(end, 1)


def decode_indexed_payload(payload: list) -> Any:
    """Decode a flat, index-referenced JSON array.

    Reader proxies (Jina does this) compress an inline JavaScript object into
    ``{"data": "[...]", "encoding": "on"}``, where each object maps keys to
    positions in one flat array and each list holds positions too.  Primitives
    reached through a position are literal values, so only dict values and list
    elements are followed as references.
    """
    if not isinstance(payload, list) or not payload:
        raise ValueError("indexed payload is not a non-empty list")

    def materialise(value: Any, depth: int = 0) -> Any:
        if depth > 80:
            raise ValueError("indexed payload is too deep")
        if isinstance(value, dict):
            return {key: deref(item, depth + 1) for key, item in value.items()}
        if isinstance(value, list):
            return [deref(item, depth + 1) for item in value]
        return value

    def deref(item: Any, depth: int) -> Any:
        if isinstance(item, int) and not isinstance(item, bool):
            if not 0 <= item < len(payload):
                raise IndexError(f"index {item} outside payload")
            return materialise(payload[item], depth)
        return item

    return materialise(payload[0])


def unwrap_encoded(value: Any) -> Any:
    """Undo a reader's ``{"data": ..., "encoding": "on"}`` wrapper."""
    if not isinstance(value, dict):
        return value
    if "data" not in value or "encoding" not in value:
        return value
    if str(value.get("encoding")).strip().lower() not in {"on", "true", "1"}:
        return value
    raw = value.get("data")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return value
    if not isinstance(raw, list):
        return value
    try:
        return decode_indexed_payload(raw)
    except (IndexError, ValueError, RecursionError) as exc:
        log.debug("could not decode an indexed reader payload: %s", exc)
        return value


def extract_assigned_json(html: str, names: tuple[str, ...] | list[str]) -> dict | None:
    """Find ``window.<name> = {...}`` and decode the object."""
    for name in names:
        pattern = re.compile(r"(?:window\s*\.\s*)?" + re.escape(name) + r"\s*=\s*")
        for match in pattern.finditer(html):
            try:
                value = _decode_at(html, match.end())
            except ValueError:
                continue
            if isinstance(value, dict):
                return value
    return None


def extract_next_data(html: str) -> dict | None:
    match = NEXT_DATA_RE.search(html)
    if not match:
        return None
    try:
        value = json.loads(match.group(1))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def extract_ld_json(html: str) -> list[Any]:
    blocks: list[Any] = []
    for match in LD_JSON_RE.finditer(html):
        try:
            blocks.append(json.loads(match.group(1)))
        except ValueError:
            continue
    return blocks


def _looks_like_property(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    keys = set(node)
    return bool(
        {"prices", "address", "propertySubType", "bedrooms"} & keys
        or {"displayAddress", "price", "propertyUrl"} <= keys
    )


def _find_property_data(node: Any, depth: int = 0) -> dict | None:
    """Walk a JSON graph looking for the listing object."""
    if depth > 12:
        return None
    if isinstance(node, dict):
        for key in ("propertyData", "property", "listing"):
            child = node.get(key)
            if _looks_like_property(child):
                return child
        if _looks_like_property(node) and ("id" in node or "propertyUrl" in node):
            return node
        for value in node.values():
            found = _find_property_data(value, depth + 1)
            if found is not None:
                return found
    elif isinstance(node, list):
        for item in node[:60]:
            found = _find_property_data(item, depth + 1)
            if found is not None:
                return found
    return None


def extract_property_payload(html: str) -> dict:
    """Return the listing object from a property page.

    Tries the page model variable, then ``__NEXT_DATA__``, then any embedded
    JSON object that looks like a listing.  Raises :class:`ParseError` when the
    page is a block/404 page rather than a listing.
    """
    model = unwrap_encoded(extract_assigned_json(html, PROPERTY_MODEL_VARS))
    if model:
        found = _find_property_data(model)
        if found:
            return found

    next_data = unwrap_encoded(extract_next_data(html))
    if next_data:
        found = _find_property_data(next_data)
        if found:
            return found

    # Last resort: scan every JSON object in the page for a listing shape.
    for blob in iter_json_objects(html):
        found = _find_property_data(blob)
        if found:
            return found

    snippet = re.sub(r"\s+", " ", html[:300]).strip()
    raise ParseError(
        "no property data found in the page "
        f"(starts with: {snippet!r}). The listing may have been removed, "
        "or Rightmove served a block page."
    )


def extract_search_results(html: str) -> dict:
    """Return the search-results object from a ``find.html`` page.

    The object holds ``resultCount`` and ``properties``; the exact nesting has
    moved between builds, so the graph is searched rather than hard-coded.
    """
    next_data = unwrap_encoded(extract_next_data(html))
    root: Any = next_data

    if root is None:
        root = unwrap_encoded(
            extract_assigned_json(html, ("__PAGE_MODEL", "jsonModel", "window.jsonModel"))
        )

    if isinstance(root, dict):
        candidate = _find_search_results(root)
        if candidate is not None:
            return candidate

    # Fallback: whatever JSON we can find that carries a properties array.
    for blob in iter_json_objects(html):
        candidate = _find_search_results(blob)
        if candidate is not None:
            return candidate

    snippet = re.sub(r"\s+", " ", html[:300]).strip()
    raise ParseError(
        f"no search results found in the page (starts with: {snippet!r}). "
        "Rightmove may have changed their search markup or blocked the request."
    )


def _find_search_results(node: Any, depth: int = 0) -> dict | None:
    if depth > 10:
        return None
    if isinstance(node, dict):
        if "properties" in node and isinstance(node.get("properties"), list):
            if "resultCount" in node or "searchParameters" in node:
                return node
        for key in ("searchResults", "results", "pageProps", "props", "data"):
            if key in node:
                found = _find_search_results(node[key], depth + 1)
                if found is not None:
                    return found
        for value in node.values():
            if isinstance(value, (dict, list)):
                found = _find_search_results(value, depth + 1)
                if found is not None:
                    return found
    elif isinstance(node, list):
        for item in node[:40]:
            found = _find_search_results(item, depth + 1)
            if found is not None:
                return found
    return None
