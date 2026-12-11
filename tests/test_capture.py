"""Capture and replay: record real pages, then parse them offline."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from rightmove.capture import (
    MANIFEST,
    CaptureWriter,
    ReplayHttp,
    asset_kind,
    classify,
    corpus_path,
    normalise_url,
)
from rightmove.client import RightmoveClient
from rightmove.config import Settings
from rightmove.errors import FetchError
from rightmove.http import HttpClient


def _manifest(root: Path) -> list[dict]:
    text = (Path(root) / MANIFEST).read_text("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# naming
# ---------------------------------------------------------------------------
def test_corpus_path_mirrors_the_url():
    path = corpus_path("https://www.rightmove.co.uk/properties/12345678")
    assert str(path) == "www.rightmove.co.uk/properties/12345678.html"


def test_corpus_path_folds_the_query_into_the_filename():
    path = corpus_path(
        "https://www.rightmove.co.uk/property-for-sale/find.html"
        "?locationIdentifier=REGION%5E219&index=0"
    )
    assert str(path).startswith("www.rightmove.co.uk/property-for-sale/find.html--")
    assert "REGION-5E219" in str(path)
    assert str(path).endswith(".html")


def test_corpus_path_has_no_path_traversal():
    path = corpus_path("https://host/a/../../etc/passwd")
    assert ".." not in str(path)
    assert not str(path).startswith("/")
    assert str(path) == "host/a/etc/passwd.html"


def test_writer_refuses_to_escape_the_corpus(tmp_path):
    writer = CaptureWriter(tmp_path / "corpus")
    destination = writer.save("https://host/a/../../escape", 200, "body")
    assert destination is not None
    assert (tmp_path / "corpus") in destination.parents


@pytest.mark.parametrize(
    "url,kind",
    [
        ("https://www.rightmove.co.uk/properties/1", "property"),
        ("https://www.rightmove.co.uk/property-for-sale/find.html?x=1", "search"),
        ("https://www.rightmove.co.uk/house-prices/bs1.html", "sold"),
        ("https://los.rightmove.co.uk/typeahead?query=BS1", "location"),
        ("https://www.rightmove.co.uk/other", "other"),
    ],
)
def test_classify(url, kind):
    assert classify(url) == kind


def test_cli_reports_a_missing_replay_corpus(tmp_path, capsys):
    from rightmove.cli import main

    code = main(
        ["stats", "--data-dir", str(tmp_path / "data"), "--replay", str(tmp_path / "nope")]
    )

    assert code == 2
    assert "no capture manifest" in capsys.readouterr().err


def test_normalise_url_sorts_the_query():
    first = normalise_url("https://x/y?b=2&a=1#frag")
    second = normalise_url("https://x/y?a=1&b=2")
    assert first == second == "https://x/y?a=1&b=2"


# ---------------------------------------------------------------------------
# capture
# ---------------------------------------------------------------------------
def test_writer_saves_file_and_manifest(tmp_path, read_fixture):
    writer = CaptureWriter(tmp_path / "corpus")
    url = "https://www.rightmove.co.uk/properties/12345678"
    html = read_fixture("property_page.html")

    destination = writer.save(url, 200, html)

    assert destination is not None and destination.exists()
    assert destination.read_text("utf-8") == html
    entries = _manifest(tmp_path / "corpus")
    assert len(entries) == 1
    assert entries[0]["url"] == url
    assert entries[0]["status"] == 200
    assert entries[0]["kind"] == "property"
    assert entries[0]["bytes"] == len(html)


def test_writer_skips_empty_bodies(tmp_path):
    writer = CaptureWriter(tmp_path / "corpus")
    assert writer.save("https://x/y", 200, "") is None
    assert not (tmp_path / "corpus" / MANIFEST).exists()


def test_http_client_captures_every_fetch(settings, read_fixture):
    settings.capture_dir = settings.data_dir / "corpus"
    settings.cache = False
    client = HttpClient(settings)
    html = read_fixture("property_page.html")
    client._raw_get = lambda url, headers: (200, html, url, None)

    assert client.get("https://www.rightmove.co.uk/properties/12345678").ok

    entries = _manifest(settings.capture_dir)
    assert len(entries) == 1
    assert entries[0]["from_cache"] is False
    assert (settings.capture_dir / entries[0]["file"]).read_text("utf-8") == html


def test_cache_hits_are_captured_too(settings, read_fixture):
    settings.capture_dir = settings.data_dir / "corpus"
    settings.cache = True
    client = HttpClient(settings)
    html = read_fixture("property_page.html")
    calls: list[str] = []

    def raw(url, headers):
        calls.append(url)
        return (200, html, url, None)

    client._raw_get = raw
    url = "https://www.rightmove.co.uk/properties/12345678"
    client.get(url)
    client.get(url)

    assert len(calls) == 1, "second call should have been served from the cache"
    entries = _manifest(settings.capture_dir)
    assert len(entries) == 2
    assert entries[1]["from_cache"] is True


def test_writer_saves_media_assets_with_their_kind(tmp_path):
    writer = CaptureWriter(tmp_path / "corpus")
    url = "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"
    content = b"GIF89a a captured floor plan"

    destination = writer.save_binary(url, 200, content, kind="floorplans")

    assert destination is not None
    assert destination.read_bytes() == content
    assert destination.suffix == ".gif"
    entry = _manifest(tmp_path / "corpus")[0]
    assert entry["kind"] == "floorplan"
    assert entry["binary"] is True
    assert entry["bytes"] == len(content)
    assert (tmp_path / "corpus" / entry["file"]).read_bytes() == content


def test_asset_kind_falls_back_to_the_url():
    assert asset_kind("https://m/x/floorplan-1.jpeg") == "floorplan"
    assert asset_kind("https://m/x/brochure.pdf") == "brochure"
    assert asset_kind("https://m/x/IMG_00_0000.jpeg") == "image"
    assert asset_kind("https://m/x/IMG_00_0000.jpeg", "images") == "image"


def _fake_session(content: bytes, status: int = 200, calls: list | None = None):
    def get(url):
        if calls is not None:
            calls.append(url)
        return SimpleNamespace(status_code=status, content=content)

    return SimpleNamespace(get=get, close=lambda: None)


def test_download_captures_image_bytes(settings, tmp_path):
    settings.capture_dir = settings.data_dir / "corpus"
    content = b"\x89PNG floor plan bytes"
    client = HttpClient(settings)
    client._backend = "httpx"
    client._session = _fake_session(content)

    url = "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"
    assert client.download(url, tmp_path / "plan.gif", kind="floorplans") is True

    entry = _manifest(settings.capture_dir)[0]
    assert entry["binary"] is True
    assert entry["kind"] == "floorplan"
    assert (settings.capture_dir / entry["file"]).read_bytes() == content


def test_already_downloaded_assets_are_captured_from_disk(settings, tmp_path):
    settings.capture_dir = settings.data_dir / "corpus"
    destination = tmp_path / "plan.gif"
    destination.write_bytes(b"GIF89a cached on disk")
    client = HttpClient(settings)
    client._backend = "httpx"
    calls: list[str] = []
    client._session = _fake_session(b"", calls=calls)

    url = "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"
    assert client.download(url, destination, kind="floorplans") is True

    assert calls == [], "an existing file must not be re-requested"
    entry = _manifest(settings.capture_dir)[0]
    assert (settings.capture_dir / entry["file"]).read_bytes() == destination.read_bytes()


def test_not_found_bodies_are_captured(settings):
    settings.capture_dir = settings.data_dir / "corpus"
    client = HttpClient(settings)
    client._raw_get = lambda url, headers: (410, "gone", url, None)

    response = client.get("https://www.rightmove.co.uk/properties/1")

    assert response.status == 410
    assert _manifest(settings.capture_dir)[0]["status"] == 410


def test_capture_is_off_by_default(settings, read_fixture):
    client = HttpClient(settings)
    assert client._capture is None
    client._raw_get = lambda url, headers: (200, "x", url, None)
    client.get("https://x/y")
    assert not (settings.data_dir / "corpus").exists()


# ---------------------------------------------------------------------------
# replay
# ---------------------------------------------------------------------------
def _corpus(tmp_path, read_fixture) -> Path:
    root = tmp_path / "corpus"
    writer = CaptureWriter(root)
    writer.save(
        "https://www.rightmove.co.uk/properties/12345678",
        200,
        read_fixture("property_page.html"),
    )
    return root


def test_replay_serves_a_captured_page(tmp_path, read_fixture):
    root = _corpus(tmp_path, read_fixture)
    replay = ReplayHttp(root)

    response = replay.get("https://www.rightmove.co.uk/properties/12345678")

    assert response.ok
    assert response.from_cache is True
    assert "propertyData" in response.text


def test_replay_tolerates_reordered_query_parameters(tmp_path, read_fixture):
    root = tmp_path / "corpus"
    CaptureWriter(root).save("https://x/find.html?a=1&b=2", 200, "page")
    replay = ReplayHttp(root)

    assert replay.get("https://x/find.html?b=2&a=1").text == "page"


def test_replay_miss_is_recorded_not_fetched(tmp_path, read_fixture):
    replay = ReplayHttp(_corpus(tmp_path, read_fixture))

    response = replay.get("https://www.rightmove.co.uk/properties/99999999")

    assert response.status == 404
    assert replay.misses == ["https://www.rightmove.co.uk/properties/99999999"]


def test_replay_reports_an_uncaptured_asset(tmp_path, read_fixture):
    replay = ReplayHttp(_corpus(tmp_path, read_fixture))
    url = "https://media.rightmove.co.uk/a.jpeg"

    assert replay.download(url, tmp_path / "a.jpeg") is False

    assert not (tmp_path / "a.jpeg").exists()
    assert replay.asset_misses == [url]


def test_replay_serves_captured_assets(tmp_path, read_fixture):
    root = _corpus(tmp_path, read_fixture)
    url = "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"
    content = b"GIF89a captured floor plan"
    CaptureWriter(root).save_binary(url, 200, content, kind="floorplans")
    replay = ReplayHttp(root)

    destination = tmp_path / "plan.gif"

    assert replay.download(url, destination) is True
    assert destination.read_bytes() == content
    assert replay.asset_misses == []


def test_replay_requires_a_manifest(tmp_path):
    with pytest.raises(FetchError, match="no capture manifest"):
        ReplayHttp(tmp_path / "empty")


def test_replay_rejects_an_empty_manifest(tmp_path):
    (tmp_path / MANIFEST).write_text("", "utf-8")
    with pytest.raises(FetchError, match="no readable pages"):
        ReplayHttp(tmp_path)


# ---------------------------------------------------------------------------
# the whole loop: capture a live-shaped crawl, then replay it offline
# ---------------------------------------------------------------------------
def test_replayed_floorplan_is_downloaded_and_ocrd(tmp_path, read_fixture, monkeypatch):
    import rightmove.floorplan as floorplan

    root = tmp_path / "corpus"
    writer = CaptureWriter(root)
    writer.save(
        "https://www.rightmove.co.uk/properties/12345678",
        200,
        read_fixture("property_page.html"),
    )
    plan_url = "https://media.rightmove.co.uk/1k/2/3/FP_00_0000.gif"
    writer.save_binary(plan_url, 200, b"GIF89a captured floor plan", kind="floorplans")

    seen: dict[str, Path] = {}

    def fake_ocr(path, _settings):
        seen["path"] = Path(path)
        return "Total floor area 92.4 sq m (995 sq ft)"

    monkeypatch.setattr(floorplan, "ocr_image", fake_ocr)

    replay_settings = Settings(
        data_dir=tmp_path / "replay",
        replay_dir=root,
        download_images=False,
        download_floorplans=True,
        ocr_floorplans=True,
    )
    client = RightmoveClient(replay_settings)
    try:
        record = client.listing("12345678", ocr=True)
    finally:
        client.close()

    assert seen["path"].read_bytes() == b"GIF89a captured floor plan"
    measurement = record["floorplan_measurements"][0]
    assert measurement["sqft"] == 995
    assert "92.4" in measurement["ocr_text"]
    assert Path(record["floorplans"][0]["local_path"]).exists()
    assert client.replay_misses == []
    assert client.replay_asset_misses == []


def test_cli_replay_reports_a_partial_capture(tmp_path, read_fixture, capsys):
    from rightmove.cli import REPLAY_INCOMPLETE, main

    root = _corpus(tmp_path, read_fixture)
    code = main(
        [
            "property",
            "12345678",
            "99999999",
            "--replay",
            str(root),
            "--data-dir",
            str(tmp_path / "data"),
            "--no-media",
            "--no-ocr",
        ]
    )

    captured = capsys.readouterr()
    assert code == REPLAY_INCOMPLETE
    assert "replay incomplete: 1 of 2 requested pages" in captured.err
    assert "99999999" in captured.err


def test_cli_replay_of_a_complete_capture_exits_zero(tmp_path, read_fixture, capsys):
    from rightmove.cli import main

    root = _corpus(tmp_path, read_fixture)
    code = main(
        [
            "property",
            "12345678",
            "--replay",
            str(root),
            "--data-dir",
            str(tmp_path / "data"),
            "--no-media",
            "--no-ocr",
        ]
    )

    assert code == 0
    assert "(1 of 1 pages)" in capsys.readouterr().out


def test_capture_then_replay_full_pipeline(tmp_path, settings, read_fixture):
    corpus = tmp_path / "corpus"
    settings.capture_dir = corpus
    settings.download_images = False
    settings.download_floorplans = False
    settings.ocr_floorplans = False

    routes = {
        "typeahead": read_fixture("typeahead.json"),
        "find.html": read_fixture("search_page.html"),
        "house-prices": read_fixture("sold_prices_page.html"),
        "properties/11112222": read_fixture("property_page.html"),
        "properties/33334444": read_fixture("property_page.html"),
    }

    def fake_transport(url, headers):
        for needle, body in routes.items():
            if needle in url:
                return (200, body, url, None)
        return (404, "", url, None)

    client = RightmoveClient(settings)
    client.http._raw_get = fake_transport
    live = client.scrape("Bristol", max_pages=1, sold=True)
    assert live["detailed"] == 2
    assert live["sold"]
    client.close()

    kinds = {entry["kind"] for entry in _manifest(corpus)}
    assert {"location", "search", "property", "sold"} <= kinds

    # A fresh database, no transport patched, network replaced by the capture.
    replay_settings = Settings(
        data_dir=tmp_path / "replay",
        replay_dir=corpus,
        download_images=False,
        download_floorplans=False,
        ocr_floorplans=False,
    )
    replayed = RightmoveClient(replay_settings)
    assert isinstance(replayed.http, ReplayHttp)

    result = replayed.scrape("Bristol", max_pages=1, sold=True)

    assert result["seen"] == 2
    assert result["detailed"] == 2
    assert result["new"] == 2
    assert result["failures"] == []
    assert len(result["sold"]) == 2
    assert replayed.replay_misses == []

    stored = replayed.store.get_listing("11112222")
    assert stored["price_amount"] == 650000
    assert stored["size_sqft"] == 995
    assert stored["postcode"] == "BS1 4AA"
    replayed.close()
