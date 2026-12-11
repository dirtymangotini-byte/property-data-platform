"""Floor-plan reading: square footage from metadata, prose and OCR.

Three sources, in order of trust:

1. Rightmove's own ``sizings`` field (``{"unit": "sqft", "minimumSize": 995}``),
   which agents supply and which arrives with the listing payload.
2. The listing description, which very often says "Total floor area
   approximately 92.4 sq m (995 sq ft)".
3. OCR of the floor-plan image itself, which is the fallback when an agent
   uploaded a plan but never typed the numbers.

OCR output is parsed by :func:`parse_size_text`, which is pure and unit-tested
independently of any OCR engine.  Two confidence signals keep the numbers
honest: an imperial value and a metric value must agree
(``1 sq m = 10.764 sq ft``), and where the plan also prints room dimensions,
their total should roughly corroborate the stated floor area.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .normalize import SQFT_PER_SQM, SQM_PER_SQFT

log = logging.getLogger(__name__)

_IMPERIAL = re.compile(
    r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?:sq\.?\s*(?:ft|feet|foot)\b|sqft\b|ft2\b|ft²|square\s+(?:feet|foot)\b)",
    re.I,
)
_METRIC = re.compile(
    r"(?P<value>\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(?:sq\.?\s*m(?:etres?|eters?)?\b|sqm\b|m2\b|m²|square\s+(?:metres?|meters?)\b)",
    re.I,
)
_DIMENSIONS = re.compile(
    r"(?P<a>\d+(?:\.\d+)?)\s*(?P<ua>mm|cm|m)?\s*[x×X]\s*"
    r"(?P<b>\d+(?:\.\d+)?)\s*(?P<ub>mm|cm|m)?",
)
_TOTAL_HINT = re.compile(
    r"(total\s+(?:floor\s+)?area|floor\s+area|gross\s+internal|internal\s+area|"
    r"total\s+approx|approx(?:imate)?\s+(?:floor\s+)?area)",
    re.I,
)
_ROOM_LABEL = re.compile(
    r"([A-Za-z][A-Za-z0-9 '/\-]{2,30}?)\s*[:\-]?\s*$"
)

UNIT_TOLERANCE = 0.14  # allowed spread between sq ft / sq m readings


@dataclass
class Measurement:
    sqft: float | None = None
    sqm: float | None = None
    method: str = "unknown"        # explicit_total | unit_conversion | room_sum
    confidence: float = 0.0
    source: str = "text"
    raw_text: str = ""
    rooms: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "sqft": self.sqft,
            "sqm": self.sqm,
            "method": self.method,
            "confidence": round(self.confidence, 3),
            "source": self.source,
            "rooms": self.rooms,
            "raw_text": self.raw_text[:4000],
        }


# ---------------------------------------------------------------------------
# text parsing (pure, no OCR)
# ---------------------------------------------------------------------------
def _to_sqm(value: float, unit: str | None) -> float:
    unit = (unit or "").lower()
    if unit == "mm":
        return value / 1000.0
    if unit == "cm":
        return value / 100.0
    if unit == "m":
        return value
    # No unit given: floor plans are either metres or millimetres.
    if value >= 100:
        return value / 1000.0
    return value


def extract_rooms(text: str) -> list[dict]:
    """Pull ``3.65m x 4.20m`` style room dimensions out of plan text."""
    rooms: list[dict] = []
    for match in _DIMENSIONS.finditer(text):
        try:
            width = _to_sqm(float(match.group("a")), match.group("ua"))
            length = _to_sqm(float(match.group("b")), match.group("ub"))
        except (TypeError, ValueError):
            continue
        if not (0.8 <= width <= 30 and 0.8 <= length <= 30):
            continue
        area = width * length
        if not (1.0 <= area <= 150):
            continue

        line_start = text.rfind("\n", 0, match.start()) + 1
        prefix = text[line_start : match.start()].strip(" :|-")
        label_match = _ROOM_LABEL.search(prefix)
        name = label_match.group(1).strip() if label_match else None
        if not name and line_start > 1:
            # Plans usually print the room name on the line above its size.
            previous_end = line_start - 1
            previous_start = text.rfind("\n", 0, previous_end) + 1
            previous = text[previous_start:previous_end].strip(" :|-")
            if (
                previous
                and len(previous) <= 30
                and len(previous.split()) <= 5
                and not any(character.isdigit() for character in previous)
            ):
                name = previous
        if name and len(name.split()) > 5:
            name = None

        rooms.append(
            {
                "name": name,
                "width_m": round(width, 2),
                "length_m": round(length, 2),
                "area_sqm": round(area, 2),
            }
        )
    return rooms


def parse_size_text(text: str, *, source: str = "text") -> Measurement | None:
    """Read a floor area out of free text.

    Handles "995 sq ft", "92.4 sq m", "Total floor area: 92.4 sq m (995 sq ft)"
    and plans that only print room dimensions.  Returns ``None`` when there is
    nothing area-like in the text.
    """
    if not text or not text.strip():
        return None
    collapsed = re.sub(r"[\u00a0\u2007\u202f]", " ", text)

    imperial = [
        float(match.group("value").replace(",", "")) for match in _IMPERIAL.finditer(collapsed)
    ]
    metric = [
        float(match.group("value").replace(",", "")) for match in _METRIC.finditer(collapsed)
    ]
    imperial = [value for value in imperial if 30 <= value <= 100_000]
    metric = [value for value in metric if 3 <= value <= 10_000]

    rooms = extract_rooms(collapsed)
    room_sum = sum(room["area_sqm"] for room in rooms) if len(rooms) >= 3 else None

    measurement = Measurement(source=source, raw_text=collapsed, rooms=rooms)
    sqft = max(imperial) if imperial else None
    sqm = max(metric) if metric else None

    if sqft is None and sqm is None:
        if not rooms:
            return None
        # Room dimensions are useful on their own, but summing two of them is
        # not a floor area, so a total is only derived from three or more.
        if len(rooms) < 3:
            measurement.method = "room_extents"
            measurement.confidence = 0.25
            return measurement
        measurement.method = "room_sum"
        measurement.sqm = round(room_sum, 1)
        measurement.sqft = round(room_sum * SQFT_PER_SQM)
        measurement.confidence = 0.45 + (0.08 if len(rooms) >= 5 else 0.0)
        return measurement

    measurement.method = "explicit_total"
    confidence = 0.62

    if sqft is not None and sqm is not None:
        ratio = sqft / sqm
        # 1 sq m == 10.764 sq ft; floor-plan text sometimes rounds hard.
        if abs(ratio - SQFT_PER_SQM) / SQFT_PER_SQM <= UNIT_TOLERANCE:
            confidence += 0.18
        else:
            confidence -= 0.18
            # Trust the imperial figure when the two disagree badly; Rightmove
            # agents quote sq ft far more often than sq m.
            sqm = round(sqft * SQM_PER_SQFT, 1)
    elif sqft is not None:
        sqm = round(sqft * SQM_PER_SQFT, 1)
        measurement.method = "unit_conversion"
    else:
        sqft = round(sqm * SQFT_PER_SQM)
        measurement.method = "unit_conversion"

    if _TOTAL_HINT.search(collapsed):
        confidence += 0.12

    if room_sum and sqm:
        ratio = room_sum / sqm
        # Room boxes overstate the total because they include wall depth.
        if 0.9 <= ratio <= 1.7:
            confidence += 0.14
        elif ratio > 2.2:
            confidence -= 0.1

    measurement.sqft = sqft
    measurement.sqm = sqm
    measurement.confidence = max(0.05, min(confidence, 0.98))
    return measurement


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------
class OcrUnavailable(RuntimeError):
    """No OCR engine is installed."""


_ENGINES: dict[str, object] = {}
# OCR engines hold native state; one call at a time keeps them safe when
# detail workers run concurrently.
_OCR_LOCK = threading.Lock()


def _prepared_image(path: Path):
    """Upscale and binarise a floor plan so small labels survive OCR."""
    from PIL import Image, ImageOps

    image = Image.open(path)
    if image.mode not in ("L", "RGB"):
        image = image.convert("RGB")
    image = ImageOps.exif_transpose(image)
    image = image.convert("L")

    width, height = image.size
    if width < 1600:
        factor = min(3.0, 1600 / max(width, 1))
        image = image.resize((int(width * factor), int(height * factor)), Image.LANCZOS)

    image = ImageOps.autocontrast(image, cutoff=1)
    # Floor plans are line art: a hard threshold removes anti-aliasing noise.
    threshold = 170
    image = image.point(lambda pixel: 255 if pixel > threshold else 0)
    return image


def _rapidocr_text(image) -> str:
    if "rapidocr" not in _ENGINES:
        from rapidocr_onnxruntime import RapidOCR  # heavy import, done once

        _ENGINES["rapidocr"] = RapidOCR()
    import numpy as np

    engine = _ENGINES["rapidocr"]
    with _OCR_LOCK:
        result, _ = engine(np.array(image))
    if not result:
        return ""
    # Each item is [box, text, score]
    return "\n".join(str(item[1]) for item in result if len(item) > 1)


def _tesseract_text(image) -> str:
    import pytesseract

    with _OCR_LOCK:
        return pytesseract.image_to_string(image, config="--psm 6")


def ocr_image(path: Path | str, settings: Settings) -> str:
    """Run OCR on one image and return the recognised text."""
    backend = settings.ocr_backend
    if backend == "none":
        raise OcrUnavailable("OCR disabled by configuration")

    image = _prepared_image(Path(path))
    errors: list[str] = []

    if backend in ("auto", "rapidocr"):
        try:
            return _rapidocr_text(image)
        except Exception as exc:  # missing libs, bad image, ...
            errors.append(f"rapidocr: {exc}")
            if backend == "rapidocr":
                raise OcrUnavailable(errors[-1]) from exc

    if backend in ("auto", "tesseract"):
        try:
            return _tesseract_text(image)
        except Exception as exc:
            errors.append(f"tesseract: {exc}")
            if backend == "tesseract":
                raise OcrUnavailable(errors[-1]) from exc

    raise OcrUnavailable(
        "no OCR engine available (" + "; ".join(errors) + "). Install one with "
        "`pip install rapidocr-onnxruntime opencv-python-headless` or install the "
        "tesseract binary, then re-run with --ocr."
    )


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------
def read_floorplan(
    path: Path | str,
    settings: Settings,
    *,
    source: str | None = None,
    cache=None,
) -> tuple[Measurement | None, str]:
    """OCR a floor plan and parse the result. Returns ``(measurement, text)``.

    ``cache`` is any object with ``ocr_text(digest, backend)`` and
    ``save_ocr_text(digest, backend, text)`` (the store provides both), so the
    same image is only OCRed once across crawls.  Parsing always runs afresh,
    so improvements to :func:`parse_size_text` apply to cached text.
    """
    path = Path(path)
    digest = None
    text = None
    if cache is not None:
        try:
            digest = hashlib.sha1(path.read_bytes()).hexdigest()
        except OSError as exc:
            log.debug("cannot hash floor plan %s: %s", path, exc)
        else:
            text = cache.ocr_text(digest, settings.ocr_backend)

    if text is None:
        try:
            text = ocr_image(path, settings)
        except OcrUnavailable:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            log.debug("OCR failed on %s: %s", path, exc)
            return None, ""
        if digest is not None:
            cache.save_ocr_text(digest, settings.ocr_backend, text)

    measurement = parse_size_text(text, source=source or str(path))
    return measurement, text


def _choose(record: dict, candidates: list[Measurement]) -> Measurement | None:
    """Pick the most trustworthy measurement, favouring explicit metadata."""
    existing = record.get("size_sqft")
    best = max(candidates, key=lambda item: item.confidence, default=None)
    if best is None:
        return None
    if existing:
        # Rightmove's own sizing field wins unless OCR disagrees strongly.
        if best.confidence < 0.8:
            return None
        delta = abs(best.sqft - existing) / existing if best.sqft else 1.0
        if delta <= 0.10:
            return None
    return best


def enrich_record(
    record: dict, settings: Settings, *, ocr: bool | None = None, cache=None
) -> dict:
    """Fill ``size_*`` fields on a listing record.

    Uses Rightmove's ``sizings`` first, then the description, then OCR of any
    downloaded floor plans.  Adds ``floorplan_measurements`` with one entry per
    plan so nothing is lost when several plans are published.

    ``ocr`` overrides ``settings.ocr_floorplans``, so a caller's explicit
    ``--no-ocr`` wins over the configuration.
    """
    if ocr is None:
        ocr = settings.ocr_floorplans

    measurements: list[dict] = []
    candidates: list[Measurement] = []

    if not record.get("size_sqft") and not record.get("size_sqm"):
        from_description = parse_size_text(record.get("description") or "", source="description")
        if from_description:
            candidates.append(from_description)

    floorplans = record.get("floorplans") or []
    if ocr:
        for plan in floorplans:
            path = plan.get("local_path")
            if not path:
                continue
            try:
                measurement, text = read_floorplan(
                    path, settings, source=plan.get("url"), cache=cache
                )
            except OcrUnavailable as exc:
                record.setdefault("warnings", []).append(str(exc))
                log.info("floor-plan OCR unavailable: %s", exc)
                break
            if measurement:
                candidates.append(measurement)
            measurements.append(
                {
                    "url": plan.get("url"),
                    "local_path": path,
                    "ocr_text": text[:4000],
                    **(measurement.to_dict() if measurement else {"sqft": None, "sqm": None}),
                }
            )

    if measurements:
        record["floorplan_measurements"] = measurements

    chosen = _choose(record, candidates)
    if chosen:
        record["size_sqft"] = chosen.sqft
        record["size_sqm"] = chosen.sqm
        record["size_source"] = chosen.source
        record["size_confidence"] = round(chosen.confidence, 3)
        record["size_method"] = chosen.method

    # Room sizes are useful even when the overall figure came from Rightmove's
    # sizings or the description: keep every room the plan revealed, best
    # source first, rather than only the rooms of the winning measurement.
    rooms: list[dict] = []
    for candidate in sorted(candidates, key=lambda item: item.confidence, reverse=True):
        for room in candidate.rooms:
            if room not in rooms:
                rooms.append(room)
    if rooms:
        record["floorplan_rooms"] = rooms

    return record
