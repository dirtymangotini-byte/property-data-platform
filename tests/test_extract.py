import json

import pytest

from rightmove.errors import ParseError
from rightmove.extract import (
    decode_indexed_payload,
    extract_ld_json,
    extract_next_data,
    extract_property_payload,
    extract_search_results,
)


def test_property_payload_is_extracted_from_page_model(read_fixture):
    payload = extract_property_payload(read_fixture("property_page.html"))
    assert payload["id"] == 12345678
    assert payload["bedrooms"] == 3
    assert payload["address"]["outcode"] == "BS1"


def test_property_payload_ignores_decoys(read_fixture):
    """The analytics block and __PAGE_MODEL_EXTRA must not be mistaken for data."""
    payload = extract_property_payload(read_fixture("property_page.html"))
    assert "analytics" not in payload
    assert payload["prices"]["primaryPrice"] == "Guide price £650,000"


def test_search_results_are_extracted(read_fixture):
    html = read_fixture("search_page.html")
    next_data = extract_next_data(html)
    assert next_data["props"]["pageProps"]["searchResults"]["resultCount"] == "1,234"

    results = extract_search_results(html)
    assert results["resultCount"] == "1,234"
    assert len(results["properties"]) == 2


def test_ld_json_blocks_are_read(read_fixture):
    blocks = extract_ld_json(read_fixture("property_page.html"))
    assert blocks and blocks[0]["@type"] == "Product"


def test_block_page_raises_parse_error():
    with pytest.raises(ParseError):
        extract_property_payload(
            "<html><body><h1>Pardon our interruption</h1></body></html>"
        )


def test_property_payload_found_inside_next_data():
    html = (
        '<script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(
            {
                "props": {
                    "pageProps": {
                        "propertyData": {
                            "id": 9,
                            "bedrooms": 2,
                            "prices": {"primaryPrice": "£1"},
                            "address": {"displayAddress": "X"},
                        }
                    }
                }
            }
        )
        + "</script>"
    )
    payload = extract_property_payload(html)
    assert payload["id"] == 9


def test_indexed_reader_payload_is_decoded():
    # The shape Jina returns for window.__PAGE_MODEL: one flat array where
    # every object maps keys to positions and integers are real values only
    # once dereferenced.
    flat = [
        {"propertyData": 1},
        {"id": 2, "prices": 3, "address": 4, "bedrooms": 5},
        "123",
        {"primaryPrice": 6},
        {"displayAddress": 7},
        2,
        "£250,000",
        "1 Test Street",
    ]

    decoded = decode_indexed_payload(flat)

    assert decoded["propertyData"]["id"] == "123"
    assert decoded["propertyData"]["bedrooms"] == 2
    assert decoded["propertyData"]["prices"]["primaryPrice"] == "£250,000"
    assert decoded["propertyData"]["address"]["displayAddress"] == "1 Test Street"


def test_encoded_page_model_from_a_reader_is_unwrapped():
    flat = [
        {"propertyData": 1},
        {"id": 2, "prices": 3, "address": 4},
        "123",
        {"primaryPrice": 5},
        {"displayAddress": 6},
        "£250,000",
        "1 Test Street",
    ]
    wrapper = json.dumps({"data": json.dumps(flat), "encoding": "on"})
    html = f"<script>window.__PAGE_MODEL = {wrapper};</script>"

    payload = extract_property_payload(html)

    assert payload["id"] == "123"
    assert payload["prices"]["primaryPrice"] == "£250,000"
    assert payload["address"]["displayAddress"] == "1 Test Street"
