import pytest
from fastapi.testclient import TestClient

from rightmove.api import app, cors_origins
from rightmove.store import Store

DEMO_IDS = {f"9000000{number}" for number in range(1, 9)}


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "demo.sqlite3"
    monkeypatch.setenv("RIGHTMOVE_API_DB", str(db))
    with TestClient(app) as test_client:
        yield test_client


# ---------------------------------------------------------------------------
# startup and health
# ---------------------------------------------------------------------------
def test_startup_builds_the_demo_database_if_missing(tmp_path, monkeypatch):
    db = tmp_path / "new.sqlite3"
    monkeypatch.setenv("RIGHTMOVE_API_DB", str(db))

    with TestClient(app) as test_client:
        health = test_client.get("/health").json()

    assert db.exists()
    assert health == {"status": "ok", "database": "ok", "listings": 8}


def test_startup_keeps_an_existing_database(tmp_path, monkeypatch):
    db = tmp_path / "existing.sqlite3"
    with Store(db) as store:
        store.upsert_listing(
            {
                "listing_id": "custom-1",
                "channel": "buy",
                "status": "available",
                "display_address": "1 Custom Road, Testville",
                "postcode": "TT1 1AA",
                "outcode": "TT1",
                "property_type": "Flat",
                "bedrooms": 2,
                "price": "£200,000",
                "price_amount": 200_000,
            },
            observed_at="2026-01-01T00:00:00+00:00",
            last_seen="2026-01-01T00:00:00+00:00",
        )

    monkeypatch.setenv("RIGHTMOVE_API_DB", str(db))
    with TestClient(app) as test_client:
        payload = test_client.get("/api/listings").json()
        health = test_client.get("/health").json()

    assert health["listings"] == 1
    assert payload["total"] == 1
    assert payload["items"][0]["listing_id"] == "custom-1"


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "database": "ok",
        "listings": 8,
    }


# ---------------------------------------------------------------------------
# listings
# ---------------------------------------------------------------------------
def test_listings_returns_items_and_total(client):
    response = client.get("/api/listings")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 8
    assert payload["limit"] == 50
    assert payload["offset"] == 0
    assert len(payload["items"]) == 8
    assert {item["listing_id"] for item in payload["items"]} == DEMO_IDS
    alder = next(item for item in payload["items"] if item["listing_id"] == "90000001")
    assert alder["area"] == "Morden"
    assert alder["price_change_count"] == 1
    assert alder["latitude"] == pytest.approx(51.4015)
    assert alder["longitude"] == pytest.approx(-0.1945)


def test_listings_area_filter(client):
    payload = client.get("/api/listings?area=Morden").json()

    assert payload["total"] == 4
    assert {item["area"] for item in payload["items"]} == {"Morden"}
    assert "90000006" in {item["listing_id"] for item in payload["items"]}


def test_listings_outcode_filter(client):
    payload = client.get("/api/listings?area=SM4").json()

    assert payload["total"] == 4
    assert {item["listing_id"] for item in payload["items"]} == {
        "90000001",
        "90000002",
        "90000004",
        "90000006",
    }


def test_listings_price_and_area_filters(client):
    payload = client.get(
        "/api/listings?area=Morden&min_price=300000&max_price=500000"
    ).json()

    assert payload["total"] == 2
    assert {item["listing_id"] for item in payload["items"]} == {
        "90000001",
        "90000002",
    }


def test_listings_beds_filter(client):
    payload = client.get("/api/listings?beds=3").json()

    assert payload["total"] == 2
    assert {item["listing_id"] for item in payload["items"]} == {
        "90000002",
        "90000004",
    }


def test_listings_property_type_filter_is_case_insensitive(client):
    payload = client.get("/api/listings?property_type=flat").json()

    assert payload["total"] == 5
    assert {item["property_type"] for item in payload["items"]} == {"Flat"}


def test_listings_pagination_keeps_the_total_before_slicing(client):
    pages = []
    for offset in (0, 3, 6):
        payload = client.get(
            f"/api/listings?limit=3&offset={offset}"
        ).json()
        assert payload["total"] == 8
        pages.append(payload)

    assert [len(page["items"]) for page in pages] == [3, 3, 2]
    ids = [item["listing_id"] for page in pages for item in page["items"]]
    assert len(ids) == 8
    assert set(ids) == DEMO_IDS


def test_listings_offset_beyond_the_end_returns_an_empty_page(client):
    payload = client.get("/api/listings?offset=100").json()

    assert payload["total"] == 8
    assert payload["items"] == []


def test_listings_unknown_area_is_empty_not_an_error(client):
    response = client.get("/api/listings?area=Nowhere")

    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["items"] == []


def test_listings_rejects_a_reversed_price_range(client):
    response = client.get("/api/listings?min_price=500000&max_price=300000")

    assert response.status_code == 422


def test_listings_rejects_an_oversized_limit(client):
    assert client.get("/api/listings?limit=201").status_code == 422


# ---------------------------------------------------------------------------
# listing detail
# ---------------------------------------------------------------------------
def test_listing_detail_has_record_history_yield_and_deal(client):
    response = client.get("/api/listings/90000001")

    assert response.status_code == 200
    payload = response.json()
    assert payload["listing_id"] == "90000001"
    assert payload["price_amount"] == 315_000
    assert payload["area"] == "Morden"
    assert payload["bedrooms"] == 2
    assert payload["is_active"] is True
    assert payload["price_change_count"] == 1
    assert payload["key_features"] == [
        "Private balcony",
        "Close to Morden station",
    ]
    assert payload["floorplan_rooms"][0]["name"] == "Living room"
    assert payload["price_history"]["price_changes"][0]["percent"] == pytest.approx(
        -3.08, abs=0.01
    )
    assert payload["yield"]["available"] is True
    assert payload["yield"]["monthly_rent"] == 1_550
    assert payload["yield"]["gross_yield_pct"] == pytest.approx(5.90, abs=0.01)
    assert payload["yield"]["net_yield_pct"] == pytest.approx(4.18, abs=0.01)
    assert payload["deal"]["stamp_duty"]["total"] == 21_500
    assert payload["deal"]["stamp_duty"]["bands"][0]["from"] == 0
    assert payload["deal"]["cash_left_in"] == 336_500
    assert payload["deal"]["annual_profit"] == 13_180


