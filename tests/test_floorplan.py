from __future__ import annotations

import importlib.util
import shutil

import pytest

from rightmove.floorplan import enrich_record, extract_rooms, parse_size_text, read_floorplan


def test_explicit_total_with_both_units():
    measurement = parse_size_text("Total floor area: 92.4 sq m (995 sq ft)")
    assert measurement is not None
    assert measurement.sqft == pytest.approx(995, abs=1)
    assert measurement.sqm == pytest.approx(92.4, abs=0.1)
    assert measurement.method == "explicit_total"
    assert measurement.confidence > 0.85


def test_imperial_only_is_converted():
    measurement = parse_size_text("Approximate floor area 1100 sq ft")
    assert measurement.sqft == pytest.approx(1100, abs=1)
    assert measurement.sqm == pytest.approx(102.2, abs=0.5)
    assert measurement.method in {"unit_conversion", "explicit_total"}


def test_metric_only_is_converted():
    measurement = parse_size_text("Floor area 85 m²")
    assert measurement.sqm == pytest.approx(85, abs=0.1)
    assert measurement.sqft == pytest.approx(915, abs=3)


def test_conflicting_units_lower_confidence_and_prefer_sq_ft():
    measurement = parse_size_text("100 sq m (800 sq ft)")
    assert measurement is not None
    assert measurement.sqft == pytest.approx(800, abs=1)
    # 800 sq ft is 74.3 sq m; the bogus 100 sq m must not win.
    assert measurement.sqm == pytest.approx(74.3, abs=0.5)
    assert measurement.confidence < 0.6


def test_room_dimensions_are_summed():
    plan = """
    Bedroom 1
    3.65m x 4.20m
    Bedroom 2
    3.10m x 3.20m
    Living room
    5.20m x 4.00m
    """
    rooms = extract_rooms(plan)
    assert len(rooms) == 3
    assert rooms[0]["area_sqm"] == pytest.approx(15.33, abs=0.02)

    measurement = parse_size_text(plan)
    assert measurement is not None
    assert measurement.method == "room_sum"
    assert measurement.sqm == pytest.approx(46.05, abs=0.2)
    assert measurement.sqft == pytest.approx(495, abs=5)


def test_room_name_can_be_on_the_line_above_its_dimensions():
    rooms = extract_rooms("Living room\n4.60m x 4.00m\nKitchen\n3.00m x 3.03m")
    assert [room["name"] for room in rooms] == ["Living room", "Kitchen"]


def test_millimetre_dimensions_are_understood():
    rooms = extract_rooms("Bedroom 3650 x 4200")
    assert len(rooms) == 1
    assert rooms[0]["area_sqm"] == pytest.approx(15.33, abs=0.02)


def test_text_without_numbers_returns_none():
    assert parse_size_text("No measurements on this plan") is None
    assert parse_size_text("") is None


def test_implausible_areas_are_ignored():
    # A "12 sq ft" reading is a cupboard, not a flat.
    assert parse_size_text("12 sq ft") is None


# ---------------------------------------------------------------------------
# real OCR round trip
# ---------------------------------------------------------------------------
def _ocr_engine_available() -> bool:
    # Installed is not the same as usable: rapidocr needs cv2's native
    # libraries, so try the import rather than only looking for the module.
    if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        try:
            importlib.import_module("rapidocr_onnxruntime")
        except Exception:
            pass
        else:
            return True
    return shutil.which("tesseract") is not None


def _render_plan(path, lines):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("L", (1500, 620), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 58)
    except OSError:  # pragma: no cover - font always present on CI images
        font = ImageFont.load_default()

    offset = 50
    for line in lines:
        draw.text((60, offset), line, fill="black", font=font)
        offset += 110
    image.save(path)


@pytest.mark.skipif(not _ocr_engine_available(), reason="no OCR engine installed")
def test_ocr_reads_a_floor_area_from_an_image(tmp_path, settings):
    plan = tmp_path / "floorplan.png"
    _render_plan(plan, ["Total floor area", "92.4 sq m", "(995 sq ft)"])

    measurement, text = read_floorplan(plan, settings)

    assert text, "OCR returned no text at all"
    assert measurement is not None, f"OCR text was {text!r}"
    assert measurement.sqft == pytest.approx(995, abs=15)
    assert measurement.sqm == pytest.approx(92.4, abs=1.5)


@pytest.mark.skipif(not _ocr_engine_available(), reason="no OCR engine installed")
def test_ocr_recovers_room_dimensions(tmp_path, settings):
    plan = tmp_path / "rooms.png"
    _render_plan(
        plan,
        [
            "Bedroom 1",
            "3.65m x 4.20m",
            "Bedroom 2",
            "3.10m x 3.20m",
            "Living room",
            "5.20m x 4.00m",
        ],
    )

    measurement, text = read_floorplan(plan, settings)

    assert measurement is not None, f"OCR text was {text!r}"
    assert len(measurement.rooms) >= 3, f"rooms parsed from OCR text {text!r}"
    assert measurement.method == "room_sum"
    assert measurement.sqm is not None and measurement.sqm > 40


def test_ocr_text_is_cached_by_image_content(tmp_path, settings, monkeypatch):
    import rightmove.floorplan as floorplan
    from rightmove.store import Store

    plan = tmp_path / "plan.png"
    plan.write_bytes(b"pretend floor plan bytes")
    calls: list[str] = []
    monkeypatch.setattr(
        floorplan,
        "ocr_image",
        lambda path, _settings: calls.append(str(path))
        or "Total floor area 92.4 sq m (995 sq ft)",
    )
    settings.ocr_floorplans = True
    store = Store(settings.db)
    try:
        for _ in range(2):
            record = {
                "listing_id": "1",
                "floorplans": [{"url": "https://media/x/plan.png", "local_path": str(plan)}],
            }
            enrich_record(record, settings, cache=store)
            assert record["size_sqft"] == pytest.approx(995, abs=1)
    finally:
        store.close()

    assert len(calls) == 1, "the second run should read the cached OCR text"


def test_room_sizes_survive_when_the_total_comes_from_the_description(
    tmp_path, settings, monkeypatch
):
    import rightmove.floorplan as floorplan

    plan = tmp_path / "plan.png"
    plan.write_bytes(b"pretend floor plan bytes")
    settings.ocr_floorplans = True
    monkeypatch.setattr(
        floorplan,
        "ocr_image",
        lambda *_args: (
            "Living room\n4.60m x 4.00m\nKitchen\n3.00m x 3.03m\n"
            "Bedroom\n3.50m x 3.40m"
        ),
    )
    record = {
        "listing_id": "1",
        "description": "Total floor area approximately 92.4 sq m (995 sq ft).",
        "floorplans": [{"url": "https://media/x/plan.png", "local_path": str(plan)}],
    }

    enrich_record(record, settings)

    assert record["size_sqm"] == pytest.approx(92.4, abs=0.1)
    assert len(record["floorplan_rooms"]) == 3
    living = record["floorplan_rooms"][0]
    assert living["name"] == "Living room"
    assert living["area_sqm"] == pytest.approx(18.4, abs=0.05)


def test_two_rooms_are_kept_without_inventing_a_total():
    measurement = parse_size_text("Bedroom 1\n3.65m x 4.20m\nLiving room\n5.20m x 4.00m")
    assert measurement is not None
    assert measurement.method == "room_extents"
    assert len(measurement.rooms) == 2
    assert measurement.sqft is None and measurement.sqm is None
