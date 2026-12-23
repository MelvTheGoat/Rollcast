"""Run heavy work side by side, each piece in a new process.

A new process gives all its memory back when it ends. The library can also replace a process after
a few pieces of work (`max_tasks_per_child`), but in Python 3.12 that can wait forever. So every
piece gets a process of its own.
"""

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
from multiprocessing import get_context
from typing import Any


def _alone(function: Callable[..., Any], values: tuple[Any, ...]) -> Any:
    with ProcessPoolExecutor(1, get_context("spawn")) as runner:
        return runner.submit(function, *values).result()


def side_by_side(
    function: Callable[..., Any], work: Sequence[tuple[Any, ...]], workers: int
) -> Iterator[tuple[int, Any]]:
    """The place of each piece of work and its result, or the error that stopped it."""
    with ThreadPoolExecutor(workers) as threads:
        jobs = {threads.submit(_alone, function, values): i for i, values in enumerate(work)}
        for job in as_completed(jobs):
            error = job.exception()
            yield jobs[job], job.result() if error is None else error
