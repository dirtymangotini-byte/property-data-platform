"""The flat hunt: run saved searches, diff against history, write a report.

This is the scheduled side of the scraper.  Every run stores what it saw in the
same SQLite database as ``scrape``/``watch``, then reports only listings that
are new, have changed price, or have changed status since the previous hunt.
Nothing is deleted, and every price change keeps the old and new price with the
date it was observed.

Reports are written as Markdown (for reading and GitHub's run summary) and JSON
(for a notifier).  Neither is committed: ``reports/`` is gitignored, like
``data/``.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
from pathlib import Path
from typing import Any

from .criteria import Criterion
from .search import search as run_search
from .store import utcnow
from .urls import normalise_channel

log = logging.getLogger(__name__)

#: How many entries of a long section the Markdown report shows.
MARKDOWN_LIMIT = 50


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
def _money(amount: Any) -> str:
    if amount is None:
        return "price unknown"
    return f"£{int(amount):,}"


def _price(row: dict) -> str:
    display = row.get("price")
    if display:
        return str(display)
    return _money(row.get("price_amount"))


def _date(value: Any) -> str:
    text = str(value or "")
    return text[:10] if text else "unknown"


def _stamp(value: Any) -> str:
    text = str(value or "")
    return text[:19].replace("T", " ") + " UTC" if text else "unknown"


def _title_case(name: str) -> str:
    words = [word for word in str(name).replace("_", " ").split() if word]
    if not words:
        return "Room"
    return " ".join(word if word[:2].isdigit() else word.capitalize() for word in words)


def rooms_for(row: dict) -> list[dict]:
    """Room measurements stored on a listing (JSON text or a list)."""
    rooms = row.get("floorplan_rooms")
    if isinstance(rooms, str):
        try:
            rooms = json.loads(rooms)
        except ValueError:
            return []
    if not isinstance(rooms, list):
        return []
    return [room for room in rooms if isinstance(room, dict)]


def describe_rooms(rooms: list[dict]) -> str:
    """``Living room 18.4 m² · Kitchen 9.1 m²``."""
    labels = []
    for index, room in enumerate(rooms, start=1):
        area = room.get("area_sqm")
        if area is None:
            width, length = room.get("width_m"), room.get("length_m")
            if width is not None and length is not None:
                area = float(width) * float(length)
        if area is None:
            continue
        labels.append(f"{_title_case(room.get('name') or f'Room {index}')} {float(area):.1f} m²")
    return " · ".join(labels)


def _floorplan_note(row: dict) -> str | None:
    if rooms_for(row):
        return None
    if not row.get("has_floorplan"):
        return None
    if row.get("size_sqm"):
        return (
            "floor plan present, but no room dimensions could be read "
            "(floor area comes from the listing text, not the plan)"
        )
    return "floor plan present, but it could not be read for room dimensions"


# ---------------------------------------------------------------------------
# entries and report
# ---------------------------------------------------------------------------
def _entry(row: dict, *, change: dict | None = None, out_of_criteria: bool = False) -> dict:
    rooms = rooms_for(row)
    entry = {
        "listing_id": str(row.get("listing_id")),
        "url": row.get("url"),
        "address": row.get("display_address"),
        "postcode": row.get("postcode"),
        "channel": row.get("channel"),
        "status": row.get("status"),
        "price": row.get("price"),
        "price_amount": row.get("price_amount"),
        "bedrooms": row.get("bedrooms"),
        "bathrooms": row.get("bathrooms"),
        "property_type": row.get("property_type"),
        "first_seen": row.get("first_seen"),
        "last_seen": row.get("last_seen"),
        "size_sqm": row.get("size_sqm"),
        "size_sqft": row.get("size_sqft"),
        "rooms": rooms,
        "room_summary": describe_rooms(rooms),
        "floorplan_note": _floorplan_note(row),
        "change": change,
    }
    if out_of_criteria:
        entry["out_of_criteria"] = True
    return entry


def _price_change(row: dict) -> dict:
    return {
        "old_price": row.get("previous_price") or _money(row.get("previous_price_amount")),
        "new_price": row.get("price") or _money(row.get("price_amount")),
        "old_amount": row.get("previous_price_amount"),
        "new_amount": row.get("price_amount"),
        "amount": row.get("change_amount"),
        "percent": row.get("change_pct"),
        "at": row.get("observed_at"),
    }


def _status_change(row: dict) -> dict:
    return {
        "old_status": row.get("old_status") or "unknown",
        "new_status": row.get("status") or "unknown",
        "at": row.get("observed_at"),
    }


def _search_for(client, criterion: Criterion, max_pages: int | None) -> list[dict]:
    """Run one saved search; a URL criterion needs no location lookup."""
    pages = max_pages if max_pages is not None else criterion.max_pages
    if criterion.url:
        query = criterion.apply_to(criterion.query_from_url())
        return run_search(client.http, query, max_pages=pages)

    location = client.resolve_location(criterion.location)
    filters = {
        key: value for key, value in criterion.filters().items() if value is not None
    }
    return client.search_by_location(
        location,
        channel=normalise_channel(criterion.channel),
        max_pages=pages,
        **filters,
    )



def _needs_detail(stored: dict | None, card: dict) -> bool:
    if stored is None:
        return True
    if not stored.get("floorplan_checked_at"):
        # Stored from a search card only (or before floor plans were read).
        return True
    if card.get("price_amount") is not None and stored.get("price_amount") is not None:
        if int(card["price_amount"]) != int(stored["price_amount"]):
            return True
    if card.get("status") and stored.get("status") and card["status"] != stored["status"]:
        return True
    return False


def _refresh_listing(
    client,
    criterion: Criterion,
    card: dict,
    *,
    details: bool,
    download_media: bool | None,
    ocr: bool | None,
    errors: list[dict],
) -> dict:
    """Store what this run saw and return the record to match criteria against."""
    store = client.store
    listing_id = str(card["listing_id"])
    stored = store.get_listing(listing_id)
    fetch = details and criterion.details and _needs_detail(stored, card)

    if fetch:
        try:
            return client.listing(listing_id, download_media=download_media, ocr=ocr)
        except Exception as exc:  # one bad listing must not stop the hunt
            errors.append(
                {
                    "search": criterion.name,
                    "listing_id": listing_id,
                    "reason": str(exc),
                }
            )
            log.warning("listing %s failed during the hunt: %s", listing_id, exc)

    # No detail page needed (or it failed): refresh first/last seen and price
    # from the search card, without overwriting detail data with blanks.
    store.upsert_listing(card)
    return store.get_listing(listing_id) or {**card}


def run_hunt(
    client,
    criteria: list[Criterion],
    *,
    criteria_file: str | Path | None = None,
    since: str | None = None,
    max_pages: int | None = None,
    details: bool = True,
    download_media: bool | None = None,
    ocr: bool | None = None,
) -> dict:
    """Run every search, store the results and build a diff report.

    ``since`` defaults to the start of the previous hunt (read from the store),
    so a scheduled run reports only what changed since the last one.  Pass an
    ISO timestamp to look further back; the first ever run reports everything
    it finds as new.
    """
    store = client.store
    # The previous hunt's finish, not its start: listings it discovered itself
    # must not appear again as new in this report.
    baseline = since
    if baseline is None:
        baseline = store.last_run_finished("hunt") or store.last_run_started("hunt")
    run_id = store.start_run("hunt", str(criteria_file) if criteria_file else None)

    errors: list[dict] = []
    searches: list[dict] = []
    seen: set[str] = set()
    matched: set[str] = set()
    per_search: dict[str, set[str]] = {}

    for criterion in criteria:
        ids: set[str] = set()
        per_search[criterion.name] = ids
        entry = {
            "name": criterion.name,
            "search": criterion.label,
            "channel": criterion.channel,
            "criteria": criterion.describe,
            "seen": 0,
            "matched": 0,
            "new": 0,
            "price_changes": 0,
            "error": None,
        }
        try:
            cards = _search_for(client, criterion, max_pages)
        except Exception as exc:  # a blocked search must not hide the others
            entry["error"] = str(exc)
            errors.append({"search": criterion.name, "reason": str(exc)})
            searches.append(entry)
            log.warning("search %r failed: %s", criterion.name, exc)
            continue

        for card in cards:
            listing_id = card.get("listing_id")
            if not listing_id:
                continue
            listing_id = str(listing_id)
            ids.add(listing_id)
            seen.add(listing_id)
            record = _refresh_listing(
                client,
                criterion,
                card,
                details=details,
                download_media=download_media,
                ocr=ocr,
                errors=errors,
            )
            if criterion.matches(record):
                matched.add(listing_id)
                entry["matched"] += 1

        entry["seen"] = len(ids)
        searches.append(entry)

    changes = store.changes_since(baseline or "", listing_ids=seen)

    new_entries = [
        _entry(row)
        for row in changes["new"]
        if str(row.get("listing_id")) in matched
    ]

    price_entries: list[dict] = []
    for row in changes["price_changes"]:
        listing_id = str(row.get("listing_id"))
        if listing_id in matched:
            price_entries.append(_entry(row, change=_price_change(row)))
            continue
        # A cut can bring a listing into budget: keep that change even though
        # it does not match the criteria at today's price.
        old_price = row.get("previous_price_amount")
        old_record = {
            **row,
            "price": row.get("previous_price"),
            "price_amount": old_price,
        }
        if old_price is not None and any(
            criterion.matches(old_record) for criterion in criteria
        ):
            price_entries.append(
                _entry(row, change=_price_change(row), out_of_criteria=True)
            )

    status_entries = [
        _entry(row, change=_status_change(row))
        for row in changes["status_changes"]
        if str(row.get("listing_id")) in matched
    ]

    gaps = store.floorplan_gaps(matched)
    gap_entries = [
        {
            "listing_id": str(row.get("listing_id")),
            "url": row.get("url"),
            "address": row.get("display_address"),
            "price": _price(row),
            "note": _floorplan_note(row) or "floor plan present, but no room dimensions were stored",
        }
        for row in gaps
    ]

    for entry in searches:
        ids = per_search.get(entry["name"], set())
        entry["new"] = sum(1 for item in new_entries if str(item["listing_id"]) in ids)
        entry["price_changes"] = sum(
            1 for item in price_entries if str(item["listing_id"]) in ids
        )

    notes = [f"searches={len(criteria)}", f"seen={len(seen)}", f"matched={len(matched)}"]
    if errors:
        notes.append(f"errors={len(errors)}")
    store.finish_run(
        run_id,
        listings_seen=len(seen),
        listings_new=len(new_entries),
        price_changes=len(price_entries),
        notes="; ".join(notes),
    )

    return {
        "generated_at": utcnow(),
        "criteria_file": str(criteria_file) if criteria_file else None,
        "baseline": baseline,
        "first_run": baseline is None,
        "totals": {
            "searches": len(criteria),
            "searches_failed": sum(1 for entry in searches if entry["error"]),
            "seen": len(seen),
            "matched": len(matched),
            "new": len(new_entries),
            "price_changes": len(price_entries),
            "status_changes": len(status_entries),
            "unreadable_floorplans": len(gap_entries),
            "errors": len(errors),
        },
        "searches": searches,
        "new": new_entries,
        "price_changes": price_entries,
        "status_changes": status_entries,
        "floorplan_gaps": gap_entries,
        "errors": errors,
    }


# ---------------------------------------------------------------------------
# Markdown and console output
# ---------------------------------------------------------------------------
def _listing_line(entry: dict) -> str:
    bits = [
        _price(entry),
        f"{entry['bedrooms']} bed" if entry.get("bedrooms") else None,
        str(entry.get("property_type") or "").lower() or None,
        entry.get("address"),
    ]
    return " · ".join(str(bit) for bit in bits if bit)


def _change_line(change: dict) -> str:
    old = change.get("old_price") or _money(change.get("old_amount"))
    new = change.get("new_price") or _money(change.get("new_amount"))
    amount = change.get("amount")
    percent = change.get("percent")
    if amount is None:
        return f"{old} → {new}"
    sign = "-" if amount < 0 else "+"
    suffix = f", {sign}{abs(percent):.1f}%" if percent is not None else ""
    return f"{old} → {new} ({sign}£{abs(int(amount)):,}{suffix})"


def _floorplan_lines(entry: dict) -> list[str]:
    lines = []
    if entry.get("room_summary"):
        lines.append(f"Rooms: {entry['room_summary']}")
    if entry.get("size_sqm"):
        size = f"Floor area: {float(entry['size_sqm']):.1f} m²"
        if entry.get("size_sqft"):
            size += f" ({float(entry['size_sqft']):,.0f} sq ft)"
        lines.append(size)
    if entry.get("floorplan_note"):
        lines.append(f"Floor plan: {entry['floorplan_note']}")
    return lines


def render_markdown(report: dict) -> str:
    """Render the report as the Markdown that is written and shown in Actions."""
    totals = report["totals"]
    lines = [
        f"# Flat hunt — {_stamp(report.get('generated_at'))}",
        "",
    ]
    if report.get("first_run"):
        lines.append("First hunt: every listing found is reported as new.")
    else:
        lines.append(
            f"Changes since the previous hunt ({_stamp(report.get('baseline'))})."
        )
    lines.append("")

    summary = (
        f"**{totals['new']} new** · **{totals['price_changes']} price "
        f"change{'s' if totals['price_changes'] != 1 else ''}** · "
        f"**{totals['status_changes']} status change"
        f"{'s' if totals['status_changes'] != 1 else ''}** · "
        f"{totals['seen']} seen in {totals['searches']} "
        f"search{'es' if totals['searches'] != 1 else ''} "
        f"({totals['matched']} matched)"
    )
    if totals["unreadable_floorplans"]:
        summary += f" · {totals['unreadable_floorplans']} floor plan(s) unreadable"
    if totals["errors"]:
        summary += f" · {totals['errors']} error(s)"
    lines.append(summary)
    lines.append("")

    lines.append(f"## New listings ({len(report['new'])})")
    lines.append("")
    if not report["new"]:
        lines.append("Nothing new that matches the criteria.")
        lines.append("")
    for entry in report["new"][:MARKDOWN_LIMIT]:
        heading = _listing_line(entry)
        lines.append(f"### {heading}")
        if entry.get("url"):
            lines.append(f"[View on Rightmove]({entry['url']})")
        lines.append("")
        facts = [f"First seen {_date(entry.get('first_seen'))}"]
        if entry.get("bathrooms"):
            facts.append(f"{entry['bathrooms']} bath")
        if entry.get("status") and entry["status"] != "available":
            facts.append(str(entry["status"]).replace("_", " "))
        lines.append(" · ".join(facts))
        lines.extend(_floorplan_lines(entry))
        lines.append("")
    if len(report["new"]) > MARKDOWN_LIMIT:
        lines.append(f"… and {len(report['new']) - MARKDOWN_LIMIT} more (see the JSON).")
        lines.append("")

    lines.append(f"## Price changes ({len(report['price_changes'])})")
    lines.append("")
    if not report["price_changes"]:
        lines.append("No price changes.")
    for entry in report["price_changes"][:MARKDOWN_LIMIT]:
        change = entry.get("change") or {}
        where = entry.get("address") or entry.get("listing_id")
        lines.append(f"- **{_change_line(change)}** — {where}")
        meta = [
            f"changed {_date(change.get('at'))}",
            f"first seen {_date(entry.get('first_seen'))}",
        ]
        if entry.get("out_of_criteria"):
            meta.append("now outside your criteria")
        if entry.get("room_summary"):
            meta.append(entry["room_summary"])
        if entry.get("url"):
            meta.append(f"[listing]({entry['url']})")
        lines.append("  " + " · ".join(meta))
    if len(report["price_changes"]) > MARKDOWN_LIMIT:
        lines.append(f"… and {len(report['price_changes']) - MARKDOWN_LIMIT} more.")
    lines.append("")

    if report["status_changes"]:
        lines.append(f"## Status changes ({len(report['status_changes'])})")
        lines.append("")
        for entry in report["status_changes"][:MARKDOWN_LIMIT]:
            change = entry.get("change") or {}
            lines.append(
                f"- **{change.get('old_status')} → {change.get('new_status')}** — "
                f"{entry.get('address')} (changed {_date(change.get('at'))})"
            )
        lines.append("")

    lines.append(f"## Floor plans that could not be read ({len(report['floorplan_gaps'])})")
    lines.append("")
    if not report["floorplan_gaps"]:
        lines.append("All matched listings with a floor plan had readable room sizes.")
    for gap in report["floorplan_gaps"][:MARKDOWN_LIMIT]:
        lines.append(
            f"- {gap.get('address') or gap.get('listing_id')} ({gap.get('price')}): "
            f"{gap.get('note')}"
        )
    lines.append("")

    lines.append("## Searches")
    lines.append("")
    lines.append("| search | criteria | seen | matched | new | price changes |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: |")
    for entry in report["searches"]:
        name = entry["name"] + (" (failed)" if entry["error"] else "")
        lines.append(
            f"| {name} | {entry['criteria']} | {entry['seen']} | "
            f"{entry['matched']} | {entry['new']} | {entry['price_changes']} |"
        )
    lines.append("")

    if report["errors"]:
        lines.append(f"## Errors ({len(report['errors'])})")
        lines.append("")
        for error in report["errors"][:10]:
            where = error.get("listing_id") or error.get("search") or "run"
            lines.append(f"- {where}: {error['reason']}")
        if len(report["errors"]) > 10:
            lines.append(f"- … and {len(report['errors']) - 10} more (see the JSON).")
        lines.append("")

    lines.append("---")
    lines.append(
        "Generated locally by `rightmove hunt`. Listing data is stored under "
        "`data/` and reports under `reports/`; neither is committed."
    )
    lines.append("")
    return "\n".join(lines)


def console_summary(report: dict) -> str:
    """A short terminal digest: counts, then one line per new or changed listing."""
    totals = report["totals"]
    lines = [
        f"Flat hunt: {totals['searches']} search"
        f"{'es' if totals['searches'] != 1 else ''}, {totals['seen']} seen, "
        f"{totals['matched']} matched, {totals['new']} new, "
        f"{totals['price_changes']} price change"
        f"{'s' if totals['price_changes'] != 1 else ''}, "
        f"{totals['status_changes']} status change"
        f"{'s' if totals['status_changes'] != 1 else ''}."
    ]
    if report.get("first_run"):
        lines.append("Baseline: first hunt (everything found is new).")
    else:
        lines.append(f"Since:    {report.get('baseline')}")

    if report["new"]:
        lines.append("")
        lines.append("New:")
        for entry in report["new"]:
            lines.append(f"  {_listing_line(entry)}")
            if entry.get("room_summary"):
                lines.append(f"    {entry['room_summary']}")
            if entry.get("floorplan_note"):
                lines.append(f"    Floor plan: {entry['floorplan_note']}")

    if report["price_changes"]:
        lines.append("")
        lines.append("Price changes:")
        for entry in report["price_changes"]:
            note = " (now outside your criteria)" if entry.get("out_of_criteria") else ""
            lines.append(
                f"  {_change_line(entry['change'])} — "
                f"{entry.get('address') or entry.get('listing_id')}"
                f", changed {_date(entry['change'].get('at'))}{note}"
            )

    if report["status_changes"]:
        lines.append("")
        lines.append("Status changes:")
        for entry in report["status_changes"]:
            lines.append(
                f"  {entry['change'].get('old_status')} -> "
                f"{entry['change'].get('new_status')} — {entry.get('address')}"
            )

    if report["floorplan_gaps"]:
        lines.append("")
        lines.append("Floor plans not readable:")
        for gap in report["floorplan_gaps"][:10]:
            lines.append(f"  {gap.get('address') or gap['listing_id']}: {gap['note']}")
        if len(report["floorplan_gaps"]) > 10:
            lines.append(f"  … and {len(report['floorplan_gaps']) - 10} more")

    failed = [entry for entry in report["searches"] if entry["error"]]
    if failed:
        lines.append("")
        lines.append("Searches that failed:")
        for entry in failed:
            lines.append(f"  {entry['name']}: {entry['error']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------
def write_report(report: dict, out_dir: str | Path = "reports") -> dict:
    """Write timestamped and ``latest`` Markdown/JSON reports; return the paths."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        stamp = _dt.datetime.fromisoformat(report["generated_at"]).strftime("%Y%m%dT%H%M%SZ")
    except (KeyError, TypeError, ValueError):  # pragma: no cover - defensive
        stamp = "unknown"

    markdown = render_markdown(report)
    payload = json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n"
    paths = {
        "markdown": out / f"hunt-{stamp}.md",
        "json": out / f"hunt-{stamp}.json",
        "latest_markdown": out / "latest.md",
        "latest_json": out / "latest.json",
    }
    paths["markdown"].write_text(markdown, encoding="utf-8")
    paths["json"].write_text(payload, encoding="utf-8")
    paths["latest_markdown"].write_text(markdown, encoding="utf-8")
    paths["latest_json"].write_text(payload, encoding="utf-8")
    return {name: str(path) for name, path in paths.items()}


def baseline_hint(criteria_file: str | Path | None) -> str:
    """One-line reminder for the end of a run."""
    name = Path(criteria_file).name if criteria_file else "search_criteria.yaml"
    return f"Edit {name} to change the searches; nothing in data/ or reports/ belongs in git."
