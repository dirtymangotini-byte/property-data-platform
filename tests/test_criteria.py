import pytest

from rightmove.criteria import (
    CriteriaError,
    Criterion,
    load_criteria,
    property_types_filter,
)
from rightmove.search import SearchQuery


def _record(**overrides):
    base = {
        "listing_id": "1",
        "price": "£300,000",
        "price_amount": 300000,
        "bedrooms": 2,
        "bathrooms": 1,
        "property_type": "Flat",
        "display_address": "12 Example Street, Bristol",
        "title": "A two bedroom flat",
        "description": "A light flat with a private balcony.",
        "key_features": ["Private balcony", "Lift access"],
        "status": "available",
        "is_active": 1,
    }
    base.update(overrides)
    return base


def test_price_bedrooms_and_type_must_all_agree():
    criterion = Criterion(
        name="Bristol flats",
        location="Bristol",
        min_price=200_000,
        max_price=400_000,
        min_bedrooms=2,
        property_types=["flat"],
    )

    assert criterion.matches(_record())
    assert criterion.rejection(_record(price_amount=450_000)) == "above the maximum price"
    assert criterion.rejection(_record(price_amount=150_000)) == "below the minimum price"
    assert criterion.rejection(_record(bedrooms=1)) == "too few bedrooms"
    assert criterion.rejection(_record(property_type="Terraced")) == "property type does not match"


def test_price_unknown_never_satisfies_a_bound():
    criterion = Criterion(name="x", location="Bristol", max_price=400_000)
    assert criterion.rejection(_record(price_amount=None, price="POA")) == "price unknown"


def test_must_have_and_excluded_keywords():
    criterion = Criterion(
        name="x",
        location="Bristol",
        must_have_keywords=["balcony"],
        exclude_keywords=["shared ownership", "retirement"],
    )

    assert criterion.matches(_record())
    assert criterion.rejection(
        _record(description="A light flat.", key_features=["Lift access"])
    ) == ("missing must-have keyword 'balcony'" )
    assert criterion.rejection(_record(description="Shared ownership flat.")) == (
        "contains excluded keyword 'shared ownership'"
    )
    # A keyword can be in the description, title, address or features.
    criterion = Criterion(name="x", location="Bristol", must_have_keywords=["example street"])
    assert criterion.matches(_record())


def test_inactive_listings_are_never_reported():
    criterion = Criterion(name="x", location="Bristol")
    assert criterion.rejection(_record(is_active=0)) == "no longer active"


@pytest.mark.parametrize(
    "wanted, record_type, expected",
    [
        ("flat", "Flat", True),
        ("apartment", "Ground Floor Apartment", True),
        ("flat", "Studio", True),
        ("flat", "Terraced", False),
        ("terraced", "Terraced House", True),
        ("semi", "Semi-Detached", True),
        ("detached", "Detached", True),
        ("detached", "Semi-Detached", False),
    ],
)
def test_property_type_words(wanted, record_type, expected):
    criterion = Criterion(name="x", location="Bristol", property_types=[wanted])
    assert criterion.matches(_record(property_type=record_type)) is expected


def test_property_types_become_rightmove_values():
    assert property_types_filter(["flat", "terraced"]) == "flat,terraced"
    # Old single-letter codes in bookmarked URLs are still understood.
    assert property_types_filter(["f"]) == "flat"
    assert property_types_filter([]) is None


def test_yaml_criteria_load_and_url_is_parsed(tmp_path):
    path = tmp_path / "search_criteria.yaml"
    path.write_text(
        """
searches:
  - name: Bristol flats
    location: Bristol
    max_price: 325000
    min_bedrooms: 2
    property_types: [flat]
    must_have_keywords: balcony, garden
    exclude_keywords:
      - shared ownership
  - name: Bristol rentals
    url: >-
      https://www.rightmove.co.uk/property-to-rent/find.html
      ?locationIdentifier=REGION%5E219&minPrice=1200&maxPrice=1600
      &minBedrooms=2&propertyTypes=f
    max_price: 1500
""",
        encoding="utf-8",
    )

    criteria = load_criteria(path)
    assert [criterion.name for criterion in criteria] == [
        "Bristol flats",
        "Bristol rentals",
    ]

    flats = criteria[0]
    assert flats.min_price is None
    assert flats.property_types == ["flat"]
    assert flats.must_have_keywords == ["balcony", "garden"]
    assert flats.exclude_keywords == ["shared ownership"]
    assert flats.filters()["property_types"] == "flat"

    rentals = criteria[1]
    assert rentals.channel == "rent"
    query = rentals.query_from_url()
    assert query.location_identifier == "REGION^219"
    assert query.min_price == 1200
    assert query.max_price == 1600
    assert query.min_bedrooms == 2
    assert query.property_types == "flat"
    # The YAML's explicit max_price wins over the URL's.
    assert rentals.apply_to(query).max_price == 1500


def test_unknown_keys_and_missing_location_fail_loudly(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text(
        "searches:\n  - name: x\n    location: Bristol\n    min_bedroms: 2\n",
        encoding="utf-8",
    )
    with pytest.raises(CriteriaError, match="unknown key"):
        load_criteria(path)

    path.write_text("searches:\n  - name: x\n", encoding="utf-8")
    with pytest.raises(CriteriaError, match="needs a location or a url"):
        load_criteria(path)


def test_empty_file_is_an_error(tmp_path):
    path = tmp_path / "empty.yaml"
    path.write_text("# nothing here\n", encoding="utf-8")
    with pytest.raises(CriteriaError):
        load_criteria(path)


def test_search_url_uses_full_property_types():
    criterion = Criterion(
        name="Bristol flats", location="Bristol", property_types=["flat"]
    )
    query = SearchQuery(
        location_identifier="REGION^219",
        **{k: v for k, v in criterion.filters().items() if v is not None},
    )

    assert "propertyTypes=flat" in query.url()
    assert "propertyTypes=f&" not in query.url()
