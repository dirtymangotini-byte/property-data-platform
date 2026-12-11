import json
import subprocess
import sys
from pathlib import Path

import pytest

from rightmove.analysis import (
    area_listings,
    area_median_price_history,
    area_summary,
    build_report,
    deal_calculator,
    estimated_monthly_rent,
    listing_history,
    listing_price_changes,
    main,
    resolve_area,
    stamp_duty,
    yield_analysis,
    yield_for_listing,
)
from rightmove.demo import build_demo_database
from rightmove.store import Store


@pytest.fixture
def demo_db(tmp_path):
    db = tmp_path / "demo.sqlite3"
    build_demo_database(db)
    return db


@pytest.fixture
def demo_store(demo_db):
    with Store(demo_db) as store:
        yield store


@pytest.fixture
def testville_store(tmp_path):
    with Store(tmp_path / "testville.sqlite3") as store:
        base = {
            "listing_id": "1",
            "channel": "buy",
            "status": "available",
            "display_address": "1 Testville Road, Testville, TT1 1AA",
            "postcode": "TT1 1AA",
            "outcode": "TT1",
            "bedrooms": 2,
            "property_type": "Flat",
            "first_seen": "2026-01-01T00:00:00+00:00",
        }
        store.upsert_listing(
            {**base, "price": "£310,000", "price_amount": 310_000},
            observed_at="2026-01-01T00:00:00+00:00",
            last_seen="2026-01-11T00:00:00+00:00",
        )
        store.upsert_listing(
            {**base, "price": "£300,000", "price_amount": 300_000},
            observed_at="2026-01-05T00:00:00+00:00",
            last_seen="2026-01-11T00:00:00+00:00",
        )
        store.upsert_listing(
            {
                "listing_id": "2",
                "channel": "buy",
                "status": "available",
                "display_address": "2 Testville Road, Testville, TT1 1BB",
                "postcode": "TT1 1BB",
                "outcode": "TT1",
                "bedrooms": 4,
                "property_type": "House",
                "price": "£400,000",
                "price_amount": 400_000,
                "first_seen": "2026-02-01T00:00:00+00:00",
            },
            observed_at="2026-02-01T00:00:00+00:00",
            last_seen="2026-02-11T00:00:00+00:00",
        )
        store.upsert_listing(
            {
                "listing_id": "3",
                "channel": "rent",
                "status": "available",
                "display_address": "3 Testville Road, Testville, TT1 1CC",
                "postcode": "TT1 1CC",
                "outcode": "TT1",
                "bedrooms": 1,
                "property_type": "Flat",
                "price": "£1,500 pcm",
                "price_amount": 1_500,
                "first_seen": "2026-03-01T00:00:00+00:00",
            },
            observed_at="2026-03-01T00:00:00+00:00",
            last_seen="2026-03-11T00:00:00+00:00",
        )
        yield store


# ---------------------------------------------------------------------------
# rent assumptions
# ---------------------------------------------------------------------------
def test_rent_table_is_small_documented_and_area_specific():
    assert estimated_monthly_rent("Morden", 2)["monthly_rent"] == 1_550
    assert estimated_monthly_rent("morden", 4)["monthly_rent"] == 2_400
    assert estimated_monthly_rent("Morden", 2)["source"] == "repo rent table"
    assert estimated_monthly_rent("Morden", 5) is None
    assert estimated_monthly_rent("Cambridge", 2) is None
    assert estimated_monthly_rent("Morden", None) is None


def test_area_is_found_in_the_address_then_by_unique_outcode():
    assert resolve_area(
        {"display_address": "1 Alder Grove, Morden, SM4 5AA", "outcode": "SM4"}
    ) == "Morden"
    assert resolve_area(
        {"display_address": "1 Somewhere, SW20 1AA", "outcode": "SW20"}
    ) == "Raynes Park"
    # SW19 covers two named areas, so the outcode alone is not enough.
    assert resolve_area(
        {"display_address": "1 Somewhere, SW19 1AA", "outcode": "SW19"}
    ) is None


