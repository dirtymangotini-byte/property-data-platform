import re

import pytest

from rightmove.client import _split_search
from rightmove.errors import BlockedError
from rightmove.http import Fetched
from rightmove.search import (
    SearchProgress,
    SearchQuery,
    iter_search_pages,
    parse_search_page,
)
from rightmove.sold import has_next_page, iter_sold_pages, parse_sold_page


def test_parse_search_page(read_fixture):
    page = parse_search_page(read_fixture("search_page.html"))
    assert page.total == 1234
    assert len(page.cards) == 2
    assert page.cards[0]["listing_id"] == "11112222"
    assert page.cards[0]["price_amount"] == 650000
    assert page.cards[1]["price_period"] == "month"


def test_search_query_url():
    query = SearchQuery(location_identifier="REGION^219", channel="buy", min_price=250000)
    url = query.url(24)
    assert "index=24" in url
    assert "minPrice=250000" in url
    assert "REGION%5E219" in url


class _PagedClient:
    def __init__(self, pages, *, block_from=None):
        self.pages = pages
        self.block_from = block_from
        self.requested: list[int] = []

    def get(self, url, **_kwargs):
        index = int(re.search(r"index=(\d+)", url).group(1))
        self.requested.append(index)
        if self.block_from is not None and index >= self.block_from:
            raise BlockedError("blocked by the CDN")
        return Fetched(url=url, status=200, text=self.pages[index])


def test_interrupted_search_reports_progress_instead_of_raising(read_fixture):
    page = read_fixture("search_page.html")
    client = _PagedClient({0: page, 25: page}, block_from=25)
    progress = SearchProgress()

    pages = list(
        iter_search_pages(
            client, SearchQuery("REGION^219"), max_pages=3, progress=progress
        )
    )

    assert [item.index for item in pages] == [0]
    assert progress.complete is False
    assert "blocked" in progress.error


def test_blocked_search_still_raises_without_progress(read_fixture):
    client = _PagedClient({0: read_fixture("search_page.html")}, block_from=25)

    with pytest.raises(BlockedError):
        list(iter_search_pages(client, SearchQuery("REGION^219"), max_pages=3))


def test_search_can_start_at_a_saved_page(read_fixture):
    client = _PagedClient({25: read_fixture("search_page.html")})
    progress = SearchProgress()

    pages = list(
        iter_search_pages(
            client,
            SearchQuery("REGION^219"),
            max_pages=2,
            start_page=2,
            progress=progress,
        )
    )

    assert client.requested == [25]
    assert len(pages) == 1
    assert progress.complete is True
    assert progress.error is None


def test_sold_pagination_follows_next_page_by_default(read_fixture):
    page_one = read_fixture("sold_prices_page.html")
    page_two = re.sub(r"<nav.*?</nav>", "", page_one, flags=re.S)

    class Stub:
        def __init__(self):
            self.urls: list[str] = []

        def get(self, url, **_kwargs):
            self.urls.append(url)
            if "page=2" in url:
                return Fetched(url=url, status=200, text=page_two)
            return Fetched(url=url, status=200, text=page_one)

    client = Stub()
    pages = list(iter_sold_pages(client, "bs1-4aa"))
    assert len(pages) == 2
    assert len(client.urls) == 2

    limited = Stub()
    assert len(list(iter_sold_pages(limited, "bs1-4aa", pages=1))) == 1
    assert len(limited.urls) == 1


def test_split_search_covers_the_range_without_gaps():
    left, right = _split_search(
        SearchQuery("REGION^219", min_price=100_000, max_price=300_000)
    )
    assert (left.min_price, left.max_price) == (100_000, 200_000)
    assert (right.min_price, right.max_price) == (200_001, 300_000)
    assert _split_search(SearchQuery("REGION^219", min_price=5, max_price=6)) is None


def test_parse_sold_page(read_fixture):
    page = parse_sold_page(read_fixture("sold_prices_page.html"), area="bs1-4aa")

    assert len(page.records) == 2
    assert page.total == 205
    assert page.has_next is True

    first = page.records[0]
    assert first["address"] == "12 Example Street, Bristol, BS1 4AA"
    assert first["price_amount"] == 650000
    assert first["date_sold"] == "2026-01-15"
    assert first["property_type"] == "Terraced"
    assert first["bedrooms"] == 3
    assert first["tenure"] == "Freehold"
    assert first["latitude"] == 51.4501
    assert len(first["transactions"]) == 2
    # Transactions are kept newest-first from the page; the latest wins.
    assert {row["price_amount"] for row in first["transactions"]} == {650000, 560000}

    second = page.records[1]
    assert second["price_amount"] == 325000
    assert second["date_sold"] == "2025-06-03"
    assert second["bedrooms"] == 2


def test_sold_page_without_pagination(read_fixture):
    import re

    html = re.sub(r"<nav.*?</nav>", "", read_fixture("sold_prices_page.html"), flags=re.S)
    assert has_next_page(html) is False


def test_sold_page_with_no_cards():
    page = parse_sold_page("<html><body><p>Nothing here</p></body></html>")
    assert page.records == []
