import json
import sqlite3
from pathlib import Path

import pytest

from rightmove.dataload import (
    build_demo_database,
    ingest_run_folder,
    load_reports,
    main,
)
from rightmove.demo import DEMO_LAST_SEEN, DEMO_LISTINGS
from rightmove.store import SCHEMA_VERSION, Store


def _entry(listing_id: str = "1001", **overrides) -> dict:
    base = {
        "listing_id": listing_id,
        "url": f"https://www.rightmove.co.uk/properties/{listing_id}",
        "address": "1 Example Street, Morden, SM4 5AA",
        "postcode": "SM4 5AA",
        "channel": "buy",
        "status": "available",
        "price": "£300,000",
        "price_amount": 300_000,
        "bedrooms": 2,
        "bathrooms": 1,
        "property_type": "Flat",
        "agent": {"name": "Example Agent (demo)", "company": "Example Agent Ltd"},
        "first_seen": "2026-11-01T07:00:00+00:00",
        "last_seen": "2026-11-01T07:00:00+00:00",
        "rooms": [{"name": "Living room", "area_sqm": 18.4}],
    }
    base.update(overrides)
    return base


def _write_report(folder: Path, name: str, report: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def _new_report(entry: dict | None = None) -> dict:
    return {
        "generated_at": "2026-11-01T07:00:00+00:00",
        "first_run": True,
        "totals": {"new": 1, "price_changes": 0, "status_changes": 0},
        "new": [entry or _entry()],
        "price_changes": [],
        "status_changes": [],
    }


def _change_report() -> dict:
    return {
        "generated_at": "2026-12-01T07:00:00+00:00",
        "first_run": False,
        "totals": {"new": 0, "price_changes": 1, "status_changes": 0},
        "new": [],
        "price_changes": [
            {
                **_entry(
                    price="£285,000",
                    price_amount=285_000,
                    last_seen="2026-12-01T07:00:00+00:00",
                ),
                "change": {
                    "old_price": "£300,000",
                    "new_price": "£285,000",
                    "old_amount": 300_000,
                    "new_amount": 285_000,
                    "amount": -15_000,
                    "percent": -5.0,
                    "at": "2026-12-01T07:00:00+00:00",
                },
            }
        ],
        "status_changes": [],
    }


# ---------------------------------------------------------------------------
# schema
# ---------------------------------------------------------------------------
def test_schema_has_the_listing_fields_and_a_price_history(tmp_path):
    db = tmp_path / "platform.sqlite3"
    with Store(db):
        pass

    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION

    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"listings", "price_history"} <= tables

    listing_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(listings)")
    }
    assert {
        "listing_id",
        "price",
        "price_amount",
        "display_address",
        "postcode",
        "bedrooms",
        "property_type",
        "agent_name",
        "agent_company",
        "first_seen",
        "last_seen",
        "status",
    } <= listing_columns

    history_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(price_history)")
    }
    assert {"listing_id", "observed_at", "price", "price_amount", "status", "event"} <= (
        history_columns
    )
    indexes = {
        row["name"]
        for row in conn.execute("PRAGMA index_list(price_history)")
    }
    assert "idx_history_listing" in indexes
    conn.close()


# ---------------------------------------------------------------------------
# ingest, idempotency and price changes
# ---------------------------------------------------------------------------
def test_ingesting_the_same_report_twice_does_not_duplicate_rows(tmp_path):
    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261101T070000Z.json", _new_report())
    db = tmp_path / "platform.sqlite3"

    first = ingest_run_folder(reports, db)
    with Store(db) as store:
        listing = store.get_listing("1001")
        history = store.price_history("1001")
    assert first.reports == 1
    assert first.new_listings == 1
    assert first.history_rows == 1
    assert listing["first_seen"] == "2026-11-01T07:00:00+00:00"
    assert listing["last_seen"] == "2026-11-01T07:00:00+00:00"
    assert [row["event"] for row in history] == ["first_seen"]

    second = ingest_run_folder(reports, db)
    with Store(db) as store:
        assert len(store.listings()) == 1
        assert store.price_history("1001") == history
        assert store.get_listing("1001")["first_seen"] == listing["first_seen"]
    assert second.new_listings == 0
    assert second.existing_listings == 1
    assert second.price_changes == 0
    assert second.history_rows == 0