# ---------------------------------------------------------------------------
# yield
# ---------------------------------------------------------------------------
def test_yield_splits_gross_and_net_with_visible_costs():
    result = yield_analysis(315_000, 1_550, annual_costs=5_420)

    assert result["annual_rent"] == 18_600
    assert result["net_annual_income"] == 13_180
    assert result["gross_yield_pct"] == pytest.approx(5.90, abs=0.01)
    assert result["net_yield_pct"] == pytest.approx(4.18, abs=0.01)
    assert "before mortgage" in result["assumptions"]["finance"]


def test_yield_for_demo_listing_uses_table_and_stored_costs(demo_store):
    result = yield_for_listing(demo_store.get_listing("90000001"))

    assert result["available"] is True
    assert result["monthly_rent"] == 1_550
    assert result["rent"]["source"] == "rent table"
    assert result["area"] == "Morden"
    assert result["costs"]["service_charge"] == 1_450
    assert result["costs"]["ground_rent"] == 250
    assert result["costs"]["total"] == 5_420
    assert result["gross_yield_pct"] == pytest.approx(5.90, abs=0.01)
    assert result["net_yield_pct"] == pytest.approx(4.18, abs=0.01)


def test_rental_listing_has_no_purchase_yield(demo_store):
    result = yield_for_listing(demo_store.get_listing("90000006"))

    assert result["available"] is False
    assert "to rent" in result["reason"]


def test_yield_can_be_overridden_when_the_table_has_no_row():
    listing = {
        "listing_id": "x",
        "channel": "buy",
        "price_amount": 300_000,
        "bedrooms": 2,
        "display_address": "1 Elsewhere, Cambridge",
    }
    missing = yield_for_listing(listing)
    assert missing["available"] is False
    assert "pass monthly_rent" in missing["reason"]

    overridden = yield_for_listing(listing, monthly_rent=1_400)
    assert overridden["available"] is True
    assert overridden["rent"]["source"] == "override"
    assert overridden["gross_yield_pct"] == pytest.approx(5.6, abs=0.01)


# ---------------------------------------------------------------------------
# price history
# ---------------------------------------------------------------------------
def test_listing_price_changes_include_dates_and_percent(demo_store):
    history = listing_history(demo_store, "90000001")

    assert history["first_price_amount"] == 325_000
    assert history["current_price_amount"] == 315_000
    assert len(history["price_changes"]) == 1
    change = history["price_changes"][0]
    assert change["date"] == "2026-10-24"
    assert change["old_amount"] == 325_000
    assert change["new_amount"] == 315_000
    assert change["change_amount"] == -10_000
    assert change["percent"] == pytest.approx(-3.08, abs=0.01)
    assert change["direction"] == "cut"


def test_status_only_change_is_not_a_price_change(demo_store):
    assert listing_price_changes(demo_store, "90000008") == []


def test_rent_cut_is_recorded_in_the_same_history(demo_store):
    changes = listing_price_changes(demo_store, "90000006")

    assert len(changes) == 1
    assert changes[0]["old_amount"] == 1_700
    assert changes[0]["new_amount"] == 1_650
    assert changes[0]["change_amount"] == -50
    assert changes[0]["percent"] == pytest.approx(-2.94, abs=0.01)


def test_area_median_price_history_uses_the_latest_price_per_listing(
    testville_store,
):
    points = area_median_price_history(testville_store, "Testville")

    assert [(p["month"], p["median_price"], p["listings"]) for p in points] == [
        ("2026-01", 300_000, 1),
        ("2026-02", 350_000, 2),
    ]


# ---------------------------------------------------------------------------
# area summary
# ---------------------------------------------------------------------------
def test_area_summary_counts_medians_cuts_and_days(testville_store):
    result = area_summary(testville_store, "Testville")

    assert result["listings"] == 3
    assert result["for_sale"] == 2
    assert result["for_rent"] == 1
    assert result["median_price"] == 350_000
    assert result["median_price_per_bed"] == 125_000
    assert result["price_cuts"] == 1
    assert result["rent_cuts"] == 0
    assert result["listings_with_price_cuts"] == 1
    assert result["average_days_on_market"] == 10.0


def test_area_listings_accept_outcode_and_postcode(testville_store):
    assert len(area_listings(testville_store, "TT1")) == 3
    assert len(area_listings(testville_store, "TT1 1AA")) == 1


def test_area_summary_handles_an_area_with_no_listings(testville_store):
    result = area_summary(testville_store, "Nowhere")

    assert result["listings"] == 0
    assert result["median_price"] is None
    assert result["average_days_on_market"] is None


