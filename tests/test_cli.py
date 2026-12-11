import pytest

from rightmove.cli import _price, _table, build_parser


def test_scrape_arguments_parse():
    args = build_parser().parse_args(
        ["scrape", "Bristol", "--pages", "2", "--sold", "--min-beds", "2", "--json"]
    )
    assert args.command == "scrape"
    assert args.pages == 2
    assert args.sold is True
    assert args.min_beds == 2
    assert args.json is True


def test_every_command_parses():
    parser = build_parser()
    cases = [
        ["locations", "Bristol"],
        ["search", "Bristol", "--channel", "rent"],
        ["property", "12345678"],
        ["watch", "Bristol"],
        ["sold", "BS1 4AA", "--pages", "3"],
        ["history", "12345678"],
        ["export", "--out", "x.csv"],
        ["bbox", "--north", "51.5", "--south", "51.4", "--east", "-2.5", "--west", "-2.6"],
        ["stats"],
    ]
    for case in cases:
        args = parser.parse_args(case)
        assert args.command == case[0]


def test_global_options_are_accepted_after_the_command():
    args = build_parser().parse_args(
        ["search", "Bristol", "--proxy", "http://localhost:8080", "-v", "--no-cache"]
    )
    assert args.proxy == "http://localhost:8080"
    assert args.verbose == 1
    assert args.no_cache is True


def test_capture_and_replay_flags():
    args = build_parser().parse_args(
        ["scrape", "Bristol", "--capture", "corpus", "--replay", "other"]
    )
    assert args.capture == "corpus"
    assert args.replay == "other"


def test_split_prices_flag_parses():
    args = build_parser().parse_args(["scrape", "Bristol", "--split-prices"])
    assert args.split_prices is True


def test_incomplete_crawl_has_its_own_exit_status(tmp_path, monkeypatch, capsys):
    from rightmove.client import RightmoveClient
    from rightmove.cli import CRAWL_INCOMPLETE, main

    result = {
        "query": "Bristol",
        "location": {"display_name": "Bristol", "location_identifier": "REGION^219"},
        "channel": "buy",
        "seen": 25,
        "detailed": 24,
        "new": 0,
        "price_changes": 0,
        "status_changes": 0,
        "failures": [{"listing_id": "1", "reason": "timeout"}],
        "changes": [],
        "listings": [],
        "sold": [],
        "complete": False,
        "start_page": 1,
        "next_page": 2,
        "retried": 1,
        "error": "search page 2 returned HTTP 503",
    }
    monkeypatch.setattr(RightmoveClient, "scrape", lambda self, *a, **k: result)

    code = main(["scrape", "Bristol", "--data-dir", str(tmp_path / "data")])

    assert code == CRAWL_INCOMPLETE
    output = capsys.readouterr().out
    assert "Retried    1 failed listings" in output
    assert "Incomplete before page 2" in output


def test_export_options_are_limited_to_real_choices():
    args = build_parser().parse_args(["export", "--out", "x.csv", "--what", "sold"])
    assert args.what == "sold"
    with pytest.raises(SystemExit):
        build_parser().parse_args(["export", "--out", "x.csv", "--what", "all"])


def test_quiet_flag_was_removed():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["stats", "-q"])


def test_bbox_command_lists_only_matches_inside_the_box(settings, capsys):
    import json

    from rightmove.cli import main
    from rightmove.store import Store

    store = Store(settings.db)
    store.upsert_listing(
        {
            "listing_id": "1",
            "channel": "buy",
            "status": "available",
            "display_address": "12 Example Street, Bristol",
            "latitude": 51.4501,
            "longitude": -2.5879,
        }
    )
    store.upsert_listing(
        {
            "listing_id": "2",
            "channel": "buy",
            "status": "available",
            "display_address": "Far Away Road, Leeds",
            "latitude": 53.8,
            "longitude": -1.55,
        }
    )
    store.close()

    status = main(
        [
            "bbox",
            "--db", str(settings.db),
            "--north", "51.47",
            "--south", "51.44",
            "--east", "-2.58",
            "--west", "-2.61",
            "--json",
        ]
    )

    assert status == 0
    assert [row["listing_id"] for row in json.loads(capsys.readouterr().out)] == ["1"]


def test_price_formatting():
    assert _price("£650,000", 650000) == "£650,000"
    assert _price(None, None) == "-"


def test_table_alignment():
    rendered = _table(["id", "price"], [["1", "£1"], ["22", "£2"]])
    lines = rendered.splitlines()
    assert lines[0].startswith("id")
    assert len(lines) == 4
