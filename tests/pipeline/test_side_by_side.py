"""Work in separate processes: every piece must end, also when one of them fails."""

import os
import signal

from pipeline.side_by_side import side_by_side


def divide(a: int, b: int) -> float:
    return a / b


def die(number: int) -> int:
    if number == 1:
        os.kill(os.getpid(), signal.SIGKILL)
    return number


def test_every_piece_ends_and_an_error_stops_only_its_own() -> None:
    found = dict(side_by_side(divide, [(n, n % 7) for n in range(9)], 3))
    assert sorted(found) == list(range(9))
    assert isinstance(found[0], ZeroDivisionError)
    assert isinstance(found[7], ZeroDivisionError)
    assert found[8] == 8.0


def test_a_process_that_is_stopped_from_outside_does_not_stop_the_others() -> None:
    found = dict(side_by_side(die, [(n,) for n in range(3)], 2))
    assert isinstance(found[1], Exception)
    assert (found[0], found[2]) == (0, 2)
