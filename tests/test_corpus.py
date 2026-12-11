"""Replay a real capture against the parsers.

Point this at a corpus recorded on a live connection and it will check that
every captured page still parses, which is how you find out that Rightmove
changed their markup before a long crawl fails.

    rightmove scrape "Bristol" --pages 2 --capture tests/corpus
    python -m pytest tests/test_corpus.py -v

or set ``RIGHTMOVE_CORPUS=/path/to/corpus``.  Without a corpus every test here
is skipped, so the default suite stays offline and instant.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from rightmove.capture import MANIFEST, ReplayHttp
from rightmove.extract import extract_property_payload, extract_search_results
from rightmove.normalize import normalize_property, normalize_search_card
from rightmove.sold import parse_sold_page


def _corpus_root() -> Path | None:
    override = os.environ.get("RIGHTMOVE_CORPUS")
    if override:
        return Path(override)
    default = Path(__file__).parent / "corpus"
    return default if (default / MANIFEST).exists() else None


CORPUS = _corpus_root()

pytestmark = pytest.mark.skipif(
    CORPUS is None,
    reason="no captured corpus (record one with --capture tests/corpus, "
    "or set RIGHTMOVE_CORPUS)",
)


@pytest.fixture(scope="module")
def entries() -> list[dict]:
    rows = [
        json.loads(line)
        for line in (CORPUS / MANIFEST).read_text("utf-8").splitlines()
        if line.strip()
    ]
    # Last capture of a URL wins.
    latest: dict[str, dict] = {}
    for row in rows:
        latest[row["url"]] = row
    return list(latest.values())


def _body(entry: dict) -> str:
    return (CORPUS / entry["file"]).read_text("utf-8")


def test_captured_property_pages_still_parse(entries):
    pages = [entry for entry in entries if entry["kind"] == "property"]
    assert pages, "corpus contains no property pages"

    for entry in pages:
        payload = extract_property_payload(_body(entry))
        record = normalize_property(payload)

        assert record["listing_id"] in entry["url"], entry["url"]
        assert record["price"] or record["price_amount"], entry["url"]
        assert record["url"] == f"https://www.rightmove.co.uk/properties/{record['listing_id']}"
        assert isinstance(record["images"], list)
        assert isinstance(record["history"], list)


def test_captured_search_pages_still_parse(entries):
    pages = [entry for entry in entries if entry["kind"] == "search"]
    assert pages, "corpus contains no search pages"

    for entry in pages:
        results = extract_search_results(_body(entry))
        cards = [normalize_search_card(item) for item in results.get("properties") or []]

        assert results.get("resultCount") is not None, entry["url"]
        for card in cards:
            assert card["listing_id"]
            assert card["url"].endswith(card["listing_id"])


def test_captured_sold_pages_still_parse(entries):
    pages = [entry for entry in entries if entry["kind"] == "sold"]
    if not pages:
        pytest.skip("corpus contains no sold-prices pages")

    for entry in pages:
        page = parse_sold_page(_body(entry), area=entry["url"])
        for record in page.records:
            assert record["address"]


def test_every_captured_property_can_be_replayed_through_the_client(entries, tmp_path):
    from rightmove.client import RightmoveClient
    from rightmove.config import Settings

    pages = [entry for entry in entries if entry["kind"] == "property"][:5]
    assert pages, "corpus contains no property pages"

    settings = Settings(
        data_dir=tmp_path / "data",
        replay_dir=CORPUS,
        download_images=False,
        download_floorplans=False,
        ocr_floorplans=False,
    )
    settings.ensure_dirs()
    client = RightmoveClient(settings)
    try:
        for entry in pages:
            record = client.listing(entry["url"])
            assert record["listing_id"]
            assert client.replay_misses == []
    finally:
        client.close()


def test_captured_assets_can_be_replayed(entries, tmp_path):
    assets = [entry for entry in entries if entry.get("binary")]
    if not assets:
        pytest.skip("corpus contains no captured media")

    replay = ReplayHttp(CORPUS)
    for entry in assets:
        destination = tmp_path / Path(entry["file"]).name
        assert replay.download(entry["url"], destination), entry["url"]
        assert destination.stat().st_size == entry["bytes"]
    assert replay.asset_misses == []


def test_replay_reports_no_missing_pages(entries):
    replay = ReplayHttp(CORPUS)
    for entry in entries:
        if entry.get("binary"):
            continue
        assert replay.get(entry["url"]).ok
    assert replay.misses == []
    assert replay.requests == len([e for e in entries if not e.get("binary")])