def test_listing_detail_for_a_rental_has_no_yield_or_deal(client):
    payload = client.get("/api/listings/90000006").json()

    assert payload["channel"] == "rent"
    assert payload["yield"]["available"] is False
    assert payload["deal"] is None


def test_listing_detail_404(client):
    response = client.get("/api/listings/not-a-real-listing")

    assert response.status_code == 404
    assert response.json()["detail"] == "listing not found"


# ---------------------------------------------------------------------------
# areas and deal
# ---------------------------------------------------------------------------
def test_areas_returns_one_row_per_demo_area(client):
    response = client.get("/api/areas")

    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 5
    morden = next(row for row in rows if row["area"] == "Morden")
    assert morden["listings"] == 4
    assert morden["for_sale"] == 3
    assert morden["for_rent"] == 1
    assert morden["median_price"] == 475_000
    assert morden["median_price_per_bed"] == pytest.approx(158_333.33, abs=0.01)
    assert morden["price_cuts"] == 3
    assert morden["rent_cuts"] == 1
    assert morden["average_days_on_market"] == pytest.approx(94.0, abs=0.1)


def test_deal_endpoint_matches_the_analysis(client):
    response = client.post(
        "/api/deal",
        json={
            "purchase_price": 315_000,
            "monthly_rent": 1_550,
            "refurb_cost": 15_000,
            "additional_property": True,
            "annual_costs": 5_420,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["stamp_duty"]["total"] == 21_500
    assert payload["stamp_duty"]["bands"][0]["from"] == 0
    assert payload["cash_left_in"] == 351_500
    assert payload["annual_rent"] == 18_600
    assert payload["annual_profit"] == 13_180
    assert payload["gross_yield_pct"] == pytest.approx(5.90, abs=0.01)
    assert payload["net_yield_pct"] == pytest.approx(4.18, abs=0.01)
    assert payload["return_on_cash_pct"] == pytest.approx(3.75, abs=0.01)
    assert payload["assumptions"]["annual_costs"] == "provided total"
    assert payload["stamp_duty"]["source"].startswith("GOV.UK")


def test_deal_defaults_to_additional_property_and_20_percent_costs(client):
    payload = client.post(
        "/api/deal",
        json={"purchase_price": 300_000, "monthly_rent": 1_500},
    ).json()

    assert payload["stamp_duty"]["additional_property"] is True
    assert payload["annual_costs"] == 3_600
    assert payload["assumptions"]["annual_costs"] == "20% of rent"


def test_deal_first_time_buyer(client):
    payload = client.post(
        "/api/deal",
        json={
            "purchase_price": 300_000,
            "monthly_rent": 1_500,
            "additional_property": False,
            "first_time_buyer": True,
        },
    ).json()

    assert payload["stamp_duty"]["first_time_buyer_relief_applied"] is True
    assert payload["stamp_duty"]["total"] == 0


def test_deal_rejects_first_time_buyer_with_additional_property(client):
    response = client.post(
        "/api/deal",
        json={
            "purchase_price": 300_000,
            "monthly_rent": 1_500,
            "additional_property": True,
            "first_time_buyer": True,
        },
    )

    assert response.status_code == 422


def test_deal_rejects_bad_numbers(client):
    assert (
        client.post(
            "/api/deal", json={"purchase_price": 0, "monthly_rent": 1_000}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/deal",
            json={"purchase_price": 300_000, "monthly_rent": -1},
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# report, CORS, OpenAPI and read-only shape
# ---------------------------------------------------------------------------
def test_report_markdown(client):
    response = client.get("/api/report.md")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "# Demo property analysis" in response.text
    assert "fictional demo data" in response.text
    assert "## Area summary" in response.text


def test_cors_allows_the_local_dashboard(client):
    response = client.get(
        "/health", headers={"Origin": "http://localhost:5173"}
    )

    assert response.status_code == 200
    assert (
        response.headers.get("access-control-allow-origin")
        == "http://localhost:5173"
    )


def test_cors_preflight_for_the_dashboard(client):
    response = client.options(
        "/api/listings",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert (
        response.headers.get("access-control-allow-origin")
        == "http://localhost:5173"
    )
    assert "GET" in response.headers.get("access-control-allow-methods", "")


def test_dashboard_origin_can_be_configured(monkeypatch):
    monkeypatch.setenv(
        "RIGHTMOVE_DASHBOARD_ORIGIN", "https://dashboard.example"
    )

    origins = cors_origins()

    assert "https://dashboard.example" in origins
    assert "http://localhost:5173" in origins


def test_openapi_lists_every_endpoint(client):
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert {
        "/health",
        "/api/listings",
        "/api/listings/{listing_id}",
        "/api/areas",
        "/api/deal",
        "/api/report.md",
    } <= set(paths)
    assert "get" in paths["/api/listings"]
    assert "post" in paths["/api/deal"]


def test_api_does_not_accept_listing_writes(client):
    assert client.post("/api/listings", json={}).status_code == 405
    assert client.put("/api/listings/90000001", json={}).status_code == 405
    assert client.delete("/api/listings/90000001").status_code == 405
