"""Run the solver on the default scenario."""
import sys
from pathlib import Path

# lets this file run directly, including from VS Code's Run button
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import polars as pl

from core.scenarios.default import DF_QUEUE_PROFILES, DF_STARTING_ROSTER
from solver.erlang import ErlangC
from solver.pattern_model import build_and_solve


def test_solver():
    intervals = pl.concat([ErlangC.requirements_curve(profile)
                           for profile in DF_QUEUE_PROFILES.iter_rows(named=True)])
    solved = build_and_solve(roster=DF_STARTING_ROSTER, intervals=intervals)
    assert all(frame.height > 0 for frame in solved.values())


if __name__ == "__main__":
    test_solver()
