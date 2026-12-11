"""Command line interface.

    rightmove locations "Bristol"
    rightmove search "Bristol" --pages 2 --details
    rightmove property 12345678 --json
    rightmove scrape "BS1" --pages 3 --sold --capture corpus/
    rightmove property 12345678 --replay corpus/
    rightmove sold "BS1 4AA" --pages 2
    rightmove watch "Bristol" --channel rent
    rightmove hunt --criteria search_criteria.yaml --out reports
    rightmove history 12345678
    rightmove bbox --north 51.49 --south 51.42 --east -2.50 --west -2.65
    rightmove export --out listings.csv
    rightmove stats
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .client import RightmoveClient
from .config import Settings
from .errors import RightmoveError

#: Exit status when a replay run could not serve every page it asked for.
REPLAY_INCOMPLETE = 3
#: Exit status when a crawl stopped early; re-running it resumes.
CRAWL_INCOMPLETE = 4


# ---------------------------------------------------------------------------
# formatting helpers
# ---------------------------------------------------------------------------
def _price(display, amount) -> str:
    if amount is not None:
        return f"£{int(amount):,}"
    return display or "-"


def _table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return ""
    columns = len(headers)
    widths = [len(str(header)) for header in headers]
    for row in rows:
        for index in range(columns):
            cell = row[index] if index < len(row) else ""
            widths[index] = min(60, max(widths[index], len(str(cell))))
    lines = [
        "  ".join(str(headers[i]).ljust(widths[i]) for i in range(columns)),
        "  ".join("-" * widths[i] for i in range(columns)),
    ]
    for row in rows:
        cells = []
        for index in range(columns):
            cell = str(row[index] if index < len(row) else "")
            if len(cell) > widths[index]:
                cell = cell[: widths[index] - 1] + "…"
            cells.append(cell.ljust(widths[index]))
        lines.append("  ".join(cells))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# argument parsing
# ---------------------------------------------------------------------------
def _common_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)

    net = common.add_argument_group("connection")
    net.add_argument("--data-dir", help="where SQLite, media and cache live (default: data)")
    net.add_argument("--db", help="SQLite file path (default: <data-dir>/rightmove.sqlite3)")
    net.add_argument("--proxy", help="http(s) proxy, e.g. http://host:8080")
    net.add_argument("--delay-min", type=float, help="minimum pause between requests, seconds")
    net.add_argument("--delay-max", type=float, help="maximum pause between requests, seconds")
    net.add_argument("--timeout", type=float, help="per-request timeout, seconds")
    net.add_argument("--retries", type=int, help="attempts per URL before giving up")
    net.add_argument(
        "--fetch-mode",
        choices=["auto", "direct", "reader"],
        help="direct first then a reader (auto), direct only, or reader only",
    )
    net.add_argument(
        "--reader-url",
        help="reader base URL for the fallback (default: https://r.jina.ai)",
    )
    net.add_argument(
        "--engine", choices=["auto", "curl_cffi", "httpx"], help="HTTP backend"
    )
    net.add_argument("--impersonate", help="curl_cffi TLS profile, e.g. chrome131")
    net.add_argument("--no-cache", action="store_true", help="bypass the on-disk HTTP cache")
    net.add_argument("--cache-ttl", type=int, help="HTTP cache lifetime in seconds")
    net.add_argument(
        "--concurrency", type=int, help="parallel detail requests (keep at 1 to stay polite)"
    )
    net.add_argument("--keep-raw", action="store_true", help="store the full page payload JSON")

    io = common.add_argument_group("capture and replay")
    io.add_argument(
        "--capture",
        metavar="DIR",
        help="save the raw body of every page fetched into DIR (for offline replay)",
    )
    io.add_argument(
        "--replay",
        metavar="DIR",
        help="serve pages from a capture in DIR instead of the network (no requests are sent)",
    )

    out = common.add_argument_group("output")
    out.add_argument("--json", action="store_true", help="machine-readable JSON output")
    out.add_argument("-v", "--verbose", action="count", default=0)
    return common


def _filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--radius", type=float, help="search radius in miles")
    parser.add_argument("--min-price", type=int)
    parser.add_argument("--max-price", type=int)
    parser.add_argument("--min-beds", type=int)
    parser.add_argument("--max-beds", type=int)
    parser.add_argument("--property-types", help="Rightmove propertyTypes filter")
    parser.add_argument("--keywords", help="free-text keywords filter")
    parser.add_argument("--max-days", type=int, dest="max_days_since_added")


def build_parser() -> argparse.ArgumentParser:
    common = _common_parser()
    parser = argparse.ArgumentParser(
        prog="rightmove",
        description="Scrape Rightmove listings, floor plans, price history and sold prices.",
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    locations = subparsers.add_parser(
        "locations", parents=[common], help="resolve place names to Rightmove identifiers"
    )
    locations.add_argument("query", nargs="+")
    locations.add_argument("--limit", type=int, default=10)

    search = subparsers.add_parser(
        "search", parents=[common], help="list search results for an area"
    )
    search.add_argument("location")
    search.add_argument("--channel", default="buy", choices=["buy", "rent"])
    search.add_argument("--pages", type=int, help="how many result pages to fetch")
    search.add_argument("--details", action="store_true", help="fetch every listing in full")
    search.add_argument("--no-media", action="store_true")
    search.add_argument("--no-ocr", action="store_true")
    _filter_args(search)

    prop = subparsers.add_parser(
        "property", parents=[common], help="scrape one or more listings in full"
    )
    prop.add_argument("targets", nargs="+", help="listing ids or URLs")
    prop.add_argument("--no-media", action="store_true", help="skip image/floor-plan downloads")
    prop.add_argument("--no-ocr", action="store_true", help="skip floor-plan OCR")

    scrape = subparsers.add_parser(
        "scrape", parents=[common], help="full pipeline: search, details, media, OCR, storage"
    )
    scrape.add_argument("location")
    scrape.add_argument("--channel", default="buy", choices=["buy", "rent"])
    scrape.add_argument("--pages", type=int)
    scrape.add_argument("--no-details", action="store_true", help="store search cards only")
    scrape.add_argument("--no-media", action="store_true")
    scrape.add_argument("--no-ocr", action="store_true")
    scrape.add_argument("--sold", action="store_true", help="also collect sold prices for the area")
    scrape.add_argument("--sold-area", help="override the sold-prices area (postcode or outcode)")
    scrape.add_argument("--sold-pages", type=int)
    scrape.add_argument(
        "--mark-delisted",
        action="store_true",
        help="flag stored listings in this channel that were not seen (full crawls only)",
    )
    scrape.add_argument(
        "--split-prices",
        action="store_true",
        help="split a search over Rightmove's result ceiling into price bands",
    )
    _filter_args(scrape)

    watch = subparsers.add_parser(
        "watch", parents=[common], help="crawl and print only new listings and price changes"
    )
    watch.add_argument("location")
    watch.add_argument("--channel", default="buy", choices=["buy", "rent"])
    watch.add_argument("--pages", type=int)
    watch.add_argument("--no-media", action="store_true")
    watch.add_argument("--no-ocr", action="store_true")
    watch.add_argument("--sold", action="store_true")
    watch.add_argument("--sold-area")
    watch.add_argument("--sold-pages", type=int)
    watch.add_argument(
        "--split-prices",
        action="store_true",
        help="split a search over Rightmove's result ceiling into price bands",
    )
    _filter_args(watch)

    hunt = subparsers.add_parser(
        "hunt",
        parents=[common],
        help="run saved searches and report only new or changed listings",
    )
    hunt.add_argument(
        "--criteria",
        default="search_criteria.yaml",
        help="YAML file of saved searches (default: search_criteria.yaml)",
    )
    hunt.add_argument(
        "--out",
        default="reports",
        help="directory for the Markdown and JSON reports (default: reports)",
    )
    hunt.add_argument(
        "--baseline",
        help="ISO timestamp to diff from (default: the previous hunt run)",
    )
    hunt.add_argument(
        "--max-pages", type=int, help="cap each search's pagination for this run"
    )
    hunt.add_argument(
        "--no-details",
        action="store_true",
        help="use search cards only (no full listing data or floor plans)",
    )
    hunt.add_argument(
        "--no-media", action="store_true", help="do not download floor plans"
    )
    hunt.add_argument(
        "--images",
        action="store_true",
        help="also download listing photos (default: floor plans only)",
    )
    hunt.add_argument("--no-ocr", action="store_true", help="skip floor-plan OCR")

    sold = subparsers.add_parser(
        "sold", parents=[common], help="sold prices for an area, outcode or postcode"
    )
    sold.add_argument("areas", nargs="+", help="e.g. BS1 4AA, BS1 or bristol")
    sold.add_argument(
        "--pages",
        type=int,
        help="how many pages to walk (default: follow pagination, up to 10)",
    )

    history = subparsers.add_parser(
        "history", parents=[common], help="price and status timeline for a listing"
    )
    history.add_argument("listing_id")

    export = subparsers.add_parser("export", parents=[common], help="export stored data")
    export.add_argument("--out", required=True, help="destination file")
    export.add_argument("--what", default="listings", choices=["listings", "sold"])
    export.add_argument(
        "--format",
        default="csv",
        choices=["csv", "json", "geojson"],
        help="csv exports one table; json dumps everything; geojson writes a map layer",
    )

    bbox = subparsers.add_parser(
        "bbox", parents=[common], help="stored listings inside a lat/lon bounding box"
    )
    bbox.add_argument("--north", type=float, required=True, help="northern latitude bound")
    bbox.add_argument("--south", type=float, required=True, help="southern latitude bound")
    bbox.add_argument("--east", type=float, required=True, help="eastern longitude bound")
    bbox.add_argument("--west", type=float, required=True, help="western longitude bound")
    bbox.add_argument("--channel", choices=["buy", "rent"])
    bbox.add_argument("--active-only", action="store_true")
    bbox.add_argument("--limit", type=int, default=100)

    subparsers.add_parser("stats", parents=[common], help="summarise what is stored")
    return parser


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------
def _settings_from(args) -> Settings:
    settings = Settings.from_env(
        data_dir=Path(args.data_dir) if getattr(args, "data_dir", None) else None,
        db_path=Path(args.db) if getattr(args, "db", None) else None,
        proxy=getattr(args, "proxy", None),
        delay_min=getattr(args, "delay_min", None),
        delay_max=getattr(args, "delay_max", None),
        timeout=getattr(args, "timeout", None),
        retries=getattr(args, "retries", None),
        fetch_mode=getattr(args, "fetch_mode", None),
        reader_url=getattr(args, "reader_url", None),
        engine=getattr(args, "engine", None),
        impersonate=getattr(args, "impersonate", None),
        cache=False if getattr(args, "no_cache", False) else None,
        cache_ttl=getattr(args, "cache_ttl", None),
        capture_dir=Path(args.capture) if getattr(args, "capture", None) else None,
        replay_dir=Path(args.replay) if getattr(args, "replay", None) else None,
    )
    if getattr(args, "keep_raw", False):
        settings.keep_raw = True
    if getattr(args, "concurrency", None):
        settings.detail_workers = max(1, args.concurrency)
    return settings


def _search_filters(args) -> dict:
    return {
        "radius": getattr(args, "radius", None),
        "min_price": getattr(args, "min_price", None),
        "max_price": getattr(args, "max_price", None),
        "min_bedrooms": getattr(args, "min_beds", None),
        "max_bedrooms": getattr(args, "max_beds", None),
        "property_types": getattr(args, "property_types", None),
        "keywords": getattr(args, "keywords", None),
        "max_days_since_added": getattr(args, "max_days_since_added", None),
    }


def _report_replay(client: RightmoveClient, *, quiet: bool = False) -> int:
    """Say where a replay came from and how much of it was missing.

    A capture that lacks some of the requested pages still produces a
    full-looking report, so the misses are listed on stderr and the command
    exits with :data:`REPLAY_INCOMPLETE` instead of 0.  ``quiet`` silences the
    success lines, for commands whose stdout is JSON.
    """
    requested = client.replay_requests
    if not client.settings.replay_dir or not requested:
        return 0

    missed = client.replay_misses
    served = requested - len(missed)
    if not quiet:
        print(
            f"Source     replayed from {client.settings.replay_dir} "
            f"({served} of {requested} pages)"
        )
        if client.replay_asset_misses:
            print(f"Assets     {len(client.replay_asset_misses)} missing from the capture")

    if not missed:
        return 0

    print("", file=sys.stderr)
    print(
        f"replay incomplete: {len(missed)} of {requested} requested pages "
        "are not in the capture",
        file=sys.stderr,
    )
    for url in missed[:5]:
        print(f"  missing {url}", file=sys.stderr)
    if len(missed) > 5:
        print(f"  … and {len(missed) - 5} more", file=sys.stderr)
    return REPLAY_INCOMPLETE


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def _cmd_locations(client: RightmoveClient, args) -> int:
    payload = {}
    for query in args.query:
        matches = client.find_locations(query, limit=args.limit)
        payload[query] = [match.to_dict() for match in matches]
        if args.json:
            continue
        print(f"\n{query}")
        if not matches:
            print("  (no matches)")
            continue
        print(
            _table(
                ["identifier", "type", "name"],
                [[m.identifier, m.type, m.display_name or ""] for m in matches],
            )
        )
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def _cmd_search(client: RightmoveClient, args) -> int:
    filters = _search_filters(args)
    cards = client.search(
        args.location, channel=args.channel, max_pages=args.pages, **filters
    )
    if args.details:
        detailed = []
        for card in cards:
            try:
                detailed.append(
                    client.listing(
                        card["listing_id"],
                        download_media=not args.no_media,
                        ocr=not args.no_ocr,
                    )
                )
            except RightmoveError as exc:
                print(f"  ! {card['listing_id']}: {exc}", file=sys.stderr)
        cards = detailed

    if args.json:
        print(json.dumps(cards, indent=2, ensure_ascii=False, default=str))
        return 0

    print(
        _table(
            ["id", "price", "beds", "type", "address"],
            [
                [
                    card.get("listing_id") or "",
                    _price(card.get("price"), card.get("price_amount")),
                    card.get("bedrooms") or "",
                    card.get("property_type") or "",
                    card.get("display_address") or "",
                ]
                for card in cards
            ],
        )
    )
    print(f"\n{len(cards)} listings")
    return 0


def _describe(record: dict) -> str:
    lines = []
    header = _price(record.get("price"), record.get("price_amount"))
    if record.get("price_qualifier"):
        header += f" ({record['price_qualifier']})"
    lines.append(f"{record.get('listing_id')}  {header}  [{record.get('status')}]")

    facts = []
    if record.get("bedrooms"):
        facts.append(f"{record['bedrooms']} bed")
    if record.get("bathrooms"):
        facts.append(f"{record['bathrooms']} bath")
    if record.get("receptions"):
        facts.append(f"{record['receptions']} recep")
    if record.get("property_type"):
        facts.append(str(record["property_type"]))
    if record.get("tenure"):
        facts.append(str(record["tenure"]))
    if facts:
        lines.append(" · ".join(facts))

    place = record.get("display_address") or ""
    if record.get("postcode"):
        place = f"{place}, {record['postcode']}" if place else record["postcode"]
    if place:
        lines.append(place)
    if record.get("latitude") is not None:
        lines.append(f"{record['latitude']}, {record['longitude']}")

    size = []
    if record.get("size_sqft"):
        size.append(f"{record['size_sqft']:,.0f} sq ft")
    if record.get("size_sqm"):
        size.append(f"{record['size_sqm']:,.1f} sq m")
    if size:
        source = record.get("size_source") or "unknown"
        confidence = record.get("size_confidence")
        suffix = f" ({source}" + (f", confidence {confidence:.2f})" if confidence else ")")
        lines.append(" / ".join(size) + suffix)

    if record.get("agent_company") or record.get("agent_name"):
        phone = f" — {record['agent_phone']}" if record.get("agent_phone") else ""
        lines.append(f"Agent: {record.get('agent_company') or record.get('agent_name')}{phone}")

    if record.get("image_count"):
        lines.append(f"Photos: {record['image_count']} → {record.get('media_dir', '-')}")
    if record.get("floorplans"):
        lines.append(f"Floor plans: {len(record['floorplans'])}")
    if record.get("epc_current"):
        lines.append(f"EPC: {record['epc_current']} (potential {record.get('epc_potential')})")
    if record.get("council_tax_band"):
        lines.append(f"Council tax band: {record['council_tax_band']}")
    if record.get("key_features"):
        lines.append("Features: " + "; ".join(record["key_features"][:6]))
    if record.get("description"):
        text = record["description"].replace("\n", " ")
        lines.append("Description: " + (text[:280] + "…" if len(text) > 280 else text))

    history = record.get("history") or []
    if history:
        lines.append("Recorded history:")
        for entry in history:
            lines.append(
                f"  {entry.get('date') or 'unknown':<12} "
                f"{_price(entry.get('price'), entry.get('price_amount')):<12} {entry.get('event') or ''}"
            )

    measurements = record.get("floorplan_measurements") or []
    if measurements:
        lines.append("Floor-plan measurements:")
        for item in measurements:
            if item.get("sqft"):
                lines.append(
                    f"  {item['sqft']:,.0f} sq ft / {item.get('sqm') or 0:,.1f} sq m"
                    f"  [{item.get('method')}, {item.get('confidence')}]"
                )

    for warning in record.get("warnings") or []:
        lines.append(f"! {warning}")
    return "\n".join(lines)


def _cmd_property(client: RightmoveClient, args) -> int:
    records = []
    status = 0
    for target in args.targets:
        try:
            record = client.listing(
                target, download_media=not args.no_media, ocr=not args.no_ocr
            )
        except RightmoveError as exc:
            print(f"{target}: {exc}", file=sys.stderr)
            status = 1
            continue
        records.append(record)
        if not args.json:
            print(_describe(record))
            print()
    if args.json:
        for record in records:
            record.pop("raw_html", None)
        output = records[0] if len(records) == 1 else records
        print(json.dumps(output, indent=2, ensure_ascii=False, default=str))
    return status


def _run_scrape(client: RightmoveClient, args, *, changes_only: bool) -> int:
    result = client.scrape(
        args.location,
        channel=args.channel,
        max_pages=args.pages,
        details=not getattr(args, "no_details", False),
        download_media=not getattr(args, "no_media", False),
        ocr=not getattr(args, "no_ocr", False),
        sold=getattr(args, "sold", False),
        sold_area=getattr(args, "sold_area", None),
        sold_pages=getattr(args, "sold_pages", None),
        mark_delisted=getattr(args, "mark_delisted", False),
        split_prices=getattr(args, "split_prices", False),
        **_search_filters(args),
    )

    if args.json:
        payload = dict(result)
        payload.pop("listings", None)
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
        return 0 if result.get("complete", True) else CRAWL_INCOMPLETE

    location = result["location"]
    print(f"Location   {location.get('display_name') or args.location} ({location['location_identifier']})")
    print(f"Channel    {result['channel']}")
    print(f"Seen       {result['seen']}")
    print(f"Detailed   {result['detailed']}")
    print(f"New        {result['new']}")
    print(f"Price cut  {result['price_changes']}")
    print(f"Status     {result['status_changes']} changed")
    if result.get("start_page", 1) > 1:
        print(f"Resumed    page {result['start_page']}")
    if result.get("retried"):
        print(f"Retried    {result['retried']} failed listings")
    if result.get("bands", 1) > 1:
        print(f"Bands      {result['bands']} price bands")
    if not result.get("complete", True):
        print(f"Incomplete before page {result.get('next_page')} — re-run to resume")
    if result["sold"]:
        print(f"Sold       {len(result['sold'])} records")
    if result["failures"]:
        print(f"Failures   {len(result['failures'])}")
    if client.settings.capture_dir:
        print(f"Captured   {client.settings.capture_dir}")
    print(f"Stored in  {client.settings.db}")
    for warning in result.get("warnings") or []:
        print(f"Warning    {warning}")

    if result["changes"]:
        print()
        print(
            _table(
                ["kind", "id", "price", "address"],
                [
                    [
                        change["kind"],
                        change.get("listing_id") or "",
                        change.get("new_price") or "",
                        change.get("address") or "",
                    ]
                    for change in result["changes"]
                ],
            )
        )
    elif changes_only:
        print("\nno changes")
    return 0 if result.get("complete", True) else CRAWL_INCOMPLETE


def _annotation(text: str) -> str:
    """Escape a message for a GitHub Actions annotation."""
    return (
        str(text)
        .replace("%", "%25")
        .replace("\r", "")
        .replace("\n", "%0A")
    )


def _annotate_hunt(report: dict) -> None:
    """Surface a failed or partial hunt on the Actions run itself."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    totals = report["totals"]
    summary = _annotation(
        f"{totals['seen']} seen, {totals['matched']} matched, "
        f"{totals['new']} new, {totals['price_changes']} price changes, "
        f"{totals['searches_failed']} of {totals['searches']} searches failed"
    )
    all_failed = bool(totals["searches"]) and totals["searches_failed"] == totals["searches"]
    level = "error" if all_failed else "notice"
    print(f"::{level} title=Flat hunt::{summary}")
    for error in report.get("errors", [])[:10]:
        where = error.get("listing_id") or error.get("search") or "run"
        print(
            f"::error title=Flat hunt: {_annotation(where)} failed::"
            f"{_annotation(error.get('reason', ''))}"
        )


