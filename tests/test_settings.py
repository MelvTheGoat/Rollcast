import json
from pathlib import Path
from typing import Any

import pytest

from rollcast import spec
from rollcast.settings import (
    SettingsError,
    check_settings,
    default_settings,
    load_settings,
    merge_settings,
    status_labels,
)


@pytest.mark.parametrize("step", ["month", "week"])
def test_the_starting_settings_follow_the_rules(step: str) -> None:
    settings = default_settings(step)
    check_settings(settings)
    assert settings["time_step"] == step


def test_changing_a_copy_does_not_change_the_starting_settings() -> None:
    default_settings()["provision"]["stage_2_days"] = 1
    assert default_settings()["provision"]["stage_2_days"] == 30


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"late_bands": [30, 90, 60, 120]}, "late_bands"),
        ({"default_days": 120}, "default_days"),
        ({"provision": {"stage_2_days": 31}}, "stage_2_days"),
        ({"provision": {"stage_3_days": 91}}, "stage_3_days"),
        ({"provision": {"stage_3_days": 20}}, "stage_3_days"),
        ({"steps": 61}, "steps"),
        ({"stepz": 6}, "stepz"),
        ({"recovery": {"share": 1.2}}, "recovery.share"),
        ({"report_date": "31/01/2024"}, "report_date"),
        ({"scenarios": default_settings()["scenarios"][:2]}, "weights"),
        ({"scenarios": default_settings()["scenarios"] * 2}, "each id"),
    ],
)
def test_bad_settings_are_refused_with_the_name(changes: dict[str, Any], named: str) -> None:
    with pytest.raises(SettingsError, match=named):
        merge_settings(changes)


def test_a_file_only_needs_the_changes(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"time_step": "week", "recovery": {"share": 0.5}}), "utf-8")
    settings = load_settings(path)
    assert settings["steps"] == 26
    assert settings["recovery"] == {"share": 0.5, "steps": None}


@pytest.mark.parametrize("text", ["{", "[]"])
def test_a_broken_file_is_refused(tmp_path: Path, text: str) -> None:
    (tmp_path / "s.json").write_text(text, "utf-8")
    with pytest.raises(SettingsError):
        load_settings(tmp_path / "s.json")


def test_labels_show_the_days() -> None:
    labels = status_labels(default_settings())
    assert tuple(labels) == spec.statuses()
    assert labels["late_1"] == "30 to 59 days late"
    assert labels["late_4"] == "120 or more days late"
