import json
from pathlib import Path

from rightmove.criteria import Criterion
from rightmove.hunt import (
    console_summary,
    describe_rooms,
    render_markdown,
    run_hunt,
    write_report,
)
from rightmove.store import Store


def _record(**overrides):
    base = {
        "listing_id": "1",
        "url": "https://www.rightmove.co.uk/properties/1",
        "channel": "buy",
        "price": "£300,000",
        "price_amount": 300_000,
        "status": "available",
        "display_address": "12 Example Street, Bristol",
        "postcode": "BS1 4AA",
        "bedrooms": 2,
        "bathrooms": 1,
        "property_type": "Flat",
        "title": "A two bedroom flat",
        "description": "A light flat with a private balcony.",
        "key_features": ["Private balcony"],
        "floorplans": [],
        "floorplan_rooms": [
            {"name": "living room", "width_m": 4.6, "length_m": 4.0, "area_sqm": 18.4},
            {"name": "kitchen", "width_m": 3.0, "length_m": 3.03, "area_sqm": 9.1},
        ],
        "size_sqm": 74.0,
        "size_sqft": 797.0,
    }
    base.update(overrides)
    return base


def _card(**overrides):
    base = {
        "listing_id": "1",
        "url": "https://www.rightmove.co.uk/properties/1",
        "channel": "buy",
        "price": "£300,000",
        "price_amount": 300_000,
        "status": "available",
        "display_address": "12 Example Street, Bristol",
        "bedrooms": 2,
        "bathrooms": 1,
        "property_type": "Flat",
    }
    base.update(overrides)
    return base


class FakeClient:
    """The small part of RightmoveClient that run_hunt uses."""

    def __init__(self, store, cards, records):
        self.store = store
        self.cards = cards
        self.records = records
        self.http = None

    def resolve_location(self, query):
        return query

    def search_by_location(self, location, **_kwargs):
        return self.cards

    def listing(self, listing_id, **_kwargs):
        record = dict(self.records[str(listing_id)])
        record["change"] = self.store.upsert_listing(record)
        return record


def test_history_keeps_every_price_with_both_sides(settings):
    store = Store(settings.db)
    store.upsert_listing(
        _record(), observed_at="2026-01-01T00:00:00+00:00"
    )
    store.upsert_listing(
        _record(), observed_at="2026-01-02T00:00:00+00:00"
    )
    store.upsert_listing(
        _record(price="£285,000", price_amount=285_000),
        observed_at="2026-01-03T00:00:00+00:00",
    )

    history = store.price_history("1")
    assert [entry["event"] for entry in history] == ["first_seen", "price_change"]
    assert history[0]["price_amount"] == 300_000
    assert history[1]["price_amount"] == 285_000
    assert history[1]["old_price"] == "£300,000"
    assert history[1]["old_price_amount"] == 300_000
    assert store.get_listing("1")["first_seen"] == "2026-01-01T00:00:00+00:00"

    changes = store.changes_since("2026-01-02T12:00:00+00:00")
    assert changes["new"] == []
    change = changes["price_changes"][0]
    assert change["previous_price_amount"] == 300_000
    assert change["price_amount"] == 285_000
    assert change["change_amount"] == -15_000
    assert change["change_pct"] == -5.0
    assert change["observed_at"] == "2026-01-03T00:00:00+00:00"
    store.close()


