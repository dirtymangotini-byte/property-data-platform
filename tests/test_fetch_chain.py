"""The fetch fallback chain, with every route mocked (no network)."""

from __future__ import annotations

import pytest

from rightmove.errors import BlockedError, FetchError
from rightmove.http import HttpClient


def test_auto_falls_back_to_the_reader_after_a_403(settings, monkeypatch):
    settings.fetch_mode = "auto"
    settings.retries = 3
    client = HttpClient(settings)
    direct: list[str] = []
    reader: list[str] = []

    monkeypatch.setattr(
        client, "_raw_get", lambda url, headers: (direct.append(url) or (403, "Forbidden", url, None))
    )
    monkeypatch.setattr(
        client,
        "_raw_get_reader",
        lambda url, headers=None: (
            reader.append(url) or (200, "<html>reader page</html>", url, None)
        ),
    )

    response = client.get("https://www.rightmove.co.uk/property-for-sale/find.html")

    assert response.ok
    assert response.via == "reader"
    assert response.text == "<html>reader page</html>"
    # A 403 is not retried on the blocked route; it falls through at once.
    assert direct == ["https://www.rightmove.co.uk/property-for-sale/find.html"]
    assert reader == ["https://www.rightmove.co.uk/property-for-sale/find.html"]


def test_reader_target_can_be_a_template(settings):
    settings.reader_url = "https://reader.example/fetch?target={url}"
    client = HttpClient(settings)

    assert client.reader_target("https://example.com/a?b=1") == (
        "https://reader.example/fetch?target=https://example.com/a?b=1"
    )


def test_direct_mode_never_calls_the_reader(settings, monkeypatch):
    settings.fetch_mode = "direct"
    settings.retries = 1
    client = HttpClient(settings)

    monkeypatch.setattr(client, "_raw_get", lambda url, headers: (403, "Forbidden", url, None))
    monkeypatch.setattr(
        client,
        "_raw_get_reader",
        lambda *args, **kwargs: pytest.fail("reader must not be used in direct mode"),
    )

    with pytest.raises(BlockedError) as caught:
        client.get("https://www.rightmove.co.uk/properties/1")

    assert "RIGHTMOVE_FETCH_MODE=reader" in str(caught.value)


def test_reader_mode_skips_direct(settings, monkeypatch):
    settings.fetch_mode = "reader"
    client = HttpClient(settings)

    monkeypatch.setattr(
        client, "_raw_get", lambda *args, **kwargs: pytest.fail("direct must be skipped")
    )
    monkeypatch.setattr(
        client,
        "_raw_get_reader",
        lambda url, headers=None: (200, "<html>from reader</html>", url, None),
    )

    response = client.get("https://www.rightmove.co.uk/properties/1")

    assert response.via == "reader"
    assert response.text == "<html>from reader</html>"


def test_proxy_is_only_tried_when_configured(settings, monkeypatch):
    settings.fetch_mode = "auto"
    settings.retries = 1
    settings.proxy = "http://127.0.0.1:9"
    client = HttpClient(settings)

    monkeypatch.setattr(client, "_raw_get", lambda url, headers: (403, "Forbidden", url, None))
    monkeypatch.setattr(client, "_raw_get_reader", lambda url, headers=None: (403, "nope", url, None))
    monkeypatch.setattr(
        client, "_raw_get_proxy", lambda url, headers: (200, "via proxy", url, None)
    )

    response = client.get("https://www.rightmove.co.uk/properties/1")

    assert response.via == "proxy"
    assert response.text == "via proxy"


def test_reader_connection_error_still_tries_the_proxy(settings, monkeypatch):
    settings.fetch_mode = "auto"
    settings.retries = 1
    settings.proxy = "http://127.0.0.1:9"
    client = HttpClient(settings)

    monkeypatch.setattr(client, "_raw_get", lambda url, headers: (403, "Forbidden", url, None))
    monkeypatch.setattr(
        client,
        "_raw_get_reader",
        lambda *args, **kwargs: (_ for _ in ()).throw(FetchError("reader is down")),
    )
    monkeypatch.setattr(
        client, "_raw_get_proxy", lambda url, headers: (200, "via proxy", url, None)
    )

    response = client.get("https://www.rightmove.co.uk/properties/1")

    assert response.via == "proxy"
    assert response.text == "via proxy"


def test_reader_failure_without_a_proxy_says_what_to_set(settings, monkeypatch):
    settings.fetch_mode = "auto"
    settings.retries = 1
    settings.proxy = None
    client = HttpClient(settings)

    monkeypatch.setattr(client, "_raw_get", lambda url, headers: (403, "Forbidden", url, None))
    monkeypatch.setattr(client, "_raw_get_reader", lambda url, headers=None: (429, "slow down", url, None))
    monkeypatch.setattr("rightmove.http.time.sleep", lambda _seconds: None)

    with pytest.raises(BlockedError) as caught:
        client.get("https://www.rightmove.co.uk/properties/1")

    message = str(caught.value)
    assert "direct then reader" in message
    assert "RIGHTMOVE_READER_API_KEY" in message
    assert "RIGHTMOVE_READER_URL" in message


def test_binary_download_never_uses_the_reader(settings, monkeypatch, tmp_path):
    settings.fetch_mode = "auto"
    settings.proxy = None
    client = HttpClient(settings)
    destination = tmp_path / "floorplan.jpg"

    monkeypatch.setattr(
        client,
        "_raw_get_reader",
        lambda *args, **kwargs: pytest.fail("a text reader cannot serve a JPEG"),
    )
    monkeypatch.setattr(client, "_raw_download", lambda route, url: (403, b""))

    assert client.download("https://media.example/plan.jpg", destination) is False
    assert not destination.exists()


def test_binary_download_rejects_a_text_page(settings, monkeypatch, tmp_path):
    settings.fetch_mode = "auto"
    settings.proxy = None
    client = HttpClient(settings)
    destination = tmp_path / "floorplan.jpg"

    monkeypatch.setattr(
        client, "_raw_download", lambda route, url: (200, b"<html>blocked</html>")
    )

    assert client.download("https://media.example/plan.jpg", destination) is False
    assert not destination.exists()


def test_binary_download_writes_real_bytes(settings, monkeypatch, tmp_path):
    settings.fetch_mode = "auto"
    settings.proxy = None
    client = HttpClient(settings)
    destination = tmp_path / "floorplan.jpg"
    content = b"\xff\xd8\xff\xe0" + b"0" * 64

    monkeypatch.setattr(client, "_raw_download", lambda route, url: (200, content))

    assert client.download("https://media.example/plan.jpg", destination) is True
    assert destination.read_bytes() == content
