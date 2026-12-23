import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from pipeline.backtest import run
from pipeline.track_record import (
    FOLDER,
    changed_in_history,
    check_chain,
    make,
    read_model,
    save,
)
from tests.pipeline.fixed_pool import fixed_pool

DAYS = [dt.date(2026, 12, 23), dt.date(2027, 1, 20), dt.date(2027, 2, 20)]


def fill(folder: Path) -> list[Path]:
    return [save({"pools": [{"cik": k}]}, folder, day) for k, day in enumerate(DAYS)]


def test_the_saved_forecasts_in_this_repo_were_not_changed() -> None:
    assert check_chain(FOLDER) == []


def test_a_change_in_an_old_forecast_is_found(tmp_path: Path) -> None:
    first, _, _ = fill(tmp_path)
    assert check_chain(tmp_path) == []
    first.write_text(first.read_text().replace('"cik":0', '"cik":9'))
    assert check_chain(tmp_path) == ["2027-01-20.json does not follow the file before it"]


def test_a_removed_forecast_is_found(tmp_path: Path) -> None:
    _, second, _ = fill(tmp_path)
    second.unlink()
    assert check_chain(tmp_path) == ["2027-02-20.json does not follow the file before it"]


def test_a_forecast_is_never_written_twice_or_put_between_others(tmp_path: Path) -> None:
    files = fill(tmp_path)
    before = [path.read_bytes() for path in files]
    for day in (DAYS[2], DAYS[1], dt.date(2027, 1, 25)):
        with pytest.raises(FileExistsError):
            save({"pools": []}, tmp_path, day)
    assert [path.read_bytes() for path in files] == before


def test_a_change_to_the_newest_forecast_is_found_in_the_git_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def git(*words: str) -> None:
        name = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
        safe = ["-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
        command = ["git", *name, *safe, *words]
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)  # noqa: S603

    monkeypatch.chdir(tmp_path)
    git("init")
    folder = Path("forecasts")
    path = fill(folder)[-1]
    git("add", ".")
    git("commit", "-m", "Save")
    assert changed_in_history(folder) == []
    path.write_text(path.read_text() + " ")
    git("commit", "-am", "Change")
    assert changed_in_history(folder) == ["forecasts/2027-02-20.json"]


def test_a_forecast_file_holds_totals_and_ranges_for_each_live_pool() -> None:
    # December 2026 is month 24,323. The newest file of the live pools is from October.
    old = [fixed_pool(k, 24_200, 60, "A") for k in (1, 2)]
    live = [fixed_pool(k, 24_282, 40, "A") for k in (3, 4)]
    rows = run([*old, *live], range(24_290, 24_310))
    best = dict.fromkeys(("cash", "defaults", "net_losses"), "last_three_months")
    content = make([*old, *live], rows, best, DAYS[0])
    assert content["first_month"] == "2026-12"
    assert [pool["cik"] for pool in content["pools"]] == [3, 4]
    pool = content["pools"][0]
    assert pool["data_to"] == "2026-10"
    assert set(pool["cash"]["other_methods"]) == {"average_moves", "loss_curve"}
    for target in best:
        sums = pool[target]["forecast"]
        assert sums == sorted(sums)
        # These pools do exactly what is forecast, so the range is the forecast itself.
        for value, (low, high) in zip(sums, pool[target]["range"], strict=True):
            assert low == pytest.approx(value, rel=1e-3, abs=0.11)
            assert high == pytest.approx(value, rel=1e-3, abs=0.11)
    assert json.dumps(content)


def test_the_parts_of_the_model_are_read_as_one(tmp_path: Path) -> None:
    for part, cik in enumerate((5, 8)):
        found = {str(cik): {"cash": [1.0, 2.0]}}
        (tmp_path / f"{part}.json").write_text(json.dumps(found))
    model = read_model(tmp_path)
    assert sorted(model) == [5, 8]
    assert model[8]["cash"].tolist() == [1.0, 2.0]
