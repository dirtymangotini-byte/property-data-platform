"""Load saved hunt reports into the platform database.

A hunt writes its run report to ``reports/`` (``latest.json`` plus a timestamped
``hunt-*.json`` copy).  This module turns those reports into the searchable
SQLite dataset: one row per listing, plus a price-history row for its first
price and for every later price or status change.

The loader never scrapes and never changes how a hunt works.  Re-running it
over the same folder is safe: listings are upserted by Rightmove id and a
history row is only added when the price or status actually changes.

Typical use::

    python -m rightmove.dataload --from reports --db data/platform.sqlite3
    python -m rightmove.dataload --demo --db data/demo.sqlite3
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .demo import build_demo_database
from .normalize import parse_price, to_float, to_int
from .store import Store, utcnow

#: The report sections that carry a listing entry.
REPORT_SECTIONS = ("new", "price_changes", "status_changes")

_POSTCODE_RE = re.compile(r"^([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})$", re.I)


@dataclass
class LoadStats:
    """What one ingest did, for the console, JSON output and tests."""

    source: str = ""
    db: str = ""
    reports: int = 0
    listings_seen: int = 0
    new_listings: int = 0
    existing_listings: int = 0
    price_changes: int = 0
    status_changes: int = 0
    history_rows: int = 0
    skipped: int = 0
    warnings: list[str] = field(default_factory=list)
    _seen: set[str] = field(default_factory=set, repr=False)

    def note_listing(self, listing_id: str) -> None:
        """Count each listing once, however many reports mention it."""
        if listing_id not in self._seen:
            self._seen.add(listing_id)
            self.listings_seen += 1

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "db": self.db,
            "reports": self.reports,
            "listings_seen": self.listings_seen,
            "new_listings": self.new_listings,
            "existing_listings": self.existing_listings,
            "price_changes": self.price_changes,
            "status_changes": self.status_changes,
            "history_rows": self.history_rows,
            "skipped": self.skipped,
            "warnings": list(self.warnings),
        }


# ---------------------------------------------------------------------------
# report discovery
# ---------------------------------------------------------------------------
def _stamp(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _moment(value: Any) -> _dt.datetime | None:
    text = _stamp(value)
    if not text:
        return None
    try:
        stamp = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=_dt.timezone.utc)


def _is_older(candidate: Any, current: Any) -> bool:
    """True when ``candidate`` is earlier than ``current``.

    Both are ISO strings from a report.  If either cannot be parsed, fall back
    to a string comparison, which is still stable for ISO-8601 timestamps.
    """
    left, right = _moment(candidate), _moment(current)
    if left is not None and right is not None:
        return left < right
    return bool(candidate and current and str(candidate) < str(current))


def _looks_like_report(payload: Any) -> bool:
    if not isinstance(payload, dict):
        return False
    return any(key in payload for key in (*REPORT_SECTIONS, "generated_at", "totals"))


def _read_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} is not a hunt report (expected a JSON object)")
    if not _looks_like_report(payload):
        raise ValueError(f"{path} is not a hunt report (no new/price/status sections)")
    return payload


def load_reports(source: Path | str) -> list[tuple[Path, dict]]:
    """Read a report file or a hunt output folder, oldest first.

    A folder normally has both ``latest.json`` and timestamped ``hunt-*.json``
    copies.  The timestamped files are the history; ``latest.json`` is only
    used when there is no timestamped report, so a run is never loaded twice.
    """
    path = Path(source)
    if path.is_file():
        paths = [path]
    elif path.is_dir():
        paths = sorted(path.glob("hunt-*.json"))
        if not paths and (path / "latest.json").exists():
            paths = [path / "latest.json"]
        if not paths:
            candidates = sorted(path.glob("*.json"))
            paths = [
                candidate
                for candidate in candidates
                if _looks_like_report(json.loads(candidate.read_text(encoding="utf-8")))
            ]
    else:
        raise FileNotFoundError(f"run output folder not found: {path}")

    if not paths:
        raise ValueError(f"no hunt reports found in {path}")

    reports = [(report_path, _read_json(report_path)) for report_path in paths]
    reports.sort(
        key=lambda item: (
            _moment(item[1].get("generated_at"))
            or _dt.datetime.min.replace(tzinfo=_dt.timezone.utc),
            item[0].name,
        )
    )
    return reports


# ---------------------------------------------------------------------------
# mapping one report entry
# ---------------------------------------------------------------------------
def _first(entry: dict, *keys: str) -> Any:
    for key in keys:
        value = entry.get(key)
        if value not in (None, ""):
            return value
    return None


def _postcode_parts(postcode: str | None) -> tuple[str | None, str | None]:
    if not postcode:
        return None, None
    text = str(postcode).strip().upper()
    match = _POSTCODE_RE.match(text)
    if match:
        return match.group(1), match.group(2)
    return None, None


def _agent_fields(entry: dict) -> tuple[Any, Any, Any]:
    agent = entry.get("agent")
    name = _first(entry, "agent_name")
    company = _first(entry, "agent_company")
    phone = _first(entry, "agent_phone")
    if isinstance(agent, dict):
        name = name or agent.get("name") or agent.get("branchName")
        company = company or agent.get("company") or agent.get("companyName")
        phone = phone or agent.get("phone")
    elif isinstance(agent, str):
        name = name or agent
    return name, company, phone


def record_from_entry(entry: dict) -> dict:
    """Map one hunt report entry to the Store's listing fields."""
    listing_id = str(_first(entry, "listing_id", "id") or "").strip()
    price_text = _first(entry, "price", "display_price", "price_display")
    parsed = parse_price(price_text)
    amount = to_int(_first(entry, "price_amount", "price_value"))
    if amount is None:
        amount = parsed["amount"]
    price = price_text or parsed["display"]
    if price is None and amount is not None:
        price = f"£{amount:,}"

    postcode = _first(entry, "postcode")
    outcode, incode = _postcode_parts(postcode)
    agent_name, agent_company, agent_phone = _agent_fields(entry)

    rooms = _first(entry, "rooms", "floorplan_rooms")
    if not isinstance(rooms, list):
        rooms = None
    features = _first(entry, "key_features")
    if not isinstance(features, list):
        features = None

    return {
        "listing_id": listing_id,
        "url": _first(entry, "url"),
        "channel": _first(entry, "channel"),
        "status": _first(entry, "status"),
        "price": price,
        "price_amount": amount,
        "price_qualifier": _first(entry, "price_qualifier") or parsed["qualifier"],
        "price_period": _first(entry, "price_period") or parsed["period"],
        "display_address": _first(entry, "address", "display_address"),
        "postcode": postcode,
        "outcode": _first(entry, "outcode") or outcode,
        "incode": _first(entry, "incode") or incode,
        "latitude": to_float(_first(entry, "latitude")),
        "longitude": to_float(_first(entry, "longitude")),
        "property_type": _first(entry, "property_type"),
        "bedrooms": to_int(_first(entry, "bedrooms")),
        "bathrooms": to_int(_first(entry, "bathrooms")),
        "receptions": to_int(_first(entry, "receptions")),
        "title": _first(entry, "title"),
        "description": _first(entry, "description"),
        "key_features": features,
        "size_sqft": to_float(_first(entry, "size_sqft")),
        "size_sqm": to_float(_first(entry, "size_sqm")),
        "floorplan_rooms": rooms,
        "tenure": _first(entry, "tenure"),
        "lease_years_remaining": to_int(_first(entry, "lease_years_remaining")),
        "council_tax_band": _first(entry, "council_tax_band"),
        "epc_current": _first(entry, "epc_current"),
        "epc_potential": _first(entry, "epc_potential"),
        "agent_name": agent_name,
        "agent_company": agent_company,
        "agent_phone": agent_phone,
        "first_seen": _first(entry, "first_seen"),
        "last_seen": _first(entry, "last_seen"),
    }


