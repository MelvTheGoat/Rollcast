from pathlib import Path

import pytest

from pipeline.car_copy import Source, lender_of
from pipeline.load_cars import LISTING, VERSION, plan
from pipeline.web import seconds_to_wait


@pytest.mark.parametrize(
    ("name", "lender"),
    [
        ("CarMax_Auto_Owner_Trust_2021_3_1867436", "CarMax"),
        ("CarMax_Select_Receivables_Trust_2026_C_2150707", "CarMax Select"),
        ("ALLY_AUTO_RECEIVABLES_TRUST_2022_2_1946472", "Ally"),
        ("GM_Financial_Automobile_Leasing_Trust_2020_2_0001807011", None),
        ("CARMAX_AUTO_FUNDING_LLC_1259380", None),
        ("Wells_Fargo_Commercial_Mortgage_Trust_2020_C56_0001803858", None),
        ("Harley_Davidson_Motorcycle_Trust_2024_A_2017611", None),
    ],
)
def test_only_car_loan_pools_are_found(name: str, lender: str | None) -> None:
    assert lender_of(name) == lender


def test_only_new_and_changed_pools_are_loaded(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    pools = [
        Source(cik, "Ford Credit", f"Pool {cik}", f"p_{cik}", ["a"], size, f"m{cik}")
        for cik, size in ((1, 50), (2, 40), (3, 30), (4, 10))
    ]
    monkeypatch.setattr("pipeline.load_cars.find_pools", lambda web: pools)
    done = tmp_path / "pools.json"
    done.write_text(f'{{"3": {{"mark": "{VERSION}-m3"}}, "4": {{"mark": "{VERSION}-old"}}}}')
    parts = plan(done, 2, None)["parts"]
    assert [[pool["cik"] for pool in part] for part in parts] == [[1], [2, 4]]


def test_we_wait_as_long_as_a_busy_site_asks() -> None:
    assert seconds_to_wait({"Retry-After": "30"}) == 30
    assert seconds_to_wait({"RateLimit": '"api";r=0;t=212'}) == 212
    assert seconds_to_wait({"RateLimit": '"api";r=0;t=99999'}) == 600
    assert seconds_to_wait({}) == 0


def test_listing_the_pools_stays_below_the_limit() -> None:
    assert LISTING * 300 < 500