def test_a_later_report_records_the_price_change_and_its_old_price(tmp_path):
    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261101T070000Z.json", _new_report())
    _write_report(reports, "hunt-20261201T070000Z.json", _change_report())
    db = tmp_path / "platform.sqlite3"

    stats = ingest_run_folder(reports, db)

    with Store(db) as store:
        listing = store.get_listing("1001")
        history = store.price_history("1001")
    assert stats.reports == 2
    assert stats.listings_seen == 1
    assert stats.new_listings == 1
    assert stats.price_changes == 1
    assert stats.history_rows == 2
    assert listing["price_amount"] == 285_000
    assert listing["price_changes"] == 1
    assert listing["first_seen"] == "2026-11-01T07:00:00+00:00"
    assert listing["last_seen"] == "2026-12-01T07:00:00+00:00"
    assert [row["event"] for row in history] == ["first_seen", "price_change"]
    assert [row["price_amount"] for row in history] == [300_000, 285_000]
    assert history[1]["old_price_amount"] == 300_000
    assert history[1]["observed_at"] == "2026-12-01T07:00:00+00:00"


def test_a_status_change_is_recorded(tmp_path):
    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261101T070000Z.json", _new_report())
    _write_report(
        reports,
        "hunt-20261201T070000Z.json",
        {
            "generated_at": "2026-12-01T07:00:00+00:00",
            "new": [],
            "price_changes": [],
            "status_changes": [
                {
                    **_entry(
                        status="under_offer",
                        last_seen="2026-12-01T07:00:00+00:00",
                    ),
                    "change": {
                        "old_status": "available",
                        "new_status": "under_offer",
                        "at": "2026-12-01T07:00:00+00:00",
                    },
                }
            ],
        },
    )
    db = tmp_path / "platform.sqlite3"

    stats = ingest_run_folder(reports, db)
    with Store(db) as store:
        listing = store.get_listing("1001")
        history = store.price_history("1001")
    assert listing["status"] == "under_offer"
    assert [row["event"] for row in history] == ["first_seen", "status_change"]
    assert stats.price_changes == 0
    assert stats.status_changes == 1
    assert stats.history_rows == 2


def test_rerunning_a_multi_report_folder_is_silent_and_idempotent(tmp_path):
    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261101T070000Z.json", _new_report())
    _write_report(reports, "hunt-20261201T070000Z.json", _change_report())
    db = tmp_path / "platform.sqlite3"

    ingest_run_folder(reports, db)
    with Store(db) as store:
        history = store.price_history("1001")

    again = ingest_run_folder(reports, db)
    with Store(db) as store:
        assert store.price_history("1001") == history
    assert again.price_changes == 0
    assert again.history_rows == 0
    assert again.listings_seen == 1
    assert again.skipped == 0
    assert again.warnings == []


def test_a_change_report_alone_rebuilds_the_previous_price(tmp_path):
    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261201T070000Z.json", _change_report())
    db = tmp_path / "platform.sqlite3"

    stats = ingest_run_folder(reports, db)
    with Store(db) as store:
        history = store.price_history("1001")
        listing = store.get_listing("1001")

    assert stats.new_listings == 1
    assert stats.price_changes == 1
    assert stats.history_rows == 2
    assert [row["event"] for row in history] == ["first_seen", "price_change"]
    assert [row["price_amount"] for row in history] == [300_000, 285_000]
    assert listing["price_amount"] == 285_000
    assert listing["first_seen"] == "2026-11-01T07:00:00+00:00"

    # Loading it again must not add a third row or move the price back.
    again = ingest_run_folder(reports, db)
    with Store(db) as store:
        assert store.price_history("1001") == history
        assert store.get_listing("1001")["price_amount"] == 285_000
    assert again.history_rows == 0


def test_an_older_report_does_not_rewind_a_newer_price(tmp_path):
    newer = tmp_path / "newer"
    _write_report(newer, "hunt-20261201T070000Z.json", _change_report())
    older = tmp_path / "older"
    _write_report(older, "hunt-20261101T070000Z.json", _new_report())
    db = tmp_path / "platform.sqlite3"

    ingest_run_folder(newer, db)
    stats = ingest_run_folder(older, db)

    with Store(db) as store:
        assert store.get_listing("1001")["price_amount"] == 285_000
        assert len(store.price_history("1001")) == 2
    # The change report already seeded the older £300,000 observation, so this
    # is a silent no-op rather than a loss.
    assert stats.skipped == 0
    assert stats.warnings == []
    assert stats.history_rows == 0


