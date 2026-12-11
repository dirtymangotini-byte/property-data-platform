"""End-to-end pipeline test: no network, real parsing and storage.

The HTTP layer is replaced with a stub that serves the HTML fixtures, so the
whole chain (typeahead -> search -> detail -> normalise -> SQLite) is exercised
exactly as it runs in production.
"""

from __future__ import annotations

import json

import pytest

from rightmove.client import RightmoveClient
from rightmove.http import Fetched
from rightmove.locations import LocationResolver
from rightmove.media import download_listing_media


class StubHttp:
    def __init__(self, routes: dict[str, str]):
        self.routes = routes
        self.requests: list[str] = []

    def get(self, url: str, **_kwargs) -> Fetched:
        self.requests.append(url)
        for needle, body in self.routes.items():
            if needle in url:
                return Fetched(url=url, status=200, text=body)
        return Fetched(url=url, status=404, text="")

    def get_json(self, url: str, **kwargs):
        import json

        return json.loads(self.get(url, **kwargs).text)

    def download(self, url: str, destination, *, kind: str | None = None) -> bool:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"\x89PNG\r\n")
        return True

    def close(self) -> None:
        pass


class _FlakyHttp(StubHttp):
    """Stub that can block the second search page and fail one listing."""

    def __init__(self, routes: dict[str, str]):
        super().__init__(routes)
        self.block_page_two = True
        self.broken_listing: str | None = "33334444"

    def get(self, url: str, **kwargs) -> Fetched:
        if self.block_page_two and "index=25" in url:
            return Fetched(url=url, status=503, text="blocked")
        if self.broken_listing and f"properties/{self.broken_listing}" in url:
            return Fetched(url=url, status=500, text="")
        return super().get(url, **kwargs)


def _search_html(total: int, cards: int = 2) -> str:
    properties = [
        {
            "id": 11112222,
            "price": {"amount": 650000, "displayPrices": [{"displayPrice": "£650,000"}]},
            "propertyUrl": "/properties/11112222",
            "displayAddress": "Example Street, Bristol",
        },
        {
            "id": 33334444,
            "price": {"amount": 1250, "displayPrices": [{"displayPrice": "£1,250 pcm"}]},
            "propertyUrl": "/properties/33334444",
            "displayAddress": "Harbour Road, Bristol",
        },
    ][:cards]
    payload = {
        "props": {
            "pageProps": {
                "searchResults": {"resultCount": str(total), "properties": properties}
            }
        }
    }
    return (
        '<script id="__NEXT_DATA__" type="application/json">'
        f"{json.dumps(payload)}</script>"
    )


class _PriceStub(StubHttp):
    """Search totals depend on the price range, so splitting can be tested."""

    def get(self, url: str, **kwargs) -> Fetched:
        if "find.html" in url:
            from urllib.parse import parse_qs, urlparse

            params = parse_qs(urlparse(url).query)
            low = int((params.get("minPrice") or ["0"])[0])
            high = int((params.get("maxPrice") or ["50000000"])[0])
            total = 2000 if high - low > 40_000_000 else 10
            self.requests.append(url)
            return Fetched(url=url, status=200, text=_search_html(total))
        return super().get(url, **kwargs)


def _client(settings, routes: dict[str, str], stub_cls=StubHttp):
    client = RightmoveClient(settings)
    client.http.close()
    stub = stub_cls(routes)
    client.http = stub
    client.locations = LocationResolver(stub, None)
    return client, stub


@pytest.fixture
def routes(read_fixture):
    property_html = read_fixture("property_page.html")
    return {
        "typeahead": read_fixture("typeahead.json"),
        "find.html": read_fixture("search_page.html"),
        "properties/11112222": property_html,
        "properties/33334444": property_html.replace("£650,000", "£1,250"),
        "house-prices": read_fixture("sold_prices_page.html"),
    }


