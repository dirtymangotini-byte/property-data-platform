import pytest

from rightmove.extract import extract_property_payload
from rightmove.normalize import (
    derive_status,
    normalise_size,
    normalize_property,
    normalize_search_card,
    parse_price,
    property_key,
    strip_html,
)


@pytest.fixture
def record(read_fixture):
    payload = extract_property_payload(read_fixture("property_page.html"))
    return normalize_property(payload)


def test_price_is_split_into_amount_and_qualifier(record):
    assert record["price"] == "Guide price £650,000"
    assert record["price_amount"] == 650000
    assert record["price_qualifier"] == "guide price"
    assert record["price_per_sqft"] == 653


def test_location_fields(record):
    assert record["postcode"] == "BS1 4AA"
    assert record["outcode"] == "BS1"
    assert record["incode"] == "4AA"
    assert record["latitude"] == pytest.approx(51.4501)
    assert record["longitude"] == pytest.approx(-2.5879)


def test_core_facts(record):
    assert record["bedrooms"] == 3
    assert record["bathrooms"] == 2
    assert record["property_type"] == "Terraced"
    assert record["tenure"] == "freehold"
    assert record["status"] == "available"
    assert record["channel"] == "buy"


def test_size_comes_from_sizings_and_is_converted(record):
    assert record["size_sqft"] == 995
    assert record["size_sqm"] == pytest.approx(92.4, abs=0.2)
    assert record["size_source"] == "rightmove_sizings"


def test_description_html_is_stripped(record):
    assert "<p>" not in record["description"]
    assert "Total floor area approximately 92.4 sq m" in record["description"]


def test_images_use_full_resolution_urls(record):
    assert len(record["images"]) == 2
    assert record["images"][0]["url"].endswith("IMG_00_0000.jpeg")
    assert record["images"][0]["caption"] == "Front"


def test_agent_and_station_and_epc(record):
    assert record["agent_company"] == "Acme Estates"
    assert record["agent_phone"] == "0117 123 4567"
    assert record["nearest_stations"][0]["name"] == "Bristol Temple Meads"
    assert record["nearest_stations"][0]["distance"] == pytest.approx(0.8)
    assert record["epc_current"] == "D"
    assert record["council_tax_band"] == "C"


def test_history_is_sorted_and_deduplicated(record):
    dates = [entry["date"] for entry in record["history"]]
    assert dates == sorted(dates)
    assert len(record["history"]) == 2
    assert record["history"][0]["price_amount"] == 560000


def test_first_visible_date(record):
    assert record["first_visible_date"] == "2026-01-15"


def test_key_features(record):
    assert "South-facing garden" in record["key_features"]


@pytest.mark.parametrize(
    "text,amount,qualifier,period",
    [
        ("£450,000", 450000, None, None),
        ("Guide price £450,000", 450000, "guide price", None),
        ("Offers in excess of £300,000", 300000, "offers in excess of", None),
        ("£1,250 pcm", 1250, None, "month"),
        ("£395 per week", 395, None, "week"),
        ("POA", None, "poa", None),
        ("Price on application", None, "price on application", None),
    ],
)
def test_parse_price(text, amount, qualifier, period):
    parsed = parse_price(text)
    assert parsed["amount"] == amount
    assert parsed["qualifier"] == qualifier
    assert parsed["period"] == period


def test_parse_price_from_dict_and_number():
    assert parse_price({"amount": 250000, "currencyCode": "GBP"})["amount"] == 250000
    assert parse_price(199995)["display"] == "£199,995"


@pytest.mark.parametrize(
    "tags,status,expected",
    [
        ([], {"published": True}, "available"),
        (["SOLD_STC"], {}, "sold_stc"),
        (["UNDER_OFFER"], {}, "under_offer"),
        ([], {"archived": True}, "archived"),
        ([], {"underOffer": True}, "under_offer"),
        ([], {"published": False}, "unpublished"),
    ],
)
def test_derive_status(tags, status, expected):
    assert derive_status(status, tags) == expected


def test_normalise_size_metric_only():
    size = normalise_size([{"unit": "sqm", "minimumSize": 100}])
    assert size["sqm"] == 100
    assert size["sqft"] == pytest.approx(1076, abs=2)


def test_normalise_size_missing():
    assert normalise_size(None)["sqft"] is None


def test_strip_html():
    assert strip_html("<p>One</p><p>Two</p>") == "One\nTwo"
    assert strip_html(None) is None


def test_search_card_normalisation(read_fixture):
    from rightmove.extract import extract_search_results

    results = extract_search_results(read_fixture("search_page.html"))
    card = normalize_search_card(results["properties"][1], channel="rent")

    assert card["listing_id"] == "33334444"
    assert card["price_amount"] == 1250
    assert card["price_period"] == "month"
    assert card["bedrooms"] == 2
    assert card["url"].endswith("/properties/33334444")
    assert card["image_url"].endswith("IMG_00_0000.jpeg")
    assert card["latitude"] == pytest.approx(51.4499)


def test_property_key_normalises_case_punctuation_and_postcode():
    assert (
        property_key("12 Example Street, Bristol, BS1 4AA", "BS1 4AA")
        == "12 example street bristol|bs14aa"
    )
    assert property_key("12 Example Street, Bristol, BS1 4AA") == (
        "12 example street bristol bs1 4aa"
    )
    assert property_key("Flat 2, 12 Example St.", "bs1 4aa") == (
        "flat 2 12 example st|bs14aa"
    )
    assert property_key(None, "BS1 4AA") is None


def test_normalize_property_requires_an_id():
    with pytest.raises(ValueError):
        normalize_property({"prices": {"primaryPrice": "£1"}})
