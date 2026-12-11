"""Search-results scraping and pagination."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterator

from .errors import BlockedError
from .extract import extract_search_results
from .http import HttpClient
from .normalize import normalize_search_card, to_int
from .urls import MAX_SEARCH_PAGES, MAX_SEARCH_INDEX, RESULTS_PER_PAGE, normalise_channel, search_url

log = logging.getLogger(__name__)


@dataclass
class SearchQuery:
    """Everything that goes into a Rightmove search URL."""

    location_identifier: str
    channel: str = "buy"
    radius: float | None = None
    min_price: int | None = None
    max_price: int | None = None
    min_bedrooms: int | None = None
    max_bedrooms: int | None = None
    property_types: str | None = None
    sort_type: int | None = None
    include_sstc: bool = True
    keywords: str | None = None
    max_days_since_added: int | None = None
    extra: dict = field(default_factory=dict)

    def url(self, index: int = 0) -> str:
        return search_url(
            self.location_identifier,
            channel=self.channel,
            index=index,
            radius=self.radius,
            min_price=self.min_price,
            max_price=self.max_price,
            min_bedrooms=self.min_bedrooms,
            max_bedrooms=self.max_bedrooms,
            property_types=self.property_types,
            sort_type=self.sort_type,
            include_sstc=self.include_sstc,
            keywords=self.keywords,
            max_days_since_added=self.max_days_since_added,
            extra=self.extra,
        )


@dataclass
class SearchPage:
    index: int
    total: int | None
    cards: list[dict]


@dataclass
class SearchProgress:
    """How far a paged fetch got, so an interrupted crawl can be resumed."""

    complete: bool = False
    truncated: bool = False  # stopped at Rightmove's page ceiling
    error: str | None = None


def parse_search_page(html: str, *, channel: str = "buy", index: int = 0) -> SearchPage:
    """Parse one ``find.html`` page into normalised cards."""
    payload = extract_search_results(html)
    raw_total = payload.get("resultCount")
    total = to_int(raw_total)
    cards = []
    for item in payload.get("properties") or []:
        try:
            card = normalize_search_card(item, channel=channel)
        except Exception as exc:  # one bad card must not kill the page
            log.debug("skipping unparsable search card: %s", exc)
            continue
        if card.get("listing_id"):
            cards.append(card)
    return SearchPage(index=index, total=total, cards=cards)


def iter_search_pages(
    client: HttpClient,
    query: SearchQuery,
    *,
    max_pages: int | None = None,
    start_page: int = 1,
    progress: SearchProgress | None = None,
) -> Iterator[SearchPage]:
    """Yield pages of results until Rightmove runs out (or the cap is hit).

    When ``progress`` is given, a block or a failed page is recorded there and
    iteration stops instead of raising, so the caller can save how far it got.
    Without it a block still raises, which is what a plain search wants.
    """
    page = max(1, start_page)
    limit = max_pages if max_pages else MAX_SEARCH_PAGES
    cap = min(limit, MAX_SEARCH_PAGES)

    if page > cap:
        # The saved position is past the requested pages: a previous run had
        # already finished them.
        if progress is not None:
            progress.complete = True
        return

    while page <= cap:
        index = (page - 1) * RESULTS_PER_PAGE
        url = query.url(index)
        try:
            response = client.get(url)
        except BlockedError as exc:
            if progress is None:
                raise
            progress.error = str(exc)
            log.warning("search page %d blocked; stopping so the crawl can resume", page)
            return
        if not response.ok:
            message = f"search page {page} returned HTTP {response.status}"
            log.warning("%s", message)
            if progress is not None:
                progress.error = message
            return
        parsed = parse_search_page(response.text, channel=query.channel, index=index)
        if not parsed.cards:
            log.debug("search page %d had no results, stopping", page)
            if progress is not None:
                progress.complete = True
            return
        yield parsed

        if parsed.total is not None:
            last_index = min(parsed.total, MAX_SEARCH_INDEX)
            if index + RESULTS_PER_PAGE >= last_index:
                if progress is not None:
                    progress.complete = True
                return
        page += 1

    if cap == MAX_SEARCH_PAGES:
        log.warning(
            "stopped at Rightmove's %d-page limit; narrow the search "
            "(postcode or outcode) to see the rest",
            MAX_SEARCH_PAGES,
        )
        if progress is not None:
            progress.truncated = True
    if progress is not None:
        progress.complete = True


def search(
    client: HttpClient,
    query: SearchQuery,
    *,
    max_pages: int | None = None,
    dedupe: bool = True,
) -> list[dict]:
    """Collect every card across the requested pages."""
    results: list[dict] = []
    seen: set[str] = set()
    for page in iter_search_pages(client, query, max_pages=max_pages):
        for card in page.cards:
            listing_id = card["listing_id"]
            if dedupe and listing_id in seen:
                continue
            seen.add(listing_id)
            results.append(card)
    log.info(
        "search %s (%s): %d listings",
        query.location_identifier,
        normalise_channel(query.channel),
        len(results),
    )
    return results
