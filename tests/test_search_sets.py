"""All three saved-search sets must load together and stay in the runner.

The HMO, flip and upsize streams each ship their own criteria files and their
own tests. Nothing checked that the three sets work side by side in one repo, or
that ``hunt-all.sh`` keeps covering every file. A new criteria file that nobody
runs, or a renamed one, is a silent gap, so these tests close it.
"""

from pathlib import Path

import pytest

from rightmove.criteria import load_criteria

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "hunt-all.sh"


def _criteria_files():
    """Every shipped search file except the example in ``search_criteria.yaml``."""
    files = sorted((ROOT / "criteria").glob("*.yaml"))
    files += sorted((ROOT / "criteria" / "upsize").glob("*.yaml"))
    files += sorted(ROOT.glob("search_criteria_flip_*.yaml"))
    return files


def _relative(path):
    return path.relative_to(ROOT).as_posix()


def test_the_three_sets_are_all_present():
    files = {_relative(path) for path in _criteria_files()}
    assert {path for path in files if path.startswith("criteria/upsize/")} == {
        "criteria/upsize/upsize-carshalton.yaml",
        "criteria/upsize/upsize-cheam.yaml",
        "criteria/upsize/upsize-epsom.yaml",
        "criteria/upsize/upsize-new-malden.yaml",
        "criteria/upsize/upsize-thames-ditton.yaml",
    }
    assert "search_criteria_flip_london.yaml" in files
    assert "search_criteria_flip_southend.yaml" in files
    assert len([path for path in files if path.startswith("criteria/hmo-")]) == 6


@pytest.mark.parametrize("path", _criteria_files(), ids=lambda path: path.name)
def test_every_file_still_loads(path):
    assert load_criteria(path), f"{path.name} has no searches"


def test_search_names_are_unique_across_the_sets():
    """Every search reports under its name, so two sets must not share one."""
    seen: dict[str, str] = {}
    for path in _criteria_files():
        for criterion in load_criteria(path):
            assert criterion.name not in seen, (
                f"{criterion.name!r} is in both {seen[criterion.name]} and "
                f"{_relative(path)}"
            )
            seen[criterion.name] = _relative(path)


def test_the_runner_covers_every_criteria_file():
    assert RUNNER.exists(), "hunt-all.sh is the one entry point for all three sets"
    script = RUNNER.read_text(encoding="utf-8")
    for path in _criteria_files():
        assert _relative(path) in script, (
            f"{_relative(path)} is not run by hunt-all.sh"
        )


def test_the_runner_keeps_one_report_folder_per_stream():
    script = RUNNER.read_text(encoding="utf-8")
    # One folder per stream, built from the first word of each run line, so a
    # second run of one stream never overwrites another stream's report.
    assert '--out "reports/$stream"' in script
    streams = {
        line.split()[1] for line in script.splitlines() if line.startswith("run ")
    }
    assert streams == {"hmo", "flip-london", "flip-southend", "upsize"}