def test_locations_resolve(settings, routes):
    client, _ = _client(settings, routes)
    location = client.resolve_location("Bristol")
    assert location.identifier == "REGION^219"
    assert location.display_name == "Bristol"
    client.close()


def test_full_scrape_pipeline(settings, routes):
    client, stub = _client(settings, routes)

    result = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    assert result["seen"] == 2
    assert result["detailed"] == 2
    assert result["new"] == 2
    assert result["failures"] == []

    stored = client.store.get_listing("11112222")
    assert stored["bedrooms"] == 3
    assert stored["price_amount"] == 650000
    assert stored["size_sqft"] == 995
    assert stored["postcode"] == "BS1 4AA"

    assert any("find.html" in url for url in stub.requests)
    assert any("/properties/11112222" in url for url in stub.requests)
    client.close()


def test_price_change_is_detected_on_the_second_run(settings, read_fixture):
    routes = {
        "typeahead": read_fixture("typeahead.json"),
        "find.html": read_fixture("search_page.html"),
        "properties/11112222": read_fixture("property_page.html"),
        "properties/33334444": read_fixture("property_page.html"),
    }
    client, _ = _client(settings, routes)
    client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    routes["properties/11112222"] = read_fixture("property_page.html").replace(
        "£650,000", "£625,000"
    )
    second = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    assert second["new"] == 0
    assert second["price_changes"] == 1
    change = next(item for item in second["changes"] if item["listing_id"] == "11112222")
    assert change["kind"] == "price_change"
    assert "650,000" in change["old_price"]
    assert "625,000" in change["new_price"]
    assert client.store.get_listing("11112222")["price_changes"] == 1
    client.close()


def test_no_ocr_skips_floorplan_ocr_even_when_enabled(settings, routes, monkeypatch):
    import rightmove.floorplan as floorplan

    settings.ocr_floorplans = True
    calls: list[str] = []
    monkeypatch.setattr(
        floorplan,
        "ocr_image",
        lambda path, _settings: calls.append(str(path)) or "995 sq ft",
    )

    client, _ = _client(settings, routes)
    record = client.listing("11112222", download_media=True, ocr=False)
    client.close()

    assert record["floorplans"][0]["local_path"], "the plan should have been downloaded"
    assert calls == [], "ocr=False must skip OCR even when ocr_floorplans is on"
    assert "floorplan_measurements" not in record
    assert record["size_sqft"] == 995


def test_search_only_mode_stores_cards(settings, routes):
    client, _ = _client(settings, routes)
    result = client.scrape("Bristol", max_pages=1, details=False)

    assert result["seen"] == 2
    assert result["detailed"] == 0
    assert client.store.get_listing("33334444")["price_amount"] == 1250
    client.close()


def test_sold_prices_are_stored(settings, routes):
    client, _ = _client(settings, routes)
    records = client.sold_prices("BS1 4AA", pages=1)

    assert len(records) == 2
    assert client.store.stats()["sold_records"] == 2
    client.close()


def test_scrape_with_sold_flag(settings, routes):
    client, _ = _client(settings, routes)
    result = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False, sold=True)
    assert len(result["sold"]) == 2
    client.close()


def test_history_combines_observed_and_advertised(settings, routes):
    client, _ = _client(settings, routes)
    client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    history = client.history("11112222")
    assert history["listing"]["listing_id"] == "11112222"
    assert len(history["observed"]) == 1
    assert len(history["advertised"]) == 2
    assert history["advertised"][0]["date"] == "2023-04-02"
    client.close()


def test_gone_listing_is_reported_as_a_failure(settings, read_fixture):
    routes = {
        "typeahead": read_fixture("typeahead.json"),
        "find.html": read_fixture("search_page.html"),
        # no route for properties/... -> stub answers 404
    }
    client, _ = _client(settings, routes)
    client.store.upsert_listing(
        {"listing_id": "11112222", "channel": "buy", "status": "available", "price_amount": 1}
    )
    result = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    assert result["detailed"] == 0
    assert len(result["failures"]) == 2
    assert "no longer exists" in result["failures"][0]["reason"]
    assert client.store.get_listing("11112222")["is_active"] == 0
    client.close()


