"""The HMO criteria files must stay loadable and keep their intent.

These are data files for ``rightmove hunt``, so the tests check the things a
typo would silently break: the format, the search URLs, the sort that makes
keyword ranking work, and the keyword rules that decide what gets reported.
"""

from pathlib import Path

import pytest

from rightmove.criteria import Criterion, CriteriaError, load_criteria

HMO_DIR = Path(__file__).resolve().parents[1] / "criteria"

EXPECTED_FILES = [
    "hmo-merton-existing.yaml",
    "hmo-merton-conversion.yaml",
    "hmo-south-london-existing.yaml",
    "hmo-south-london-conversion.yaml",
    "hmo-southend-existing.yaml",
    "hmo-southend-hospital.yaml",
]

#: Outcodes that are not in the file names, so a typo would go unnoticed.
KNOWN_IDENTIFIERS = {
    "OUTCODE^2388",  # SM4, Morden
    "OUTCODE^2505",  # SW19, South Wimbledon / Wimbledon
    "OUTCODE^526",  # CR4, Colliers Wood / Mitcham
    "OUTCODE^2503",  # SW17, Tooting Broadway
    "OUTCODE^2498",  # SW12, Balham
    "OUTCODE^2309",  # SE1, Elephant & Castle
    "OUTCODE^2456",  # SS0, Westcliff
    "OUTCODE^2457",  # SS1, Southend Central
    "REGION^1232",  # Southend-on-Sea
    "REGION^61414",  # Merton (London Borough)
    "REGION^75923",  # Prittlewell
}


def _files():
    return sorted(HMO_DIR.glob("*.yaml"))


def test_every_expected_file_is_present():
    assert HMO_DIR.is_dir(), "the criteria/ directory is missing"
    names = sorted(path.name for path in _files())
    assert names == sorted(EXPECTED_FILES)


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_each_file_loads_with_the_normal_loader(path):
    criteria = load_criteria(path)
    assert criteria, f"{path.name} has no searches"
    names = [criterion.name for criterion in criteria]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_each_search_is_a_usable_rightmove_url(path):
    for criterion in load_criteria(path):
        assert criterion.url, f"{criterion.name} should pin a Rightmove URL"
        assert criterion.channel == "buy"
        query = criterion.query_from_url()
        assert query.location_identifier in KNOWN_IDENTIFIERS, (
            f"{criterion.name} points at {query.location_identifier}"
        )
        assert query.min_bedrooms and query.min_bedrooms >= 4
        # "terraced" is Rightmove's bucket for terraced and town houses; the
        # URL filter must stay on houses so flats do not flood the results.
        assert query.property_types == "terraced,semi-detached,detached"
        assert query.max_price is None, "no budget was given, so do not cap it"
        # A URL's sort must survive the rebuild, or keyword ranking is lost.
        assert "sortType=" in criterion.apply_to(query).url()


@pytest.mark.parametrize("path", _files(), ids=lambda path: path.name)
def test_no_search_filters_on_bedrooms_locally(path):
    """Bedrooms are filtered by Rightmove; a local rule would drop unknowns."""
    for criterion in load_criteria(path):
        assert criterion.min_bedrooms is None
        assert criterion.max_bedrooms is None


def test_existing_hmo_searches_require_the_word_hmo():
    existing = [path for path in _files() if "existing" in path.name]
    assert existing
    for path in existing:
        for criterion in load_criteria(path):
            joined = " ".join(criterion.must_have_keywords).lower()
            assert "hmo" in joined or "multiple occupation" in joined, (
                f"{criterion.name} would report ordinary family houses"
            )


def test_existing_hmo_searches_keep_the_keyword_ranking():
    """keywords=hmo only ranks with sortType=18, and the hunt must keep it.

    Regression: the loader used to rebuild every URL as newest-first, which
    pushed HMO listings down the page and could put them past ``max_pages``.
    """
    for path in _files():
        if "existing" not in path.name:
            continue
        for criterion in load_criteria(path):
            query = criterion.query_from_url()
            assert query.sort_type == 18, f"{criterion.name} lost its sort"
            assert "sortType=18" in criterion.apply_to(query).url()
            assert "keywords=" in query.url()


def test_conversion_searches_do_not_require_a_keyword():
    conversion = [
        path
        for path in _files()
        if "conversion" in path.name or "hospital" in path.name
    ]
    assert conversion
    for path in conversion:
        for criterion in load_criteria(path):
            assert criterion.must_have_keywords == [], (
                f"{criterion.name} would miss unconverted houses"
            )


def test_a_search_url_keeps_its_sort_when_it_is_rebuilt():
    # Rightmove's keyword ranking only works with the keyword-match sort.
    # The rebuilt URL must not silently fall back to "newest first".
    criterion = Criterion(
        name="x",
        url=(
            "https://www.rightmove.co.uk/property-for-sale/find.html"
            "?locationIdentifier=OUTCODE%5E2388&keywords=hmo&sortType=18"
        ),
    )
    query = criterion.query_from_url()
    assert query.sort_type == 18
    assert "sortType=18" in query.url()
    assert "keywords=hmo" in query.url()

    # No sort in the URL keeps the existing default.
    plain = Criterion(
        name="y",
        url="https://www.rightmove.co.uk/property-for-sale/find.html?locationIdentifier=OUTCODE%5E2388",
    )
    assert plain.query_from_url().sort_type is None
    assert "sortType=6" in plain.query_from_url().url()


def test_sort_type_can_be_set_in_the_yaml(tmp_path):
    path = tmp_path / "sort.yaml"
    path.write_text(
        """
searches:
  - name: Morden HMO
    url: https://www.rightmove.co.uk/property-for-sale/find.html?locationIdentifier=OUTCODE%5E2388&sortType=6&keywords=hmo
    sort_type: 18
""",
        encoding="utf-8",
    )
    criterion = load_criteria(path)[0]
    query = criterion.apply_to(criterion.query_from_url())
    assert query.sort_type == 18


def test_the_hmo_keyword_filter_matches_a_real_listing():
    """A licensed HMO is reported; the same house without the words is not."""
    path = HMO_DIR / "hmo-merton-existing.yaml"
    criterion = load_criteria(path)[0]

    record = {
        "listing_id": "1",
        "price": "£775,000",
        "price_amount": 775_000,
        "bedrooms": 5,
        "property_type": "Semi-Detached",
        "display_address": "Johns Lane, Morden, SM4",
        "title": "Five bedroom house",
        "description": "Currently let as an HMO with an HMO licence and five "
        "tenants in place.",
        "key_features": ["HMO licence", "Five lettable rooms"],
        "is_active": 1,
    }
    assert criterion.matches(record)

    family_home = dict(
        record,
        description="A well presented family home with a large garden.",
        key_features=["South facing garden"],
    )
    assert criterion.rejection(family_home) == "missing must-have keyword 'hmo'"

    assert criterion.rejection(dict(record, is_active=0)) == "no longer active"
    assert criterion.rejection(
        dict(record, description="HMO investment, shared ownership available")
    ) == "contains excluded keyword 'shared ownership'"


def test_a_broken_hmo_search_still_fails_loudly(tmp_path):
    path = tmp_path / "broken.yaml"
    path.write_text(
        "searches:\n  - name: x\n    url: https://www.rightmove.co.uk/property-for-sale/find.html\n",
        encoding="utf-8",
    )
    with pytest.raises(CriteriaError, match="locationIdentifier"):
        load_criteria(path)[0].query_from_url()
