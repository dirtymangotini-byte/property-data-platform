"""Exception types raised by the scraper."""

from __future__ import annotations


class RightmoveError(RuntimeError):
    """Base class for every error this package raises."""


class FetchError(RightmoveError):
    """A request failed and retrying will not help (404, 410, bad URL, ...)."""


class ListingGone(FetchError):
    """The listing page is gone (HTTP 404/410), so retrying cannot help."""


class BlockedError(FetchError):
    """Rightmove's CDN refused or challenged us (403 / 429 / captcha page).

    The message usually means one of: the IP is a datacenter/cloud range, the
    request rate is too high, or the exit country is not the UK.  See the
    "Getting blocked" section of the README.
    """


class ParseError(RightmoveError):
    """The page arrived but did not contain the JSON payload we expected.

    Usually means Rightmove changed their markup, or the response was a
    soft block (an HTML page with no data in it).
    """