def _cmd_hunt(client: RightmoveClient, args) -> int:
    from .criteria import CriteriaError, load_criteria
    from .hunt import console_summary, run_hunt, write_report

    try:
        criteria = load_criteria(args.criteria)
    except CriteriaError as exc:
        print(f"{args.criteria}: {exc}", file=sys.stderr)
        return 2

    # A hunt needs floor plans (for room sizes), not the photo gallery, so
    # photos are opt-in to keep a scheduled run small.
    client.settings.download_images = bool(args.images)
    report = run_hunt(
        client,
        criteria,
        criteria_file=args.criteria,
        since=args.baseline,
        max_pages=args.max_pages,
        details=not args.no_details,
        download_media=False if args.no_media else None,
        ocr=False if args.no_ocr else None,
    )
    paths = write_report(report, args.out)
    _annotate_hunt(report)

    if args.json:
        print(
            json.dumps(
                {**report, "report_files": paths},
                indent=2,
                ensure_ascii=False,
                default=str,
            )
        )
    else:
        print(console_summary(report))
        print()
        print(f"Markdown  {paths['latest_markdown']}")
        print(f"JSON      {paths['latest_json']}")
        print(f"History   {client.settings.db}")

    totals = report["totals"]
    if totals["searches"] and totals["searches_failed"] == totals["searches"]:
        return 1
    return 0


