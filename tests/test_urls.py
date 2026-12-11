import pytest

from rightmove.urls import (
    original_media_url,
    property_id_from_url,
    property_url,
    search_url,
    sold_prices_slug,
    sold_prices_url,
    typeahead_url,
)


def test_search_url_encodes_the_caret():
    url = search_url("REGION^219", channel="buy", min_price=100000, max_price=750000)
    assert "/property-for-sale/find.html?" in url
    assert "locationIdentifier=REGION%5E219" in url
    assert "minPrice=100000" in url
    assert "maxPrice=750000" in url


def test_search_url_rent_path_and_index():
    url = search_url("OUTCODE^295", channel="rent", index=48)
    assert "/property-to-rent/find.html?" in url
    assert "index=48" in url
    assert "includeLetAgreed" in url


def test_property_url_and_id_parsing():
    assert property_url(12345678) == "https://www.rightmove.co.uk/properties/12345678"
    assert (
        property_id_from_url("https://www.rightmove.co.uk/properties/12345678#/?channel=RES_BUY")
        == "12345678"
    )
    assert property_id_from_url("/properties/87654321") == "87654321"
    assert property_id_from_url(9876543) == "9876543"


def test_property_id_parsing_rejects_junk():
    with pytest.raises(ValueError):
        property_id_from_url("not a listing")


def test_media_urls_are_upgraded_to_the_original():
    assert (
        original_media_url("https://media.rightmove.co.uk/1k/2/3/IMG_00_0000_max_296x197.jpeg")
        == "https://media.rightmove.co.uk/1k/2/3/IMG_00_0000.jpeg"
    )
    assert original_media_url("https://media.rightmove.co.uk/a/b.jpeg") == (
        "https://media.rightmove.co.uk/a/b.jpeg"
    )


@pytest.mark.parametrize(
    "area,slug",
    [
        ("BS1 4AA", "bs1-4aa"),
        ("Bristol", "bristol"),
        ("Stoke-on-Trent", "stoke-on-trent"),
        ("SW1A", "sw1a"),
    ],
)
def test_sold_prices_slug(area, slug):
    assert sold_prices_slug(area) == slug


def test_sold_prices_url_pagination():
    assert sold_prices_url("BS1") == "https://www.rightmove.co.uk/house-prices/bs1.html"
    assert (
        sold_prices_url("BS1", page=2)
        == "https://www.rightmove.co.uk/house-prices/bs1.html?page=2"
    )


def test_typeahead_strips_punctuation():
    url = typeahead_url("SW1A 1AA")
    assert url.startswith("https://los.rightmove.co.uk/typeahead?query=")
    assert "SW1A%201AA" in url
