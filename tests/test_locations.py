from __future__ import annotations

from rightmove.locations import parse_typeahead_text


def test_json_typeahead_is_unchanged():
    text = (
        '{"matches":[{"id":"219","type":"REGION","displayName":"Bristol",'
        '"postcode":null,"country":"England"}]}'
    )

    locations = parse_typeahead_text(text)

    assert [location.identifier for location in locations] == ["REGION^219"]
    assert locations[0].display_name == "Bristol"
    assert locations[0].country == "England"


def test_reader_xml_typeahead_is_parsed():
    # What r.jina.ai returns for the typeahead endpoint with
    # x-return-format: html: the JSON DTO rendered as XML.
    text = """<typeaheaddto><head></head><body></body><matches><matches>
    <id>219</id><type>REGION</type><displayname>Bristol</displayname>
    <highlighting>&lt;span&gt;Bristol&lt;/span&gt;</highlighting>
    </matches><matches><id>20140</id><type>REGION</type>
    <displayname>Portishead, Bristol</displayname></matches></matches>
    </typeaheaddto>"""

    locations = parse_typeahead_text(text)

    assert [location.identifier for location in locations] == [
        "REGION^219",
        "REGION^20140",
    ]
    assert locations[0].display_name == "Bristol"
    assert locations[1].display_name == "Portishead, Bristol"


def test_malformed_xml_typeahead_still_finds_matches():
    text = (
        "<TypeaheadDTO><matches><matches><id>219</id><type>REGION</type>"
        "<displayName>Bristol</displayName></matches><matches>"
        "<id>6574</id><type>REGION</type><displayName>Clifton</displayName>"
        "</matches></matches></TypeaheadDTO><broken"
    )

    locations = parse_typeahead_text(text)

    assert [location.identifier for location in locations] == [
        "REGION^219",
        "REGION^6574",
    ]


def test_legacy_typeahead_still_parses():
    locations = parse_typeahead_text("REGION^219^Bristol\nOUTCODE^2118^BS1")

    assert [location.identifier for location in locations] == [
        "REGION^219",
        "OUTCODE^2118",
    ]


def test_empty_typeahead_is_empty():
    assert parse_typeahead_text("") == []