def _cmd_sold(client: RightmoveClient, args) -> int:
    collected = []
    for area in args.areas:
        collected.extend(client.sold_prices(area, pages=args.pages))

    if args.json:
        print(json.dumps(collected, indent=2, ensure_ascii=False, default=str))
        return 0

    print(
        _table(
            ["sold", "price", "type", "beds", "tenure", "address"],
            [
                [
                    record.get("date_sold") or "",
                    _price(record.get("price"), record.get("price_amount")),
                    record.get("property_type") or "",
                    record.get("bedrooms") or "",
                    record.get("tenure") or "",
                    record.get("address") or "",
                ]
                for record in collected
            ],
        )
    )
    print(f"\n{len(collected)} sold records")
    return 0


def _cmd_history(client: RightmoveClient, args) -> int:
    data = client.history(args.listing_id)
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return 0
    listing = data.get("listing")
    if not listing:
        print(f"listing {args.listing_id} is not stored yet", file=sys.stderr)
        return 1
    print(f"{listing['listing_id']}  {listing.get('display_address') or ''}")
    print(
        _table(
            ["observed (UTC)", "price", "status", "event"],
            [
                [
                    entry.get("observed_at") or "",
                    _price(entry.get("price"), entry.get("price_amount")),
                    entry.get("status") or "",
                    entry.get("event") or "",
                ]
                for entry in data["observed"]
            ],
        )
    )
    if data["advertised"]:
        print("\nAdvertised history from Rightmove:")
        print(
            _table(
                ["date", "price", "event"],
                [
                    [
                        entry.get("date") or "",
                        _price(entry.get("price"), entry.get("price_amount")),
                        entry.get("event") or "",
                    ]
                    for entry in data["advertised"]
                ],
            )
        )
    if data["sold"]:
        print("\nRecorded sales at this address:")
        print(
            _table(
                ["sold", "price", "type", "tenure"],
                [
                    [
                        record.get("date_sold") or "",
                        _price(record.get("price"), record.get("price_amount")),
                        record.get("property_type") or "",
                        record.get("tenure") or "",
                    ]
                    for record in data["sold"]
                ],
            )
        )
    if data["siblings"]:
        print("\nOther listings at this property:")
        print(
            _table(
                ["id", "price", "status", "last seen"],
                [
                    [
                        record.get("listing_id") or "",
                        _price(record.get("price"), record.get("price_amount")),
                        record.get("status") or "",
                        record.get("last_seen") or "",
                    ]
                    for record in data["siblings"]
                ],
            )
        )
    return 0