def _entries(report: dict) -> dict[str, dict]:
    """Merge a report's sections into one entry per listing id.

    A listing can appear in both ``new`` and ``price_changes`` when it was
    first seen and changed in the same window.  The change entry wins, because
    it carries the event needed to rebuild the price history.
    """
    merged: dict[str, dict] = {}
    for section in REPORT_SECTIONS:
        for raw in report.get(section) or []:
            if not isinstance(raw, dict):
                continue
            listing_id = str(raw.get("listing_id") or "").strip()
            if not listing_id:
                continue
            entry = {key: value for key, value in raw.items() if value is not None}
            if listing_id in merged:
                merged[listing_id] = {**merged[listing_id], **entry}
            else:
                merged[listing_id] = entry
    return merged


# ---------------------------------------------------------------------------
# ingest
# ---------------------------------------------------------------------------
def _history_rows(change: dict) -> int:
    if change.get("is_new"):
        return 1
    if change.get("price_changed") or change.get("status_changed"):
        return 1
    return 0


def _has_previous_observation(change: dict, record: dict) -> bool:
    old_amount = to_int(change.get("old_amount"))
    if old_amount is None:
        old_amount = parse_price(change.get("old_price"))["amount"]
    old_status = _stamp(change.get("old_status"))
    current_amount = record.get("price_amount")
    current_status = record.get("status")
    price_differs = (
        old_amount is not None
        and current_amount is not None
        and int(old_amount) != int(current_amount)
    )
    status_differs = (
        old_status is not None
        and current_status is not None
        and old_status != current_status
    )
    return price_differs or status_differs


