"""The shipped flip-search criteria files must load and stay runnable.

They are data, not code, but a typo in one would only show up as an empty or
failed search in a real hunt. These checks keep the two files honest: every
entry uses keys the loader accepts, every property type maps to a Rightmove
value, and the two areas stay covered.
"""

from pathlib import Path

import pytest

from rightmove.criteria import PROPERTY_TYPE_CODES, load_criteria

ROOT = Path(__file__).resolve().parents[1]

LONDON = ROOT / "search_criteria_flip_london.yaml"
SOUTHEND = ROOT / "search_criteria_flip_southend.yaml"


@pytest.fixture(params=[LONDON, SOUTHEND], ids=["london", "southend"])
def criteria_file(request):
    assert request.param.exists(), f"{request.param.name} is missing"
    return request.param


def test_every_search_loads_and_is_a_buy_search(criteria_file):
    criteria = load_criteria(criteria_file)
    assert criteria, "file has no searches"

    for criterion in criteria:
        assert criterion.channel == "buy"
        assert criterion.location, f"{criterion.name} has no location"
        assert criterion.details is True
        # The keyword match is the real filter, so every search needs one.
        assert criterion.must_have_keywords, f"{criterion.name} filters nothing"
        assert criterion.max_pages, f"{criterion.name} has no page cap"


def test_price_bands_and_bedrooms_are_sane(criteria_file):
    for criterion in load_criteria(criteria_file):
        assert criterion.min_price is not None and criterion.max_price is not None
        assert 50_000 <= criterion.min_price < criterion.max_price
        assert criterion.min_bedrooms is not None and criterion.max_bedrooms is not None
        assert 1 <= criterion.min_bedrooms <= criterion.max_bedrooms <= 5


def test_property_types_are_values_rightmove_understands(criteria_file):
    for criterion in load_criteria(criteria_file):
        assert criterion.property_types, f"{criterion.name} has no property types"
        for wanted in criterion.property_types:
            assert wanted in PROPERTY_TYPE_CODES, f"{wanted} is not a known type"


def test_every_search_excludes_shared_ownership(criteria_file):
    for criterion in load_criteria(criteria_file):
        assert "shared ownership" in criterion.exclude_keywords


def test_the_london_file_covers_sm4_and_the_signal_phrases():
    by_location = {c.location: c for c in load_criteria(LONDON)}
    assert "SM4" in by_location

    keywords = {word for c in load_criteria(LONDON) for word in c.must_have_keywords}
    assert {"modernisation", "updating", "probate", "auction"} <= keywords


def test_the_southend_file_covers_every_southend_outcode():
    criteria = load_criteria(SOUTHEND)
    locations = {c.location for c in criteria}
    assert {"SS0", "SS1", "SS2", "SS3"} <= locations

    keywords = {word for c in criteria for word in c.must_have_keywords}
    assert {"modernisation", "updating", "auction"} <= keywords


def test_searches_build_a_rightmove_query_without_a_url(criteria_file):
    for criterion in load_criteria(criteria_file):
        filters = {k: v for k, v in criterion.filters().items() if v is not None}
        assert filters["min_price"] == criterion.min_price
        assert filters["max_price"] == criterion.max_price
        assert filters["property_types"]