def _cmd_stats(client: RightmoveClient, args) -> int:
    stats = client.stats()
    if args.json:
        print(json.dumps(stats, indent=2, ensure_ascii=False, default=str))
        return 0
    for key, value in stats.items():
        print(f"{key:20} {value}")
    if client.replay_misses:
        print(f"{'replay_misses':20} {len(client.replay_misses)}")
    return 0


def _cmd_export(client: RightmoveClient, args) -> int:
    path = client.export(args.out, what=args.what, fmt=args.format)
    print(f"wrote {path}")
    return 0


def _cmd_bbox(client: RightmoveClient, args) -> int:
    try:
        rows = client.listings_in_bbox(
            north=args.north,
            south=args.south,
            east=args.east,
            west=args.west,
            channel=args.channel,
            active_only=args.active_only,
            limit=args.limit,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False, default=str))
        return 0
    print(
        _table(
            ["lat", "lon", "price", "beds", "channel", "address"],
            [
                [
                    f"{row['latitude']:.5f}",
                    f"{row['longitude']:.5f}",
                    _price(row.get("price"), row.get("price_amount")),
                    str(row.get("bedrooms") or ""),
                    row.get("channel") or "",
                    row.get("display_address") or "",
                ]
                for row in rows
            ],
        )
    )
    print(f"\n{len(rows)} listings")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    level = logging.WARNING
    if args.verbose == 1:
        level = logging.INFO
    elif args.verbose >= 2:
        level = logging.DEBUG
    logging.basicConfig(
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    settings = _settings_from(args)
    client = None
    handlers = {
        "locations": _cmd_locations,
        "search": _cmd_search,
        "property": _cmd_property,
        "scrape": lambda c, a: _run_scrape(c, a, changes_only=False),
        "watch": lambda c, a: _run_scrape(c, a, changes_only=True),
        "hunt": _cmd_hunt,
        "sold": _cmd_sold,
        "history": _cmd_history,
        "stats": _cmd_stats,
        "export": _cmd_export,
        "bbox": _cmd_bbox,
    }
    try:
        client = RightmoveClient(settings)
        status = handlers[args.command](client, args)
        return max(status, _report_replay(client, quiet=args.json))
    except RightmoveError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
