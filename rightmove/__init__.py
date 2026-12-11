"""A comprehensive Rightmove scraper: live listings, full detail, media,
floor-plan OCR, price history and Land-Registry sold prices.

Typical use from Python::

    from rightmove import Settings, RightmoveClient

    client = RightmoveClient(Settings(data_dir="data"))
    results = client.search("Bristol", channel="buy", max_pages=2)
    record = client.listing(results[0]["listing_id"])

or from the command line, see ``rightmove --help``.
"""

from .config import Settings
from .client import RightmoveClient
from .errors import BlockedError, FetchError, ParseError, RightmoveError

__all__ = [
    "Settings",
    "RightmoveClient",
    "RightmoveError",
    "FetchError",
    "BlockedError",
    "ParseError",
]

__version__ = "1.0.0"
