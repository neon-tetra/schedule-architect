"""Where solves run: on this machine, or on a worker container when SOLVER_BACKEND=aci."""
import os
import threading
from functools import cache

import polars as pl

from solver.job import solve_in_subprocess


@cache
def _remote():
    if os.getenv("SOLVER_BACKEND") != "aci":
        return None
    from solver.remote import ContainerSolver
    return ContainerSolver.from_env()


def warm():
    """Start getting a solver ready, without waiting for it."""
    if remote := _remote():
        threading.Thread(target=remote.warm, daemon=True).start()


def solve(roster: pl.DataFrame, intervals: pl.DataFrame, on_start) -> dict[str, pl.DataFrame]:
    """build_and_solve, blocking until it finishes; on_start is called when the solve itself begins."""
    if remote := _remote():
        return remote.solve(roster, intervals, on_start)
    on_start()
    return solve_in_subprocess(roster, intervals)