def test_demo_area_summary_is_consistent(demo_store):
    result = area_summary(demo_store, "Morden")

    assert result["listings"] == 4
    assert result["for_sale"] == 3
    assert result["for_rent"] == 1
    assert result["median_price"] == 475_000
    assert result["median_price_per_bed"] == pytest.approx(158_333.33, abs=0.01)
    assert result["price_cuts"] == 3
    assert result["rent_cuts"] == 1
    assert result["listings_with_price_cuts"] == 3
    assert result["average_days_on_market"] == pytest.approx(94.0, abs=0.1)


def test_demo_median_price_history_moves_with_the_cuts(demo_store):
    points = area_median_price_history(demo_store, "Morden")

    assert [(p["month"], p["median_price"], p["listings"]) for p in points] == [
        ("2026-08", 560_000, 1),
        ("2026-09", 490_000, 3),
        ("2026-10", 490_000, 3),
        ("2026-11", 475_000, 3),
        ("2026-12", 475_000, 3),
    ]


# ---------------------------------------------------------------------------
# stamp duty
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "price,expected",
    [
        (0, 0),
        (125_000, 0),
        (125_001, 0.02),
        (250_000, 2_500),
        (250_001, 2_500.05),
        (925_000, 36_250),
        # The extra £1 is in the 10% band, not the 5% band.
        (925_001, 36_250.10),
        (1_500_000, 93_750),
        (1_500_001, 93_750.12),
    ],
)
def test_stamp_duty_standard_band_boundaries(price, expected):
    result = stamp_duty(price, additional_property=False)
    assert result["total"] == pytest.approx(expected, abs=0.01)


def test_stamp_duty_additional_property_matches_the_official_example():
    result = stamp_duty(300_000, additional_property=True)

    assert result["band_tax"] == 5_000
    assert result["surcharge"] == 15_000
    assert result["total"] == 20_000
    assert result["additional_property_applied"] is True


def test_stamp_duty_first_time_buyer_bands_and_cutoff():
    assert stamp_duty(
        300_000, additional_property=False, first_time_buyer=True
    )["total"] == 0
    assert stamp_duty(
        500_000, additional_property=False, first_time_buyer=True
    )["total"] == 10_000
    over = stamp_duty(
        500_001, additional_property=False, first_time_buyer=True
    )
    assert over["first_time_buyer_relief_applied"] is False
    assert over["total"] == pytest.approx(15_000.05, abs=0.01)


def test_stamp_duty_non_uk_surcharge_stacks_with_other_rates():
    assert stamp_duty(
        125_000, additional_property=False, non_uk_resident=True
    )["total"] == 2_500
    assert stamp_duty(
        300_000, additional_property=True, non_uk_resident=True
    )["total"] == 26_000
    assert stamp_duty(
        300_000,
        additional_property=False,
        first_time_buyer=True,
        non_uk_resident=True,
    )["total"] == 6_000


def test_stamp_duty_rejects_first_time_buyer_with_additional_property():
    with pytest.raises(ValueError):
        stamp_duty(300_000, additional_property=True, first_time_buyer=True)


def test_stamp_duty_higher_rate_needs_a_purchase_of_40_000():
    result = stamp_duty(30_000, additional_property=True)

    assert result["additional_property_applied"] is False
    assert result["surcharge"] == 0
    assert result["total"] == 0


# ---------------------------------------------------------------------------
# deal calculator
# ---------------------------------------------------------------------------
def test_deal_calculator_gives_profit_yield_and_cash_left_in():
    result = deal_calculator(
        315_000,
        monthly_rent=1_550,
        refurb_cost=15_000,
        annual_costs=5_420,
        additional_property=True,
    )

    assert result["stamp_duty"]["total"] == 21_500
    assert result["cash_left_in"] == 351_500
    assert result["annual_rent"] == 18_600
    assert result["annual_profit"] == 13_180
    assert result["gross_yield_pct"] == pytest.approx(5.90, abs=0.01)
    assert result["net_yield_pct"] == pytest.approx(4.18, abs=0.01)
    assert result["return_on_cash_pct"] == pytest.approx(3.75, abs=0.01)