def test_interrupted_crawl_resumes_at_the_next_page(settings, routes):
    client, stub = _client(settings, routes, stub_cls=_FlakyHttp)
    stub.broken_listing = None

    first = client.scrape("Bristol", max_pages=2, download_media=False, ocr=False)

    # Page 1 was stored even though page 2 was blocked.
    assert first["complete"] is False
    assert first["start_page"] == 1
    assert first["seen"] == 2
    assert client.store.get_listing("11112222") is not None

    stub.block_page_two = False
    stub.requests.clear()
    second = client.scrape("Bristol", max_pages=2, download_media=False, ocr=False)

    assert second["complete"] is True
    assert second["start_page"] == 2
    assert not any("index=0" in url for url in stub.requests)
    assert any("index=25" in url for url in stub.requests)
    assert client.store.conn.execute("SELECT COUNT(*) FROM crawls").fetchone()[0] == 0
    client.close()


def test_failed_listing_is_retried_before_resuming(settings, routes):
    client, stub = _client(settings, routes, stub_cls=_FlakyHttp)

    first = client.scrape("Bristol", max_pages=2, download_media=False, ocr=False)

    assert [item["listing_id"] for item in first["failures"]] == ["33334444"]
    assert client.store.get_listing("33334444") is None

    stub.broken_listing = None
    stub.block_page_two = False
    second = client.scrape("Bristol", max_pages=2, download_media=False, ocr=False)

    assert second["retried"] == 1
    assert second["failures"] == []
    assert client.store.get_listing("33334444") is not None
    client.close()


def test_parallel_detail_workers_store_every_listing(settings, routes):
    settings.detail_workers = 2
    client, _ = _client(settings, routes)

    result = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    assert result["detailed"] == 2
    assert result["failures"] == []
    assert client.store.stats()["listings_total"] == 2
    client.close()


def test_empty_search_raises_a_health_warning(settings, read_fixture):
    routes = {
        "typeahead": read_fixture("typeahead.json"),
        "find.html": _search_html(0, cards=0),
    }
    client, _ = _client(settings, routes)
    result = client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    assert result["complete"] is True
    assert any("no listings" in warning for warning in result["warnings"])
    client.close()


def test_split_prices_crawls_each_band(settings, routes):
    client, stub = _client(settings, routes, stub_cls=_PriceStub)

    result = client.scrape("Bristol", split_prices=True, download_media=False, ocr=False)

    assert result["bands"] == 2
    assert result["complete"] is True
    assert result["seen"] == 2
    assert len(result["listings"]) == 2
    find_urls = [url for url in stub.requests if "find.html" in url]
    assert any("maxPrice=25000000" in url for url in find_urls)
    assert any("minPrice=25000001" in url for url in find_urls)
    client.close()


def test_media_download_writes_into_per_listing_folders(settings):
    client, _ = _client(settings, {})

    record = {
        "listing_id": "42",
        "images": [{"url": "https://media.rightmove.co.uk/1k/2/3/IMG_00_0000.jpeg"}],
        "floorplans": [{"url": "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"}],
    }
    download_listing_media(client.http, settings, record)

    assert record["images"][0]["local_path"].endswith("photos/00-IMG_00_0000.jpeg")
    assert record["floorplans"][0]["local_path"].endswith("floorplans/00-FP_00_0000.gif")
    assert record["media_dir"].endswith("media/42")
    client.close()


def test_export_from_the_client(settings, routes, tmp_path):
    client, _ = _client(settings, routes)
    client.scrape("Bristol", max_pages=1, download_media=False, ocr=False)

    path = client.export(tmp_path / "out.csv")
    assert path.exists()
    assert "11112222" in path.read_text("utf-8")

    json_path = client.export(tmp_path / "out.json", fmt="json")
    assert json_path.exists()
    client.close()
