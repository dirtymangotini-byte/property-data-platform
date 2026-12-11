"""The upsize criteria files must stay loadable and keep their intent.

These are data files for ``rightmove hunt``, so the tests check what a typo
would silently break: the file set, the search URLs, the price band and the
house types. They live in ``criteria/upsize/`` so the exact file list checked
by ``test_hmo_criteria.py`` is unchanged.
"""

from pathlib import Path

import pytest

from rightmove.criteria import load_criteria

UPSIZE_DIR = Path(__file__).resolve().parents[1] / "criteria" / "upsize"

EXPECTED_FILES = [
    "upsize-carshalton.yaml",
    "upsize-cheam.yaml",
    "upsize-epsom.yaml",
    "upsize-new-malden.yaml",
    "upsize-thames-ditton.yaml",
]

#: Outcodes used by the shortlist, so a wrong identifier is caught.
KNOWN_IDENTIFIERS = {
    "OUTCODE^2386",  # SM2, Cheam
    "OUTCODE^2387",  # SM3, North Cheam
    "OUTCODE^1301",  # KT3, New Malden
    "OUTCODE^2389",  # SM5, Carshalton
    "OUTCODE^1292",  # KT17, Epsom / Ewell
    "OUTCODE^1293",  # KT18, Epsom
    "OUTCODE^1305",  # KT7, Thames Ditton
    "OUTCODE^1285",  # KT10, Hinchley Wood / Esher
}

#: Radii Rightmove accepts. Anything else returns "we couldn't find the place".
ALLOWED_RADII = {0.25, 0.5, 1.0, 3.0, 5.0}

#: The ceiling the owner set, plus a small margin.
MAX_PRICE = 1_550_000


def _files():
    return sorted(UPSIZE_DIR.glob("*.yaml"))


def test_every_expected_file_is_present():
    assert UPSIZE_DIR.is_dir(), "the criteria/upsize/ directory is missing"
    names = sorted(path.name for path in _files())
    assert names == sorted(EXPECTED_FILES)


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_each_file_loads_with_the_normal_loader(path):
    criteria = load_criteria(path)
    assert criteria, f"{path.name} has no searches"
    names = [criterion.name for criterion in criteria]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_each_search_is_a_usable_buy_url(path):
    for criterion in load_criteria(path):
        assert criterion.url, f"{criterion.name} should pin a Rightmove URL"
        assert criterion.channel == "buy"
        query = criterion.query_from_url()
        assert query.location_identifier in KNOWN_IDENTIFIERS, (
            f"{criterion.name} points at {query.location_identifier}"
        )
        assert query.min_bedrooms and query.min_bedrooms >= 4
        assert query.property_types == "detached,semi-detached"
        assert query.radius in ALLOWED_RADII


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_the_budget_ceiling_holds_for_every_search(path):
    for criterion in load_criteria(path):
        assert criterion.max_price == MAX_PRICE, (
            f"{criterion.name} must cap the search at the £1.5m ceiling"
        )
        assert criterion.min_price is not None
        assert 0 < criterion.min_price < criterion.max_price


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_the_house_types_hold_locally_too(path):
    for criterion in load_criteria(path):
        assert sorted(criterion.property_types) == ["detached", "semi"]
        # Bedrooms stay a Rightmove filter: a local rule would drop listings
        # whose bedroom count is not stated.
        assert criterion.min_bedrooms is None


def test_a_five_bed_detached_house_matches_and_a_flat_does_not():
    criterion = load_criteria(UPSIZE_DIR / "upsize-cheam.yaml")[0]

    house = {
        "listing_id": "1",
        "price": "£1,395,000",
        "price_amount": 1_395_000,
        "bedrooms": 5,
        "property_type": "Detached",
        "display_address": "Burdon Lane, Cheam, SM2",
        "title": "Five bedroom detached house",
        "description": "A 1930s detached house with a garden, garage and driveway.",
        "key_features": ["South facing garden", "Garage", "Driveway"],
        "is_active": 1,
    }
    assert criterion.matches(house)

    assert (
        criterion.rejection(dict(house, property_type="Flat"))
        == "property type does not match"
    )
    assert (
        criterion.rejection(dict(house, price_amount=1_750_000))
        == "above the maximum price"
    )
    assert (
        criterion.rejection(dict(house, description="Retirement home, over 55"))
        == "contains excluded keyword 'retirement'"
    )
