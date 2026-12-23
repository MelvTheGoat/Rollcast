"""Pools that move with fixed, known rates. Here a good forecast must be exact."""

import numpy as np
import pytest

from pipeline.backtest import SKIP, errors, on_the_same_windows, run, simple
from pipeline.baselines import Snapshot
from pipeline.pool_history import TARGETS
from tests.pipeline.fixed_pool import fixed_pool


def test_the_moves_give_the_exact_future_when_the_rates_do_not_change() -> None:
    pool = fixed_pool(1, 100, 40)
    snapshot = Snapshot([pool], newest=120)
    found = snapshot.forecasts(snapshot.pools[0], skip=1, months=12)
    for method in ("average_moves", "last_three_months"):
        for target in TARGETS:
            expected = pool.actual[target][22:34]
            np.testing.assert_allclose(found[method][target], expected, rtol=1e-9)


def test_the_loss_curve_is_exact_when_older_pools_did_the_same() -> None:
    old = [fixed_pool(k, 100, 60) for k in (1, 2)]
    pool = fixed_pool(3, 130, 60)
    snapshot = Snapshot([*old, pool], newest=145)
    found = snapshot.forecasts(snapshot.pools[2], skip=1, months=12)["loss_curve"]
    for target in TARGETS:
        np.testing.assert_allclose(found[target], pool.actual[target][17:29], rtol=1e-9)


def test_nothing_from_the_future_is_used() -> None:
    def forecast(change: float) -> list[float]:
        pools = [fixed_pool(k, 100, 40, lender) for k, lender in enumerate("AAB")]
        for pool in pools:
            for table in (*pool.moves.values(), *pool.actual.values(), pool.recovered):
                table[21:] *= change
            pool.loans[21:] *= change
            pool.balance[21:] *= change
        snapshot = Snapshot(pools, newest=120)
        found = simple(snapshot, snapshot.pools[0])
        return [float(v) for f in found.values() for t in TARGETS for v in f[t]]

    assert forecast(1.0) == forecast(7.0)


def test_there_is_no_forecast_from_too_little_history() -> None:
    snapshot = Snapshot([fixed_pool(1, 100, 40)], newest=102)
    assert snapshot.forecasts(snapshot.pools[0], 1, 12) == {}


def test_the_backtest_scores_whole_windows_only() -> None:
    pools = [fixed_pool(k, 100, 40) for k in range(3)] + [fixed_pool(k, 80, 60) for k in (3, 4)]
    pools[0].actual["cash"][30] = np.nan
    made = 125
    rows = run(pools, [made])
    cash = rows.filter(method="average_moves", target="cash", cik=0)
    # Month 30 of the pool is month 130, five months after the first forecast month.
    assert cash["horizon"].to_list() == [1, 3]
    assert rows.filter(cik=1)["horizon"].n_unique() == 4
    fair = on_the_same_windows(rows)
    assert fair["method"].n_unique() == 3
    table = errors(fair)
    assert table["error_percent"].max() == pytest.approx(0, abs=1e-6)
    assert SKIP == 1
