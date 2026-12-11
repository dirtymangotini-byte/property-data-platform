import datetime as dt
import json

import pytest

from rightmove.store import SCHEMA_VERSION, Store


def _record(**overrides):
    base = {
        "listing_id": "1",
        "price": "£650,000",
        "price_amount": 650000,
        "status": "available",
        "display_address": "Example Street, Bristol",
        "channel": "buy",
        "bedrooms": 3,
        "postcode": "BS1 4AA",
    }
    base.update(overrides)
    return base


def test_first_insert(settings):
    store = Store(settings.db)
    change = store.upsert_listing(_record())

    assert change["is_new"] is True
    listing = store.get_listing("1")
    assert listing["price_amount"] == 650000
    assert listing["first_price_amount"] == 650000
    assert len(store.price_history("1")) == 1
    assert store.price_history("1")[0]["event"] == "first_seen"
    store.close()


def test_repeat_with_same_price_adds_no_history(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")
    change = store.upsert_listing(_record(), observed_at="2026-02-01T00:00:00+00:00")

    assert change["is_new"] is False
    assert change["price_changed"] is False
    assert len(store.price_history("1")) == 1
    assert store.get_listing("1")["last_seen"] == "2026-02-01T00:00:00+00:00"
    store.close()


def test_price_change_is_recorded(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")
    change = store.upsert_listing(
        _record(price="£625,000", price_amount=625000),
        observed_at="2026-02-01T00:00:00+00:00",
    )

    assert change["price_changed"] is True
    assert change["old_price"] == "£650,000"
    assert change["new_price"] == "£625,000"

    listing = store.get_listing("1")
    assert listing["price_amount"] == 625000
    assert listing["price_changes"] == 1
    assert [entry["event"] for entry in store.price_history("1")] == [
        "first_seen",
        "price_change",
    ]
    store.close()


def test_status_change_is_recorded(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")
    change = store.upsert_listing(
        _record(status="under_offer"), observed_at="2026-02-01T00:00:00+00:00"
    )
    assert change["status_changed"] is True
    assert "status_change" in [entry["event"] for entry in store.price_history("1")]
    store.close()


def test_blank_values_do_not_overwrite_known_data(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(description="A nice house"))
    store.upsert_listing(_record(description=None, bedrooms=None))

    listing = store.get_listing("1")
    assert listing["description"] == "A nice house"
    assert listing["bedrooms"] == 3
    store.close()


def test_media_and_floorplan_measurements_are_stored(settings):
    store = Store(settings.db)
    store.upsert_listing(
        _record(
            images=[{"url": "https://m/a.jpeg", "caption": "Front", "local_path": "/tmp/a.jpeg"}],
            floorplans=[{"url": "https://m/fp.gif", "local_path": "/tmp/fp.gif"}],
            floorplan_measurements=[
                {
                    "url": "https://m/fp.gif",
                    "local_path": "/tmp/fp.gif",
                    "sqft": 995,
                    "sqm": 92.4,
                    "method": "explicit_total",
                    "confidence": 0.9,
                    "rooms": [{"name": "Kitchen", "area_sqm": 12.0}],
                    "ocr_text": "Total floor area 92.4 sq m",
                }
            ],
        )
    )
    media = store.conn.execute("SELECT * FROM media WHERE kind='images'").fetchall()
    assert len(media) == 1
    measurements = store.conn.execute("SELECT * FROM floorplan_measurements").fetchall()
    assert len(measurements) == 1
    assert measurements[0]["sqft"] == 995
    assert json.loads(measurements[0]["rooms"])[0]["name"] == "Kitchen"
    store.close()


def test_sold_records_are_idempotent(settings):
    store = Store(settings.db)
    record = {
        "address": "12 Example Street, Bristol, BS1 4AA",
        "price": "£650,000",
        "price_amount": 650000,
        "date_sold": "2026-01-15",
        "area": "bs1-4aa",
        "transactions": [{"date": "2026-01-15", "price": "£650,000", "price_amount": 650000}],
    }
    store.record_sold([record])
    store.record_sold([record])

    rows = store.sold()
    assert len(rows) == 1
    assert rows[0]["price_amount"] == 650000
    store.close()


def test_mark_delisted(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(listing_id="1"))
    store.upsert_listing(_record(listing_id="2"))

    store.mark_delisted(["1"], channel="buy")

    assert store.get_listing("1")["is_active"] == 1
    assert store.get_listing("2")["is_active"] == 0
    assert store.get_listing("2")["delisted_at"] is not None
    store.close()


def test_schema_is_versioned_and_columns_exist(settings):
    store = Store(settings.db)
    assert store.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(listings)")}
    assert {"property_key", "price_per_sqft", "days_on_market"} <= columns
    indexes = {row["name"] for row in store.conn.execute("PRAGMA index_list(listings)")}
    assert "idx_listings_geo" in indexes
    store.close()

    # Re-opening an up-to-date database is a no-op.
    store = Store(settings.db)
    assert store.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    store.close()


def test_migrates_an_existing_version_one_database(tmp_path):
    import sqlite3

    from rightmove.store import SCHEMA

    path = tmp_path / "old.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    conn.close()

    store = Store(path)
    assert store.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(listings)")}
    assert {"property_key", "price_per_sqft", "days_on_market"} <= columns
    assert store.conn.execute("PRAGMA table_info(ocr_cache)").fetchall()
    store.close()


def test_property_key_and_derived_metrics(settings):
    store = Store(settings.db)
    started = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=10)).date().isoformat()
    store.upsert_listing(
        _record(
            display_address="12 Example Street, Bristol, BS1 4AA",
            postcode="BS1 4AA",
            size_sqft=995,
            first_visible_date=started,
        )
    )

    listing = store.get_listing("1")
    assert listing["property_key"] == "12 example street bristol|bs14aa"
    assert listing["price_per_sqft"] == pytest.approx(653.27, abs=0.01)
    assert listing["days_on_market"] == 10
    store.close()


def test_recrawled_sale_fills_a_missing_property_key(settings):
    store = Store(settings.db)
    sale = {
        "address": "12 Example Street, Bristol, BS1 4AA",
        "postcode": "BS1 4AA",
        "price": "£600,000",
        "price_amount": 600000,
        "date_sold": "2025-06-01",
    }
    store.record_sold([sale])
    store.conn.execute("UPDATE sold_prices SET property_key = NULL")
    store.conn.commit()

    store.record_sold([sale])  # same address/date/price: the conflict path

    row = store.conn.execute("SELECT property_key FROM sold_prices").fetchone()
    assert row["property_key"] == "12 example street bristol|bs14aa"
    store.close()


def test_migration_backfills_sold_keys_and_history_matches(settings, tmp_path):
    import sqlite3

    from rightmove.client import RightmoveClient
    from rightmove.config import Settings
    from rightmove.store import MIGRATIONS

    path = tmp_path / "v2.sqlite3"
    conn = sqlite3.connect(path)
    conn.executescript(MIGRATIONS[1])
    conn.executescript(MIGRATIONS[2])
    address = "12 Example Street, Bristol, BS1 4AA"
    conn.execute(
        "INSERT INTO listings"
        " (listing_id, channel, status, display_address, postcode, first_seen, last_seen)"
        " VALUES (?,?,?,?,?,?,?)",
        ("1", "buy", "available", address, "BS1 4AA", "2026-01-01T00:00:00+00:00",
         "2026-01-01T00:00:00+00:00"),
    )
    conn.execute(
        "INSERT INTO sold_prices"
        " (address, postcode, price, price_amount, date_sold, first_seen, last_seen)"
        " VALUES (?,?,?,?,?,?,?)",
        (address, "BS1 4AA", "£600,000", 600000, "2025-06-01",
         "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
    )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()

    store = Store(path)  # migration 3 backfills both sides
    assert store.get_listing("1")["property_key"] == "12 example street bristol|bs14aa"
    assert store.sold()[0]["property_key"] == "12 example street bristol|bs14aa"
    store.close()

    client = RightmoveClient(
        Settings(data_dir=tmp_path / "data", db_path=path, delay_min=0.0, delay_max=0.0)
    )
    try:
        history = client.history("1")
        assert [row["price_amount"] for row in history["sold"]] == [600000]
    finally:
        client.close()


def test_sold_comps_and_relisted_siblings(settings):
    store = Store(settings.db)
    address = "12 Example Street, Bristol, BS1 4AA"
    store.upsert_listing(_record(listing_id="1", display_address=address, postcode="BS1 4AA"))
    store.upsert_listing(_record(listing_id="2", display_address=address, postcode="BS1 4AA"))
    store.record_sold(
        [
            {
                "address": address,
                "postcode": "BS1 4AA",
                "price": "£600,000",
                "price_amount": 600000,
                "date_sold": "2025-06-01",
                "area": "bs1-4aa",
            }
        ]
    )

    key = store.get_listing("1")["property_key"]
    assert [row["listing_id"] for row in store.sibling_listings(key, "1")] == ["2"]
    assert [row["price_amount"] for row in store.sold_comps(key)] == [600000]
    store.close()


def test_ocr_cache_is_keyed_by_image_and_backend(settings):
    store = Store(settings.db)
    store.save_ocr_text("digest", "auto", "Total floor area 92.4 sq m")
    assert store.ocr_text("digest", "auto") == "Total floor area 92.4 sq m"
    assert store.ocr_text("digest", "tesseract") is None
    store.close()


def test_gone_listing_is_marked_delisted(settings):
    store = Store(settings.db)
    store.upsert_listing(_record())

    assert store.mark_listing_delisted("1") is True
    listing = store.get_listing("1")
    assert listing["is_active"] == 0
    assert listing["delisted_at"] is not None
    assert "delisted" in [row["event"] for row in store.price_history("1")]
    assert store.mark_listing_delisted("missing") is False
    store.close()


def test_last_run_seen(settings):
    store = Store(settings.db)
    first = store.start_run("scrape", "Bristol")
    store.finish_run(first, listings_seen=10)
    second = store.start_run("scrape", "Bristol")
    store.finish_run(second, listings_seen=20)

    assert store.last_run_seen("Bristol", before_id=second) == 10
    assert store.last_run_seen("Bristol", before_id=first) is None
    store.close()


def test_crawl_resume_state_and_retry_queue(settings):
    store = Store(settings.db)

    assert store.crawl_page("key") is None
    store.save_crawl("key", next_page=3)
    assert store.crawl_page("key") == 3
    store.save_crawl("key", next_page=4)
    assert store.crawl_page("key") == 4

    store.record_failure("key", "1")
    store.record_failure("key", "1")
    assert store.pending_failures("key") == ["1"]
    store.clear_failure("key", "1")
    assert store.pending_failures("key") == []

    store.record_failure("key", "2")
    store.clear_crawl("key")
    assert store.crawl_page("key") is None
    assert store.pending_failures("key") == []
    store.close()


def test_bbox_query_filters_and_uses_the_spatial_index(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(listing_id="1", latitude=51.45, longitude=-2.59))
    store.upsert_listing(_record(listing_id="2", latitude=52.0, longitude=-2.59))
    store.upsert_listing(_record(listing_id="3"))
    store.upsert_listing(
        _record(listing_id="4", latitude=51.46, longitude=-2.60, channel="rent")
    )

    box = {"north": 51.47, "south": 51.44, "east": -2.58, "west": -2.61}
    assert {row["listing_id"] for row in store.listings_in_bbox(**box)} == {"1", "4"}
    assert [row["listing_id"] for row in store.listings_in_bbox(**box, channel="buy")] == ["1"]
    assert len(store.listings_in_bbox(**box, limit=1)) == 1
    with pytest.raises(ValueError):
        store.listings_in_bbox(north=51.4, south=51.5, east=-2.58, west=-2.61)

    statements: list[str] = []
    store.conn.set_trace_callback(statements.append)
    store.listings_in_bbox(**box)
    store.conn.set_trace_callback(None)
    query = next(sql for sql in statements if "FROM listings" in sql)
    plan = " ".join(
        row["detail"]
        for row in store.conn.execute(f"EXPLAIN QUERY PLAN {query}").fetchall()
    )
    assert "idx_listings_geo" in plan
    store.close()


def test_geojson_export_skips_rows_without_coordinates(settings, tmp_path):
    store = Store(settings.db)
    store.upsert_listing(_record(listing_id="1", latitude=51.4501, longitude=-2.5879))
    store.upsert_listing(_record(listing_id="2"))
    store.record_sold(
        [
            {
                "address": "12 Example Street, Bristol, BS1 4AA",
                "price": "£600,000",
                "price_amount": 600000,
                "date_sold": "2025-06-01",
                "latitude": 51.4501,
                "longitude": -2.5879,
            }
        ]
    )

    payload = json.loads(
        store.export_geojson(tmp_path / "listings.geojson").read_text("utf-8")
    )
    assert payload["type"] == "FeatureCollection"
    assert [feature["properties"]["listing_id"] for feature in payload["features"]] == ["1"]
    feature = payload["features"][0]
    assert feature["geometry"] == {
        "type": "Point",
        "coordinates": [-2.5879, 51.4501],
    }
    assert "latitude" not in feature["properties"]

    sold = json.loads(
        store.export_geojson(tmp_path / "sold.geojson", what="sold").read_text("utf-8")
    )
    assert [feature["properties"]["price_amount"] for feature in sold["features"]] == [600000]
    store.close()


def test_exports(settings, tmp_path):
    store = Store(settings.db)
    store.upsert_listing(_record())
    store.record_sold([{"address": "A", "price": "£1", "price_amount": 1, "date_sold": "2026-01-01"}])

    csv_path = store.export_listings_csv(tmp_path / "listings.csv")
    assert csv_path.read_text("utf-8").splitlines()[0].startswith("listing_id")

    json_path = store.export_json(tmp_path / "all.json")
    payload = json.loads(json_path.read_text("utf-8"))
    assert len(payload["listings"]) == 1
    assert payload["stats"]["sold_records"] == 1
    store.close()


def test_stats(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(size_sqft=995))
    stats = store.stats()
    assert stats["listings_total"] == 1
    assert stats["with_floor_area"] == 1
    assert stats["listings_by_channel"] == {"buy": 1}
    store.close()