def _seed_previous_observation(
    store: Store,
    record: dict,
    change: dict,
    first_seen: str,
) -> int:
    """Write the 'before' row when a change report is loaded into an empty DB.

    This is what lets a folder containing only the latest report rebuild the
    full price history: the old price and status come from the report's own
    ``change`` block.  It does nothing when the listing already exists.
    """
    if not _has_previous_observation(change, record):
        return 0

    seed = dict(record)
    seed["first_seen"] = first_seen
    old_amount = to_int(change.get("old_amount"))
    old_price = _stamp(change.get("old_price"))
    if old_amount is None:
        old_amount = parse_price(old_price)["amount"]
    if old_amount is not None:
        seed["price_amount"] = int(old_amount)
        seed["price"] = old_price or f"£{int(old_amount):,}"
    old_status = _stamp(change.get("old_status"))
    if old_status:
        seed["status"] = old_status

    result = store.upsert_listing(
        seed, observed_at=first_seen, last_seen=first_seen
    )
    return _history_rows(result)


def _history_has(
    store: Store,
    listing_id: str,
    observed_at: str,
    record: dict,
) -> bool:
    """True when this exact observation is already in the price history."""
    row = store.conn.execute(
        "SELECT 1 FROM price_history WHERE listing_id = ? AND observed_at = ?"
        " AND price_amount IS ? AND status IS ? LIMIT 1",
        (
            listing_id,
            observed_at,
            record.get("price_amount"),
            record.get("status"),
        ),
    ).fetchone()
    return row is not None


