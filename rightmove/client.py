"""High-level client tying search, detail, sold prices and storage together."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, replace
from pathlib import Path
from typing import Iterator

from .capture import ReplayHttp
from .config import Settings
from .errors import ListingGone
from .http import HttpClient
from .locations import Location, LocationResolver
from .property import scrape_property
from .search import SearchProgress, SearchQuery, iter_search_pages, search as run_search
from .sold import scrape_sold
from .store import Store
from .urls import MAX_SEARCH_INDEX, RESULTS_PER_PAGE, normalise_channel

log = logging.getLogger(__name__)

#: Search filters accepted by :meth:`RightmoveClient.search`.
SEARCH_FILTERS = {
    "radius",
    "min_price",
    "max_price",
    "min_bedrooms",
    "max_bedrooms",
    "property_types",
    "sort_type",
    "include_sstc",
    "keywords",
    "max_days_since_added",
}


def _crawl_key(query: SearchQuery, max_pages: int | None) -> str:
    """Stable key for the resume/retry state of one exact crawl request."""
    params = json.dumps(asdict(query), sort_keys=True, default=str)
    return f"{query.channel}|pages={max_pages if max_pages is not None else 'all'}|{params}"


#: How far an over-full search may be split by price (2**depth bands at most).
MAX_SPLIT_DEPTH = 10
MAX_SPLIT_BANDS = 64


def _split_search(query: SearchQuery) -> tuple[SearchQuery, SearchQuery] | None:
    """Halve a search's price range, preserving any bounds the caller set."""
    ceiling = 100_000 if query.channel == "rent" else 50_000_000
    low = query.min_price if query.min_price is not None else 0
    high = query.max_price if query.max_price is not None else ceiling
    if high - low < 2:
        return None
    mid = (low + high) // 2
    return (
        replace(query, min_price=low or None, max_price=mid),
        replace(query, min_price=mid + 1, max_price=high),
    )