def test_an_unknown_older_price_is_skipped_with_a_warning(tmp_path):
    newer = tmp_path / "newer-at-285"
    _write_report(
        newer,
        "hunt-20261201T070000Z.json",
        {
            "generated_at": "2026-12-01T07:00:00+00:00",
            "new": [
                _entry(
                    price="£285,000",
                    price_amount=285_000,
                    first_seen="2026-12-01T07:00:00+00:00",
                    last_seen="2026-12-01T07:00:00+00:00",
                )
            ],
            "price_changes": [],
            "status_changes": [],
        },
    )
    older = tmp_path / "older"
    _write_report(older, "hunt-20261101T070000Z.json", _new_report())
    db = tmp_path / "platform.sqlite3"

    ingest_run_folder(newer, db)
    stats = ingest_run_folder(older, db)

    with Store(db) as store:
        assert store.get_listing("1001")["price_amount"] == 285_000
        assert len(store.price_history("1001")) == 1
    assert stats.skipped == 1
    assert len(stats.warnings) == 1
    assert stats.history_rows == 0


def test_report_folder_prefers_timestamped_reports_over_latest(tmp_path):
    reports = tmp_path / "reports"
    timestamped = _write_report(
        reports, "hunt-20261101T070000Z.json", _new_report()
    )
    _write_report(reports, "latest.json", _new_report())
    loaded = load_reports(reports)
    assert [path for path, _report in loaded] == [timestamped]

    only_latest = tmp_path / "only-latest"
    _write_report(only_latest, "latest.json", _new_report())
    assert [path.name for path, _report in load_reports(only_latest)] == [
        "latest.json"
    ]


def test_entries_without_a_listing_id_are_skipped(tmp_path):
    reports = tmp_path / "reports"
    _write_report(
        reports,
        "hunt-20261101T070000Z.json",
        {
            "generated_at": "2026-11-01T07:00:00+00:00",
            "new": [{"price": "£300,000"}],
            "price_changes": [],
            "status_changes": [],
        },
    )
    stats = ingest_run_folder(reports, tmp_path / "platform.sqlite3")
    assert stats.new_listings == 0
    assert stats.history_rows == 0


# ---------------------------------------------------------------------------
# demo builder
# ---------------------------------------------------------------------------
def test_demo_builder_creates_fictional_listings_with_history(tmp_path):
    db = tmp_path / "demo.sqlite3"
    summary = build_demo_database(db)

    assert summary["listings"] == len(DEMO_LISTINGS) == 8
    assert summary["history_rows"] == 15
    assert summary["price_changes"] == 5
    # One reading changed both price and status (15 Larch Way), so this is the
    # number of status transitions, not the number of status_change rows.
    assert summary["status_changes"] == 3

    with Store(db) as store:
        listings = store.listings()
        assert len(listings) == 8
        events = []
        for listing in listings:
            assert listing["first_seen"] < "2026-12-11"
            assert listing["last_seen"] == DEMO_LAST_SEEN
            assert "demo" in (
                (listing["agent_name"] or "") + (listing["agent_company"] or "")
            ).lower()
            history = store.price_history(listing["listing_id"])
            assert history
            assert history[-1]["price_amount"] == listing["price_amount"]
            events.extend(row["event"] for row in history)
        assert events.count("price_change") == 5
        assert events.count("status_change") == 2

        flat = store.get_listing("90000001")
        assert flat["display_address"] == "1 Alder Grove, Morden, SM4 5AA"
        assert flat["price_amount"] == 315_000
        assert [row["price_amount"] for row in store.price_history("90000001")] == [
            325_000,
            315_000,
        ]


def test_demo_builder_refuses_to_replace_a_database_without_force(tmp_path):
    db = tmp_path / "demo.sqlite3"
    with Store(db):
        pass

    with pytest.raises(FileExistsError):
        build_demo_database(db)

    summary = build_demo_database(db, force=True)
    assert summary["listings"] == 8
    with Store(db) as store:
        assert len(store.listings()) == 8


# ---------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------
def test_command_line_builds_a_demo_and_loads_a_run(tmp_path, capsys):
    demo = tmp_path / "demo.sqlite3"
    assert main(["--demo", "--db", str(demo)]) == 0
    output = capsys.readouterr().out
    assert "Demo database" in output
    assert "fictional" in output
    assert demo.exists()

    reports = tmp_path / "reports"
    _write_report(reports, "hunt-20261101T070000Z.json", _new_report())
    db = tmp_path / "platform.sqlite3"
    assert main(["--from", str(reports), "--db", str(db)]) == 0
    output = capsys.readouterr().out
    assert "Loaded 1 report" in output
    assert "new listings" in output

    with pytest.raises(SystemExit) as error:
        main(["--demo", "--from", str(reports), "--db", str(db)])
    assert error.value.code == 2
