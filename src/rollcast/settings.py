"""The settings of a forecast: their starting values and the rules they must follow."""

import copy
import json
import math
from pathlib import Path
from typing import Any

from rollcast import spec

Settings = dict[str, Any]


class SettingsError(ValueError):
    """The settings break a rule. The message lists each problem."""


def default_settings(time_step: str = "month") -> Settings:
    """Return a fresh copy of the starting settings for monthly or weekly steps."""
    defaults: Settings = spec.load("settings.defaults")[time_step]
    return copy.deepcopy(defaults)


def check_settings(settings: Settings) -> None:
    """Raise a SettingsError that lists everything wrong with the settings."""
    problems = spec.schema_problems("settings", settings)
    if not problems:
        bands, stage = settings["late_bands"], settings["provision"]
        if bands != sorted(bands):
            problems.append("late_bands: the days must rise")
        if settings["default_days"] <= max(bands):
            problems.append("default_days: must be above the last late band")
        if stage["stage_3_days"] <= stage["stage_2_days"]:
            problems.append("provision.stage_3_days: must be above stage_2_days")
        for row in settings["typed_moves"] or []:
            if not math.isclose(sum(row), 1, abs_tol=1e-6):
                problems.append("typed_moves: each row must add up to 1")
        scenarios = settings["scenarios"]
        if len({s["id"] for s in scenarios}) != len(scenarios):
            problems.append("scenarios: each id must be used once")
        if not math.isclose(sum(s["weight"] for s in scenarios), 1, abs_tol=1e-6):
            problems.append("scenarios: the weights must add up to 1")
    if problems:
        raise SettingsError("\n".join(problems))


def merge_settings(changes: Settings, time_step: str = "month") -> Settings:
    """Put changes on top of the starting settings and check the outcome.

    Groups such as "provision" may be given in part. Lists are replaced as a whole.
    """
    settings = default_settings(changes.get("time_step", time_step))
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(settings.get(key), dict):
            settings[key].update(value)
        else:
            settings[key] = value
    check_settings(settings)
    return settings


def load_settings(path: Path) -> Settings:
    """Read settings from a JSON file. Anything left out takes its starting value."""
    try:
        changes = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise SettingsError(f"{path.name} is not a JSON file: {error}") from error
    if not isinstance(changes, dict):
        raise SettingsError(f"{path.name} must hold one group of settings")
    return merge_settings(changes)


def status_labels(settings: Settings) -> dict[str, str]:
    """The name to show for each status, with the days taken from the settings."""
    bands = settings["late_bands"]
    labels = {s["id"]: s["label"] for s in spec.load("statuses")["statuses"]}
    for i, start in enumerate(bands):
        end = bands[i + 1] - 1 if i + 1 < len(bands) else ""
        labels[f"late_{i + 1}"] = (
            labels[f"late_{i + 1}"].replace("{from}", str(start)).replace("{to}", str(end))
        )
    return labels
