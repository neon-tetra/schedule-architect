"""The default roster's solved schedule, saved so every session opens with a first run and no wait.

Made by `python -m solver.make_starting_run`, together with the warm start the solver hints from. Regenerate both
when the model, the queue profiles or the starting roster change; tests/test_starting_run.py fails until you do.
"""
from pathlib import Path

import polars as pl

FOLDER = Path(__file__).resolve().parent / "starting_run"
NAMES = ("intervals", "agents")


def load() -> dict[str, pl.DataFrame]:
    return {name: pl.read_parquet(FOLDER / f"{name}.parquet") for name in NAMES}