def _ingest_entry(
    store: Store,
    entry: dict,
    report_generated_at: str,
    stats: LoadStats,
) -> None:
    record = record_from_entry(entry)
    listing_id = record["listing_id"]
    if not listing_id:
        stats.skipped += 1
        stats.warnings.append("skipped an entry with no listing_id")
        return

    change = entry.get("change")
    if not isinstance(change, dict):
        change = {}

    first_seen = _stamp(record.get("first_seen")) or report_generated_at
    event_at = _stamp(change.get("at")) or first_seen
    if _is_older(event_at, first_seen):
        event_at = first_seen
    last_seen = _stamp(record.get("last_seen")) or report_generated_at or event_at

    existing = store.get_listing(listing_id)
    if existing and _is_older(last_seen, existing.get("last_seen")):
        # A re-run of a multi-report folder reaches the older reports again.
        # If their observation is already stored, this is not a loss: stay
        # silent so a normal re-run does not look like a problem.
        if _history_has(store, listing_id, event_at, record):
            return
        stats.skipped += 1
        stats.warnings.append(
            f"{listing_id}: older report ignored (stored last_seen is newer)"
        )
        return

    stats.note_listing(listing_id)
    was_new = existing is None
    if was_new:
        stats.history_rows += _seed_previous_observation(
            store, record, change, first_seen
        )

    result = store.upsert_listing(
        record, observed_at=event_at, last_seen=last_seen
    )
    stats.history_rows += _history_rows(result)
    if was_new:
        stats.new_listings += 1
    else:
        stats.existing_listings += 1
    if result.get("price_changed"):
        stats.price_changes += 1
    if result.get("status_changed"):
        stats.status_changes += 1


def ingest_run_folder(
    source: Path | str,
    db: Path | str,
) -> LoadStats:
    """Load every hunt report in ``source`` into the database at ``db``."""
    reports = load_reports(source)
    stats = LoadStats(source=str(source), db=str(db))
    stats.reports = len(reports)

    with Store(db) as store:
        run_id = store.start_run("dataload", str(source))
        for _path, report in reports:
            generated_at = _stamp(report.get("generated_at")) or utcnow()
            for entry in _entries(report).values():
                _ingest_entry(store, entry, generated_at, stats)

        store.finish_run(
            run_id,
            listings_seen=stats.listings_seen,
            listings_new=stats.new_listings,
            price_changes=stats.price_changes,
            notes=(
                f"reports={stats.reports}; history_rows={stats.history_rows};"
                f" skipped={stats.skipped}"
            ),
        )
    return stats


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m rightmove.dataload",
        description=(
            "Load saved Rightmove hunt reports into the platform database, "
            "or build a demo database from fictional listings."
        ),
    )
    parser.add_argument(
        "--from",
        dest="run_dir",
        metavar="DIR",
        help="a hunt output folder (or one report JSON file)",
    )
    parser.add_argument(
        "--db",
        required=True,
        metavar="PATH",
        help="SQLite database to create or update",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="build a database from the fictional sample listings",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace an existing demo database",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print a machine-readable summary",
    )
    return parser


def _print_ingest(stats: LoadStats) -> None:
    print(f"Loaded {stats.reports} report(s) into {stats.db}")
    print(f"  new listings       {stats.new_listings}")
    print(f"  existing listings  {stats.existing_listings}")
    print(f"  price changes      {stats.price_changes}")
    print(f"  status changes     {stats.status_changes}")
    print(f"  history rows       {stats.history_rows}")
    print(f"  skipped            {stats.skipped}")


def _print_demo(summary: dict) -> None:
    print(f"Demo database: {summary['db']}")
    print(f"  listings         {summary['listings']}")
    print(f"  history rows     {summary['history_rows']}")
    print(f"  price changes    {summary['price_changes']}")
    print(f"  status changes   {summary['status_changes']}")
    print("All sample listings, agents and prices are fictional.")
    print("No network was used.")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.demo and args.run_dir:
        parser.error("use either --demo or --from, not both")
    if not args.demo and not args.run_dir:
        parser.error("--from is required unless --demo is given")

    try:
        if args.demo:
            summary = build_demo_database(args.db, force=args.force)
            if args.json:
                print(json.dumps(summary, indent=2))
            else:
                _print_demo(summary)
            return 0

        stats = ingest_run_folder(args.run_dir, args.db)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(stats.as_dict(), indent=2))
    else:
        _print_ingest(stats)
    for warning in stats.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
