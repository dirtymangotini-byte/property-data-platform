from __future__ import annotations

from pathlib import Path

import pytest

from rightmove.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def read_fixture():
    def read(name: str) -> str:
        return (FIXTURES / name).read_text("utf-8")

    return read


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    config = Settings(
        data_dir=tmp_path / "data",
        delay_min=0.0,
        delay_max=0.0,
        cache=False,
        ocr_floorplans=False,
    )
    config.ensure_dirs()
    return config
