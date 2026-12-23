"""A made-up pool that moves with fixed, known rates."""

import numpy as np

from pipeline.pool_history import DEFAULT, MONEY, OPEN, STATUSES, TARGETS, History

RATES = np.array(
    [
        [0.95, 0.03, 0.00, 0.00, 0.00, 0.000, 0.020],
        [0.40, 0.40, 0.19, 0.00, 0.00, 0.000, 0.010],
        [0.10, 0.20, 0.30, 0.40, 0.00, 0.000, 0.000],
        [0.05, 0.00, 0.10, 0.25, 0.50, 0.100, 0.000],
        [0.00, 0.00, 0.00, 0.10, 0.50, 0.400, 0.000],
    ]
)


def fixed_pool(cik: int, first: int, months: int, lender: str = "Lender") -> History:
    """Every month 2% of the balance is paid by loans that stay, and 60% of a default is lost."""
    loans, balance = np.zeros((months, OPEN)), np.zeros((months, OPEN))
    moves = {name: np.zeros((months, OPEN, STATUSES)) for name in MONEY}
    actual = {name: np.full(months, np.nan) for name in TARGETS}
    charged_off, recovered = np.full(months, np.nan), np.full(months, np.nan)
    loans[0, 0], balance[0, 0] = 1000.0, 20e6
    for month in range(1, months):
        count = loans[month - 1][:, None] * RATES
        owed = balance[month - 1][:, None] * RATES
        principal = owed * 0.02
        principal[:, DEFAULT] = owed[:, DEFAULT] * 0.4
        principal[:, 6] = owed[:, 6]
        moves["loans"][month], moves["owed"][month] = count, owed
        moves["principal"][month], moves["paid"][month] = principal, principal + owed * 0.01
        moves["charged_off"][month][:, DEFAULT] = owed[:, DEFAULT] * 0.6
        loans[month] = count.sum(axis=0)[:OPEN]
        balance[month] = (owed - principal).sum(axis=0)[:OPEN]
        charged_off[month] = owed[:, DEFAULT].sum() * 0.6
        recovered[month] = charged_off[month] * 0.5
        actual["cash"][month] = moves["paid"][month].sum()
        actual["defaults"][month] = count[:, DEFAULT].sum()
        actual["net_losses"][month] = charged_off[month] * 0.5
    return History(cik, lender, first, loans, balance, moves, actual, charged_off, recovered)