class RightmoveClient:
    """Everything the package does, behind one object.

    >>> client = RightmoveClient(Settings(data_dir="data"))
    >>> cards = client.search("Bristol", max_pages=1)           # doctest: +SKIP
    >>> record = client.listing(cards[0]["listing_id"])        # doctest: +SKIP
    """

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or Settings.from_env()
        self.settings.ensure_dirs()
        # A replay client replaces the HTTP layer entirely, so a replay run
        # cannot reach the network even by accident.
        if self.settings.replay_dir:
            if self.settings.capture_dir:
                log.warning("replay is active, so --capture is ignored for this run")
            self.http = ReplayHttp(self.settings.replay_dir)
        else:
            self.http = HttpClient(self.settings)
        self.locations = LocationResolver(
            self.http, self.settings.data_dir / "locations.json"
        )
        self.store = Store(self.settings.db)

    # -- lifecycle -------------------------------------------------------
    def close(self) -> None:
        self.http.close()
        self.store.close()

    def __enter__(self) -> "RightmoveClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    # -- locations -------------------------------------------------------
    def resolve_location(self, query: str) -> Location:
        return self.locations.resolve(query)

    def find_locations(self, query: str, limit: int = 10) -> list[Location]:
        return self.locations.lookup(query, limit=limit)

    # -- search ----------------------------------------------------------
    def search(
        self,
        query: str,
        *,
        channel: str = "buy",
        max_pages: int | None = None,
        **filters,
    ) -> list[dict]:
        """Return result cards for a place name, postcode or identifier."""
        location = self.resolve_location(query)
        return self.search_by_location(
            location, channel=channel, max_pages=max_pages, **filters
        )

    def search_by_location(
        self,
        location: Location,
        *,
        channel: str = "buy",
        max_pages: int | None = None,
        **filters,
    ) -> list[dict]:
        query = self._search_query(location, channel=channel, **filters)
        cards = run_search(
            self.http,
            query,
            max_pages=max_pages if max_pages is not None else self.settings.max_pages,
        )
        for card in cards:
            card["location_identifier"] = location.identifier
        return cards

    def _search_query(self, location: Location, *, channel: str = "buy", **filters) -> SearchQuery:
        clean = {
            key: value
            for key, value in filters.items()
            if key in SEARCH_FILTERS and value is not None
        }
        return SearchQuery(
            location_identifier=location.identifier,
            channel=normalise_channel(channel),
            **clean,
        )

    # -- one listing -----------------------------------------------------
    def listing(
        self,
        listing_id_or_url: str | int,
        *,
        download_media: bool | None = None,
        ocr: bool | None = None,
        save: bool = True,
    ) -> dict:
        """Scrape one listing; returns the record with a ``change`` sub-dict."""
        record = scrape_property(
            self.http,
            self.settings,
            listing_id_or_url,
            download_media=download_media,
            ocr=ocr,
            cache=self.store,
        )
        if save:
            record["change"] = self.store.upsert_listing(record)
        return record

    # -- full pipeline ---------------------------------------------------
    def scrape(
        self,
        query: str,
        *,
        channel: str = "buy",
        max_pages: int | None = None,
        details: bool = True,
        download_media: bool | None = None,
        ocr: bool | None = None,
        sold: bool = False,
        sold_area: str | None = None,
        sold_pages: int | None = None,
        mark_delisted: bool = False,
        split_prices: bool = False,
        **filters,
    ) -> dict:
        """Search an area, fetch every listing in full and store the results.

        An interrupted crawl (a block or a failed page) saves its place, so
        running the same command again resumes at the next page and retries
        listings whose detail page failed.  ``split_prices`` divides a search
        that exceeds Rightmove's ~1,050-result ceiling into price bands and
        crawls each band, so a dense area is covered rather than truncated.
        """
        location = self.resolve_location(query)
        run_id = self.store.start_run("scrape", query)

        search_query = self._search_query(location, channel=channel, **filters)
        queries = [search_query]
        split = False
        if split_prices:
            if max_pages is not None:
                log.warning("--split-prices needs a full crawl; --pages wins")
            else:
                queries = self._plan_split(search_query)
                split = len(queries) > 1
                if split:
                    log.info("split the search into %d price bands", len(queries))

        cards: list[dict] = []
        listings: list[dict] = []
        failures: list[dict] = []
        changes: list[dict] = []
        seen_ids: set[str] = set()
        attempted: set[str] = set()
        new_count = price_changes = status_changes = 0
        start_pages: list[int] = []
        next_page: int | None = None
        complete, truncated, error, retried = True, False, None, 0

        def absorb(record: dict) -> None:
            nonlocal new_count, price_changes, status_changes
            listings.append(record)
            change = record.get("change") or {}
            if change.get("is_new"):
                new_count += 1
            if change.get("price_changed"):
                price_changes += 1
            if change.get("status_changed"):
                status_changes += 1
            if change.get("is_new") or change.get("price_changed") or change.get("status_changed"):
                changes.append(
                    {
                        "listing_id": record.get("listing_id"),
                        "address": record.get("display_address"),
                        "url": record.get("url"),
                        "kind": (
                            "new"
                            if change.get("is_new")
                            else "price_change"
                            if change.get("price_changed")
                            else "status_change"
                        ),
                        "old_price": change.get("old_price"),
                        "new_price": change.get("new_price"),
                        "old_status": change.get("old_status"),
                        "new_status": change.get("new_status"),
                    }
                )

        def detail_pass(listing_ids: list[str], crawl_key: str) -> None:
            attempted.update(listing_ids)
            for record in self._iter_details(
                listing_ids,
                failures,
                crawl_key=crawl_key,
                download_media=download_media,
                ocr=ocr,
            ):
                self.store.clear_failure(crawl_key, record["listing_id"])
                absorb(record)

        for band in queries:
            crawl_key = _crawl_key(band, max_pages)
            band_start = self.store.crawl_page(crawl_key) or 1
            start_pages.append(band_start)
            retry_ids = self.store.pending_failures(crawl_key)
            if details and retry_ids:
                retried += len(retry_ids)
                detail_pass(retry_ids, crawl_key)

            progress = SearchProgress()
            band_next = band_start
            for page in iter_search_pages(
                self.http,
                band,
                max_pages=max_pages,
                start_page=band_start,
                progress=progress,
            ):
                fresh = []
                for card in page.cards:
                    listing_id = card.get("listing_id")
                    if not listing_id or listing_id in seen_ids:
                        continue
                    seen_ids.add(listing_id)
                    cards.append(card)
                    if listing_id not in attempted:
                        fresh.append(card)

                if details:
                    detail_pass([card["listing_id"] for card in fresh], crawl_key)
                else:
                    for card in fresh:
                        change = self.store.upsert_listing(
                            {**card, "status": card.get("status") or "available"}
                        )
                        listings.append(card)
                        if change.get("is_new"):
                            new_count += 1
                            changes.append(
                                {
                                    "listing_id": card["listing_id"],
                                    "address": card.get("display_address"),
                                    "url": card.get("url"),
                                    "kind": "new",
                                }
                            )

                # Details for this page are stored, so a later run can skip it.
                band_next = page.index // RESULTS_PER_PAGE + 2
                self.store.save_crawl(crawl_key, next_page=band_next)

            truncated = truncated or progress.truncated
            if progress.complete and progress.error is None:
                self.store.clear_crawl(crawl_key)
            else:
                complete = False
                error = error or progress.error or "stopped early"
                if next_page is None:
                    next_page = band_next

        start_page = min(start_pages) if start_pages else 1

        if mark_delisted and details and max_pages is None:
            if not split and start_page == 1 and complete and not truncated:
                self.store.mark_delisted(
                    (card["listing_id"] for card in cards if card.get("listing_id")),
                    channel=normalise_channel(channel),
                )
            else:
                log.warning("crawl was not complete, so no listings were marked delisted")

        sold_records: list[dict] = []
        if sold and complete:
            area = sold_area or location.display_name or query
            sold_records = self.sold_prices(
                area, pages=sold_pages or self.settings.sold_pages
            )
        elif sold:
            log.warning("search did not finish, so sold prices were not fetched")

        warnings: list[str] = []
        if not cards and start_page == 1:
            warnings.append("no listings found; the search may be blocked or empty")
        if cards and len(failures) >= 3 and len(failures) * 2 >= len(cards):
            warnings.append(f"{len(failures)} of {len(cards)} detail pages failed")
        if truncated:
            warnings.append("stopped at Rightmove's page limit; results are incomplete")
        previous = self.store.last_run_seen(query, before_id=run_id)
        if start_page == 1 and previous and len(cards) * 2 < previous:
            warnings.append(f"only {len(cards)} listings, versus {previous} last run")

        notes = [f"failures={len(failures)}"]
        if split:
            notes.append(f"price_bands={len(queries)}")
        if start_page > 1:
            notes.append(f"resumed_from_page={start_page}")
        if not complete:
            reason = (error or "stopped early").splitlines()[0]
            notes.append(f"incomplete={reason}")

        self.store.finish_run(
            run_id,
            listings_seen=len(cards),
            listings_new=new_count,
            price_changes=price_changes,
            sold_seen=len(sold_records),
            notes="; ".join(notes),
        )

        return {
            "query": query,
            "location": location.to_dict(),
            "channel": normalise_channel(channel),
            "seen": len(cards),
            "detailed": len(listings) if details else 0,
            "new": new_count,
            "price_changes": price_changes,
            "status_changes": status_changes,
            "failures": failures,
            "changes": changes,
            "listings": listings,
            "sold": sold_records,
            "complete": complete,
            "start_page": start_page,
            "next_page": next_page or start_page,
            "retried": retried,
            "error": error,
            "bands": len(queries),
            "warnings": warnings,
        }

    def _plan_split(self, query: SearchQuery) -> list[SearchQuery]:
        """Probe result counts and halve over-full price ranges until they fit."""
        planned: list[SearchQuery] = []

        def walk(band: SearchQuery, depth: int) -> None:
            if len(planned) >= MAX_SPLIT_BANDS or depth >= MAX_SPLIT_DEPTH:
                log.warning("stopping the price split at %d bands", len(planned))
                planned.append(band)
                return
            probe = next(
                iter_search_pages(self.http, band, max_pages=1, progress=SearchProgress()),
                None,
            )
            halves = None
            if probe and probe.total and probe.total > MAX_SEARCH_INDEX:
                halves = _split_search(band)
            if halves is None:
                planned.append(band)
                return
            walk(halves[0], depth + 1)
            walk(halves[1], depth + 1)

        walk(query, 0)
        return planned

    def _iter_details(
        self,
        listing_ids: list[str],
        failures: list[dict],
        *,
        crawl_key: str,
        download_media: bool | None,
        ocr: bool | None,
    ) -> Iterator[dict]:
        def fetch(listing_id: str) -> dict:
            return self.listing(listing_id, download_media=download_media, ocr=ocr)

        def failed(listing_id: str, exc: Exception) -> None:
            failures.append({"listing_id": listing_id, "reason": str(exc)})
            log.warning("listing %s failed: %s", listing_id, exc)
            # A gone listing is news, not a retry: 404/410 will not change.
            if isinstance(exc, ListingGone):
                self.store.mark_listing_delisted(listing_id)
            else:
                self.store.record_failure(crawl_key, listing_id)

        workers = max(1, self.settings.detail_workers)
        if workers == 1:
            for listing_id in listing_ids:
                try:
                    record = fetch(listing_id)
                except Exception as exc:  # noqa: BLE001 - isolate one bad listing
                    failed(listing_id, exc)
                    continue
                yield record
            return

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(fetch, listing_id): listing_id for listing_id in listing_ids}
            for future in as_completed(futures):
                listing_id = futures[future]
                try:
                    record = future.result()
                except Exception as exc:  # noqa: BLE001 - isolate one bad listing
                    failed(listing_id, exc)
                    continue
                yield record

    # -- sold prices -----------------------------------------------------
    def sold_prices(
        self,
        area: str,
        *,
        pages: int | None = None,
        params: dict | None = None,
        save: bool = True,
    ) -> list[dict]:
        """Sold prices for an area slug, outcode or full postcode.

        ``pages`` defaults to None, which follows Rightmove's pagination to a
        sensible cap (see :data:`rightmove.sold.MAX_SOLD_PAGES`).
        """
        records = scrape_sold(self.http, area, pages=pages, params=params)
        if save and records:
            self.store.record_sold(records)
        return records

    # -- history ---------------------------------------------------------
    def history(self, listing_id: str) -> dict:
        """Observed timeline, Rightmove's history, sales and re-lists."""
        listing = self.store.get_listing(listing_id)
        key = (listing or {}).get("property_key")
        return {
            "listing_id": str(listing_id),
            "listing": listing,
            "observed": self.store.price_history(listing_id),
            "advertised": self.store.listing_history(listing_id),
            "sold": self.store.sold_comps(key),
            "siblings": self.store.sibling_listings(key, str(listing_id)),
        }

    # -- stored data -------------------------------------------------------
    def listings_in_bbox(
        self,
        *,
        north: float,
        south: float,
        east: float,
        west: float,
        channel: str | None = None,
        active_only: bool = False,
        limit: int | None = None,
    ) -> list[dict]:
        """Stored listings inside an inclusive lat/lon box."""
        return self.store.listings_in_bbox(
            north=north,
            south=south,
            east=east,
            west=west,
            channel=channel,
            active_only=active_only,
            limit=limit,
        )

    # -- exports ---------------------------------------------------------
    def export(self, path: str | Path, *, what: str = "listings", fmt: str = "csv") -> Path:
        """Write a CSV of one table, a JSON dump, or a GeoJSON map layer."""
        path = Path(path)
        if fmt.lower() == "geojson":
            return self.store.export_geojson(path, what=what)
        if fmt.lower() == "json":
            return self.store.export_json(path)
        if what == "sold":
            return self.store.export_sold_csv(path)
        return self.store.export_listings_csv(path)

    def stats(self) -> dict:
        return self.store.stats()

    @property
    def replay_misses(self) -> list[str]:
        """Page URLs a replay run asked for but the capture did not contain."""
        return list(self.http.misses) if isinstance(self.http, ReplayHttp) else []

    @property
    def replay_asset_misses(self) -> list[str]:
        """Image / floor-plan URLs a replay run could not serve."""
        return list(self.http.asset_misses) if isinstance(self.http, ReplayHttp) else []

    @property
    def replay_requests(self) -> int:
        """How many page requests a replay run made (hits and misses)."""
        return self.http.requests if isinstance(self.http, ReplayHttp) else 0
