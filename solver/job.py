import subprocess
import sys
import tempfile
from pathlib import Path

import polars as pl

from solver.scheduler import build_and_solve

ROOT = Path(__file__).resolve().parent.parent


def solve_in_subprocess(roster: pl.DataFrame, intervals: pl.DataFrame) -> pl.DataFrame:
    """build_and_solve in a separate process, so the solver's memory is freed when it exits."""
    with tempfile.TemporaryDirectory() as folder:
        roster.write_parquet(Path(folder, "roster.parquet"))
        intervals.write_parquet(Path(folder, "intervals.parquet"))
        subprocess.run([sys.executable, "-m", "solver.job", folder], cwd=ROOT, check=True)
        return pl.read_parquet(Path(folder, "result.parquet"))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    solved = build_and_solve(roster=pl.read_parquet(folder / "roster.parquet"),
                             intervals=pl.read_parquet(folder / "intervals.parquet"))
    solved.write_parquet(folder / "result.parquet")
