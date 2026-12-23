import math

import pytest

from tools.measure_unemployment_effect import (
    read_rates,
    read_unemployment,
    slope,
    yearly_changes,
)


def test_a_known_effect_is_found() -> None:
    unemployment = {(year, 1): 4.0 + (year % 3) for year in range(2000, 2012)}
    rates = {q: 2 * math.exp(0.2 * points) for q, points in unemployment.items()}
    points = yearly_changes(rates, unemployment, {2005})
    assert len(points) == 10
    assert slope(points) == pytest.approx(0.2)


def test_the_two_files_are_read() -> None:
    page = "<tr><th>Date</th></tr><tr><th>2024:1</th><td>0.1</td><td>n.a.</td></tr>"
    assert read_rates(page) == {(2024, 1): ["2024:1", "0.1", "n.a."]}
    text = "Scenario Name,Date,Unemployment rate\nActual,2024 Q1,3.8\n"
    assert read_unemployment(text) == {(2024, 1): 3.8}
