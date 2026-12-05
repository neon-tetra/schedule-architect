"""The saved first run and warm start still describe the default scenario. If this fails, regenerate them with
`python -m solver.make_starting_run` (on a machine the solver has to itself)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import polars as pl
from dfor import Snapshot

from core.scenarios import starting_run
from core.scenarios.default import DF_QUEUE_PROFILES, DF_STARTING_ROSTER
from core.solve_run import SolveRun
from solver.erlang import ErlangC
from solver.pattern_model import COVERAGE, WARM_START_PATH


def test_starting_run_is_current():
    frames = starting_run.load()
    required = (pl.concat([ErlangC.requirements_curve(p) for p in DF_QUEUE_PROFILES.iter_rows(named=True)])
                .filter(pl.col("slot").is_between(16, 38)))  # the model leaves out the last half hour
    keys = ["day", "slot", "skill"]
    stored = frames["intervals"].sort(keys)
    assert stored.select("day", "slot", "skill", "calls", "demand").equals(
        required.select("day", "slot", "skill", "calls", "demand").sort(keys)), "queue profiles changed"

    # the same agents as the starting roster, each working five days
    agents = frames["agents"]
    headcount = (agents.group_by("agent_id", "primary_skill", "secondary_skill").agg(days=pl.len())
                 .group_by("primary_skill", "secondary_skill").agg(count=pl.len()))
    assert headcount.join(DF_STARTING_ROSTER, on=["primary_skill", "secondary_skill"], how="full", coalesce=True) \
        .filter(pl.col("count") != pl.col("count_right")).is_empty(), "starting roster changed"
    assert agents["day"].n_unique() == 7 and agents.height == 5 * DF_STARTING_ROSTER["count"].sum()

    # supply is what the agents' shapes cover, and shortfall follows from it
    rebuilt = (agents.join(COVERAGE, on=["shift_family_id", "derivation", "start_offset"])
        .with_columns(skill=pl.when(pl.col("skill_view") == 0).then("primary_skill").otherwise("secondary_skill"))
        .group_by("skill", "day", "slot").agg(rebuilt=pl.col("per_agent").sum()))
    joined = stored.join(rebuilt, on=keys, how="left")
    assert joined.filter(pl.col("supply") != pl.col("rebuilt").fill_null(0)).is_empty(), "model changed"
    assert stored.filter(pl.col("shortfall") != (2 * pl.col("demand") - pl.col("supply")).clip(0)).is_empty()

    SolveRun(run_id="run_01", label="Initial Run", roster=DF_STARTING_ROSTER, **frames)  # frames fit the schema


def test_warm_start_has_the_solver_grains():
    assert {"shift_weeks", "shift_days", "intervals_supply"} <= set(Snapshot.load(WARM_START_PATH).grains)