def test_diff_does_not_repeat_unchanged_listings(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")

    first = store.changes_since("")
    assert len(first["new"]) == 1

    store.upsert_listing(_record(), observed_at="2026-01-02T00:00:00+00:00")
    second = store.changes_since("2026-01-01T12:00:00+00:00")
    assert second["new"] == []
    assert second["price_changes"] == []
    assert second["status_changes"] == []
    store.close()


def test_status_change_records_the_old_status(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")
    store.upsert_listing(
        _record(status="under_offer"), observed_at="2026-01-02T00:00:00+00:00"
    )

    changes = store.changes_since("2026-01-01T12:00:00+00:00")
    assert changes["status_changes"][0]["old_status"] == "available"
    assert changes["status_changes"][0]["status"] == "under_offer"
    store.close()


def test_default_baseline_is_the_previous_hunt_finish(settings):
    store = Store(settings.db)
    first = store.start_run("hunt", "search_criteria.yaml")
    store.upsert_listing(_record(), observed_at="2026-01-01T00:00:00+00:00")
    store.finish_run(first)
    assert store.last_run_finished("hunt") is not None

    store.upsert_listing(
        _record(price="£285,000", price_amount=285_000),
        observed_at="2099-01-02T00:00:00+00:00",
    )
    changes = store.changes_since(store.last_run_finished("hunt"))
    assert changes["new"] == []
    assert len(changes["price_changes"]) == 1
    store.close()


def test_diff_can_be_restricted_to_this_run(settings):
    store = Store(settings.db)
    store.upsert_listing(_record(listing_id="1"), observed_at="2026-01-01T00:00:00+00:00")
    store.upsert_listing(_record(listing_id="2"), observed_at="2026-01-01T00:00:00+00:00")

    changes = store.changes_since("", listing_ids=["2"])
    assert [row["listing_id"] for row in changes["new"]] == ["2"]
    store.close()


def test_room_sizes_read_naturally():
    assert describe_rooms(
        [
            {"name": "living room", "area_sqm": 18.4},
            {"name": "bedroom 1", "width_m": 3.0, "length_m": 4.0},
        ]
    ) == "Living Room 18.4 m² · Bedroom 1 12.0 m²"
    assert describe_rooms([]) == ""


def test_first_hunt_reports_new_listings_with_rooms(settings):
    store = Store(settings.db)
    client = FakeClient(store, [_card()], {"1": _record()})
    criterion = Criterion(
        name="Bristol flats",
        location="Bristol",
        max_price=325_000,
        min_bedrooms=2,
        property_types=["flat"],
        must_have_keywords=["balcony"],
    )

    report = run_hunt(
        client,
        [criterion],
        criteria_file="search_criteria.yaml",
        since="2025-12-31T00:00:00+00:00",
    )

    assert report["totals"]["new"] == 1
    assert report["totals"]["price_changes"] == 0
    entry = report["new"][0]
    assert entry["listing_id"] == "1"
    assert entry["first_seen"] == store.get_listing("1")["first_seen"]
    assert entry["room_summary"].startswith("Living Room 18.4 m²")
    assert entry["floorplan_note"] is None

    markdown = render_markdown(report)
    assert "# Flat hunt" in markdown
    assert "£300,000" in markdown
    assert "Living Room 18.4 m²" in markdown
    assert "first_seen" not in markdown  # readable prose, not field names
    store.close()


def test_second_hunt_reports_only_the_price_cut(settings):
    store = Store(settings.db)
    record = _record(observed_at="2026-01-01T00:00:00+00:00")
    client = FakeClient(store, [_card()], {"1": record})
    criterion = Criterion(
        name="Bristol flats",
        location="Bristol",
        max_price=325_000,
        min_bedrooms=2,
        property_types=["flat"],
    )

    run_hunt(client, [criterion], since="2025-12-31T00:00:00+00:00")

    cheaper = _record(
        price="£285,000",
        price_amount=285_000,
        observed_at="2026-01-05T09:00:00+00:00",
    )
    client.cards = [_card(price="£285,000", price_amount=285_000)]
    client.records = {"1": cheaper}
    report = run_hunt(
        client,
        [criterion],
        since="2026-01-01T00:00:00+00:00",
    )

    assert report["totals"]["new"] == 0
    assert report["totals"]["price_changes"] == 1
    change = report["price_changes"][0]["change"]
    assert change["old_price"] == "£300,000"
    assert change["new_price"] == "£285,000"
    assert change["amount"] == -15_000
    assert change["percent"] == -5.0
    assert change["at"] == "2026-01-05T09:00:00+00:00"

    markdown = render_markdown(report)
    assert "£300,000 → £285,000 (-£15,000, -5.0%)" in markdown
    assert "first seen 2026-01-01" in markdown
    store.close()


def test_listings_that_miss_the_keywords_are_not_reported(settings):
    store = Store(settings.db)
    record = _record(description="A light flat.", key_features=["Lift access"])
    client = FakeClient(store, [_card()], {"1": record})
    criterion = Criterion(
        name="Bristol flats",
        location="Bristol",
        must_have_keywords=["balcony"],
    )

    report = run_hunt(client, [criterion], since="")

    assert report["totals"]["seen"] == 1
    assert report["totals"]["matched"] == 0
    assert report["new"] == []
    assert "Nothing new that matches the criteria." in render_markdown(report)
    # The listing is still stored, so a later run still knows about it.
    assert store.get_listing("1") is not None
    store.close()


def test_cut_into_budget_is_reported_even_when_now_matched(settings):
    store = Store(settings.db)
    criterion = Criterion(name="Bristol flats", location="Bristol", max_price=300_000)
    client = FakeClient(store, [_card()], {"1": _record()})

    # First run finds it at £320,000: outside the budget, so not reported.
    client.records = {
        "1": _record(
            price="£320,000",
            price_amount=320_000,
            observed_at="2026-01-01T00:00:00+00:00",
        )
    }
    client.cards = [
        _card(price="£320,000", price_amount=320_000)
    ]
    first = run_hunt(client, [criterion], since="2025-12-31T00:00:00+00:00")
    assert first["totals"]["new"] == 0

    # Next run it drops to £295,000, which is in budget.
    client.records = {
        "1": _record(
            price="£295,000",
            price_amount=295_000,
            observed_at="2026-01-06T08:00:00+00:00",
        )
    }
    client.cards = [
        _card(price="£295,000", price_amount=295_000)
    ]
    second = run_hunt(client, [criterion], since="2026-01-01T12:00:00+00:00")
    assert second["totals"]["new"] == 0
    assert second["totals"]["price_changes"] == 1
    assert second["price_changes"][0]["change"]["old_price"] == "£320,000"
    store.close()


def test_unreadable_floorplan_is_reported_not_guessed(settings):
    store = Store(settings.db)
    record = _record(
        floorplans=[{"url": "https://media.example/plan.png"}],
        floorplan_rooms=None,
        size_sqm=None,
        size_sqft=None,
    )
    client = FakeClient(store, [_card()], {"1": record})
    criterion = Criterion(name="Bristol flats", location="Bristol")

    report = run_hunt(client, [criterion], since="")

    assert report["totals"]["unreadable_floorplans"] == 1
    gap = report["floorplan_gaps"][0]
    assert "could not be read" in gap["note"]
    assert report["new"][0]["rooms"] == []
    markdown = render_markdown(report)
    assert "Floor plans that could not be read (1)" in markdown
    assert "could not be read" in markdown
    store.close()


def test_reports_are_written_as_markdown_and_json(settings, tmp_path):
    store = Store(settings.db)
    client = FakeClient(store, [_card()], {"1": _record()})
    report = run_hunt(
        client, [Criterion(name="Bristol flats", location="Bristol")], since=""
    )

    paths = write_report(report, tmp_path / "reports")
    markdown = Path(paths["latest_markdown"]).read_text(encoding="utf-8")
    payload = json.loads(Path(paths["latest_json"]).read_text(encoding="utf-8"))

    assert "Flat hunt" in markdown
    assert payload["totals"]["new"] == 1
    assert Path(paths["markdown"]).exists()
    assert console_summary(payload).startswith("Flat hunt: 1 search")
    store.close()
