"""Solve the default roster for a long time and save the result as the app's first run and the solver's warm start.

    python -m solver.make_starting_run [seconds]      (MAKE_SEED=n picks the solver's random seed)

Run it where the solver has the machine to itself (the worker's container size); a degraded laptop gives a poor
schedule. Writes core/scenarios/starting_run/*.parquet and core/scenarios/default_warm_start.dfsnap, and prints
the peak memory of the solve. With MAKE_OUTPUT_B64=1 it also prints everything as one base64 zip, for collecting
the files from a container's log.
"""
import base64
import io
import os
import sys
import time
import zipfile

import polars as pl

from core.scenarios import starting_run
from core.scenarios.default import DF_QUEUE_PROFILES, DF_STARTING_ROSTER
from solver.erlang import ErlangC
from solver.pattern_model import WARM_START_PATH, build_and_solve


def peak_memory_gb() -> float | None:
    try:
        with open("/proc/self/status") as status:
            return next(int(line.split()[1]) for line in status if line.startswith("VmHWM")) / 1024 ** 2
    except OSError:
        return None  # not Linux


if __name__ == "__main__":
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 300
    intervals = pl.concat([ErlangC.requirements_curve(p) for p in DF_QUEUE_PROFILES.iter_rows(named=True)])
    solved = build_and_solve(DF_STARTING_ROSTER, intervals, time_limit=seconds, cold=True, snapshot_to=str(WARM_START_PATH),
                             seed=int(os.environ["MAKE_SEED"]) if os.getenv("MAKE_SEED") else None)
    starting_run.FOLDER.mkdir(exist_ok=True)
    for name, frame in solved.items():
        frame.write_parquet(starting_run.FOLDER / f"{name}.parquet")
    print(f"STARTING_RUN {solved['intervals']['shortfall'].sum() / 4} h short; peak memory {peak_memory_gb()} GB", flush=True)
    if os.getenv("MAKE_OUTPUT_B64"):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zipped:
            zipped.write(WARM_START_PATH, "default_warm_start.dfsnap")
            for name in starting_run.NAMES:
                zipped.write(starting_run.FOLDER / f"{name}.parquet", f"starting_run/{name}.parquet")
        encoded = base64.b64encode(archive.getvalue()).decode()
        parts = [encoded[i:i + 3000] for i in range(0, len(encoded), 3000)]  # short lines survive log collection
        # only the end of a container's log is kept, so print slowly for a collector that keeps what it reads
        for number, part in enumerate(parts):
            print(f"OUTPUT_B64 {number}/{len(parts)} {part}", flush=True)
            time.sleep(float(os.getenv("MAKE_PART_GAP_SECONDS", 0)))
        print(f"STARTING_RUN {solved['intervals']['shortfall'].sum() / 4} h short; done", flush=True)
        time.sleep(float(os.getenv("MAKE_HOLD_SECONDS", 0)))