def test_deal_default_costs_are_visible():
    result = deal_calculator(300_000, monthly_rent=1_500, additional_property=False)

    assert result["annual_costs"] == pytest.approx(3_600)
    assert result["assumptions"]["annual_costs"] == "20% of rent"


def test_deal_rejects_bad_inputs():
    with pytest.raises(ValueError):
        deal_calculator(0, monthly_rent=1_000)
    with pytest.raises(ValueError):
        deal_calculator(100_000, monthly_rent=-1)
    with pytest.raises(ValueError):
        deal_calculator(100_000, monthly_rent=1_000, refurb_cost=-1)


# ---------------------------------------------------------------------------
# Markdown report and CLI
# ---------------------------------------------------------------------------
def test_report_is_a_markdown_summary_of_demo_data(demo_store):
    markdown = build_report(demo_store)

    assert markdown.startswith("# Demo property analysis")
    assert "fictional demo data" in markdown
    assert "Data as of 10 December 2026" in markdown
    assert "## Area summary" in markdown
    assert "5 price cuts" in markdown
    assert "4 sale, 1 rent" in markdown
    assert "| Morden | 4 | 3 | £475,000 |" in markdown
    assert "## Median asking price over time" in markdown
    assert "## Yield examples" in markdown
    assert "5.90%" in markdown
    assert "## Price history: 1 Alder Grove" in markdown
    assert "-3.08%" in markdown
    assert "## Example deal" in markdown
    assert "£21,500" in markdown
    assert "## Stamp duty rates used" in markdown
    assert "| Up to £125,000 | 0% | 5% | 2% | 7% |" in markdown
    assert "## Assumptions" in markdown
    assert "real listing data" in markdown


def test_module_command_is_available():
    result = subprocess.run(
        [sys.executable, "-m", "rightmove.analyse", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "rightmove.analyse" in result.stdout


def test_committed_demo_report_matches_current_output(demo_store):
    committed = (
        Path(__file__).resolve().parents[1] / "docs" / "demo-analysis.md"
    )
    assert committed.read_text(encoding="utf-8") == build_report(demo_store)


def test_cli_area_json(demo_db, capsys):
    code = main(["area", "--db", str(demo_db), "--area", "Morden", "--json"])

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["listings"] == 4
    assert payload["median_price"] == 475_000


def test_cli_yield_and_history(demo_db, capsys):
    assert main(["yield", "--db", str(demo_db), "--listing", "90000001"]) == 0
    output = capsys.readouterr().out
    assert "Gross yield" in output
    assert "5.90%" in output

    assert main(
        ["history", "--db", str(demo_db), "--listing", "90000001", "--json"]
    ) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["price_changes"][0]["percent"] == pytest.approx(-3.08, abs=0.01)


def test_cli_area_history_json(demo_db, capsys):
    code = main(
        ["history", "--db", str(demo_db), "--area", "Morden", "--json"]
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["area"] == "Morden"
    assert payload["points"][-1]["median_price"] == 475_000


def test_cli_deal_needs_no_database(capsys):
    code = main(
        [
            "deal",
            "--price",
            "315000",
            "--rent",
            "1550",
            "--refurb",
            "15000",
            "--annual-costs",
            "5420",
            "--json",
        ]
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stamp_duty"]["total"] == 21_500
    assert payload["cash_left_in"] == 351_500


def test_cli_report_writes_markdown(demo_db, tmp_path, capsys):
    destination = tmp_path / "report.md"

    code = main(
        ["report", "--db", str(demo_db), "--out", str(destination)]
    )

    assert code == 0
    assert destination.exists()
    assert "# Demo property analysis" in destination.read_text(encoding="utf-8")
    assert "Markdown report" in capsys.readouterr().out


def test_cli_missing_database_explains_the_fix(tmp_path, capsys):
    code = main(
        [
            "area",
            "--db",
            str(tmp_path / "missing.sqlite3"),
            "--area",
            "Morden",
        ]
    )

    assert code == 2
    assert "build the demo database" in capsys.readouterr().err


def test_cli_deal_rejects_first_time_buyer_with_additional(capsys):
    code = main(
        [
            "deal",
            "--price",
            "300000",
            "--rent",
            "1500",
            "--first-time-buyer",
            "--additional-property",
        ]
    )

    assert code == 2
    assert "cannot be combined" in capsys.readouterr().err
