from __future__ import annotations

import datetime as dt
import email.utils

from rightmove.http import MAX_RETRY_AFTER, HttpClient, _retry_after


def test_retry_after_parses_seconds_and_http_dates():
    assert _retry_after({"Retry-After": "120"}) == 120.0
    assert _retry_after({"retry-after": "0"}) == 0.0
    assert _retry_after({}) is None
    assert _retry_after({"Retry-After": "not a date"}) is None
    assert _retry_after({"Retry-After": "9999"}) == MAX_RETRY_AFTER

    when = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)
    parsed = _retry_after({"Retry-After": email.utils.format_datetime(when, usegmt=True)})
    assert parsed is not None
    assert 20 <= parsed <= 31


def test_get_waits_for_retry_after(settings, monkeypatch):
    client = HttpClient(settings)
    try:
        responses = iter(
            [
                (429, "too many requests", "https://example.com/1", 7.0),
                (200, "ok", "https://example.com/1", None),
            ]
        )
        monkeypatch.setattr(client, "_raw_get", lambda url, headers: next(responses))
        sleeps: list[float] = []
        monkeypatch.setattr("rightmove.http.time.sleep", sleeps.append)

        response = client.get("https://example.com/1")

        assert response.ok
        assert sleeps == [7.0]
    finally:
        client.close()
