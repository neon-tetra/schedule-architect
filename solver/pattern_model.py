"""The schedule model: counts of agents per shift pattern.

Every legal shift is listed as a row up front, so the solver only decides how many agents work each one.
An agent keeps one start time and one set of days off all week; break layout and skill blocks can differ
by day.
"""
import itertools
import os
from pathlib import Path

import polars as pl
from ortools.sat.python import cp_model

from dfor import Problem, Snapshot
from dfor.report import solved as dfor_solved

from solver.shift_patterns import SHIFT_FAMILIES, EARLIEST_START_TIME_SLOT, _real_pattern

START_OFFSETS = [0, 2, 4, 6]  # half hours after the earliest start
WORKWEEKS = [[(first + i) % 7 for i in range(5)] for first in range(7)]  # five days on, two off in a row
SHAPE = ["shift_family_id", "derivation"]  # breaks and lunch, then which skill each work block is on
SKILLGROUP = ["skillgroup_id", "primary_skill", "secondary_skill"]

TIME_LIMIT_SECONDS = float(os.getenv("SOLVER_TIME_LIMIT") or (90 if os.getenv("SOLVER_BACKEND") == "aci" else 120))
WORKERS = int(os.getenv("SOLVER_WORKERS", 6))  # each worker adds memory

# a saved solve of the default roster; solves hint from it. Regenerate it with solver/make_starting_run.py
WARM_START_PATH = Path(__file__).resolve().parent.parent / "core" / "scenarios" / "default_warm_start.dfsnap"


def _shape_rows():
    """Every shape (break layout x skill blocks) with its half hours: (family, derivation, view_of, real pattern)."""
    for family_id, family in enumerate(SHIFT_FAMILIES):
        real = _real_pattern(*family)
        for derivation, blocks in enumerate(itertools.product((0, 1), repeat=4)):  # 1 = block on the secondary skill
            # a break takes the skill of the work block it follows
            view_of = dict(zip(("W1", "W2", "W3", "W4"), blocks)) | {"R1": blocks[0], "R2": blocks[2]}
            yield family_id, derivation, view_of, real


def _shape_menu() -> tuple[pl.DataFrame, pl.DataFrame]:
    """The shapes, and what each covers.

    Coverage has one row per shape, start and half hour, for the primary (view 0) and the secondary (view 1) skill:
    a work slot counts 2, a break 1, lunch 0.
    """
    rows = [{"shift_family_id": family_id, "derivation": derivation, "position": position,
             "skill_view": view_of[label], "per_agent": 2 if label.startswith("W") else 1}
            for family_id, derivation, view_of, real in _shape_rows()
            for position, label in enumerate(real) if label != "L"]
    shapes = pl.DataFrame(rows).select(SHAPE).unique().sort(SHAPE)
    coverage = (pl.DataFrame(rows)
        .join(pl.DataFrame({"start_offset": START_OFFSETS}), how="cross")
        .with_columns(slot=EARLIEST_START_TIME_SLOT + pl.col("start_offset") + pl.col("position"))
        .select(*SHAPE, "start_offset", "skill_view", "slot", "per_agent"))
    return shapes, coverage


def _shape_labels() -> pl.DataFrame:
    """Each shape's half hours, in order: W1A is work block 1 on the primary skill, R1B the break after it on the
    secondary skill, L lunch."""
    return pl.DataFrame([
        {"shift_family_id": family_id, "derivation": derivation,
         "labels": ["L" if label == "L" else label + ("B" if view_of[label] else "A") for label in real]}
        for family_id, derivation, view_of, real in _shape_rows()])


SHAPES, COVERAGE = _shape_menu()
SHAPE_LABELS = _shape_labels()


def build_and_solve(roster: pl.DataFrame, intervals: pl.DataFrame, time_limit: float = TIME_LIMIT_SECONDS,
                    workers: int = WORKERS, cold: bool = False, warm_start: Snapshot | None = None,
                    snapshot_to: str | None = None, seed: int | None = None) -> dict[str, pl.DataFrame]:
    """Solve the roster against the interval requirements. Returns the intervals with supply and shortfall,
    and the agents' schedules (one row per agent and day worked).

    The search starts from a hint, the saved solve of the default roster unless warm_start gives another; cold
    skips it. snapshot_to saves this solve as a snapshot."""
    problem = Problem(cp_model.CpModel())
    shapes, coverage = SHAPES, COVERAGE

    calls = intervals.select("day", "slot", "skill", "calls")  # not used by the model, joined back onto the results
    intervals = (intervals
            .select(["skill", "day", "slot", "demand"])
            .filter((pl.col("slot") >= 16) & (pl.col("slot") <= 38)))

    skillgroups = (roster
        .select("primary_skill", "secondary_skill", pl.col("count").alias("headcount"))
        .filter(pl.col("headcount") > 0)
        .sort("primary_skill", "secondary_skill")
        .with_row_index(name="skillgroup_id"))

    # ==================== 1. shift_weeks: agents per start time and days off ====================
    problem.label_grain([*SKILLGROUP, "headcount", "start_offset", "workweek_id"],
                        "shift_weeks", keys=["primary_skill", "secondary_skill", "start_offset", "workweek_id"])
    shift_weeks = (skillgroups
        .join(pl.DataFrame({"start_offset": START_OFFSETS}), how="cross")
        .join(pl.DataFrame({"workweek_id": range(len(WORKWEEKS)), "workweek_days": WORKWEEKS}), how="cross")
        .pipe(problem.new_int_var, "week_agent_count_var", lb=0, ub=lambda row: row["headcount"]))

    # every agent in a skillgroup gets exactly one start time and set of days off
    (shift_weeks
        .group_by(SKILLGROUP)
        .agg(pl.col("week_agent_count_var").alias("week_agent_count_list"),
             pl.col("headcount").first())
        .pipe(problem.add, lambda row: (sum(row["week_agent_count_list"]) == row["headcount"],)))

    # ==================== 2. shift_days: agents per shape on each day ====================
    problem.label_grain([*SKILLGROUP, "headcount", "start_offset", "day", *SHAPE],
                        "shift_days", keys=["primary_skill", "secondary_skill", "start_offset", "day", *SHAPE])
    shift_days = (skillgroups
        .join(pl.DataFrame({"start_offset": START_OFFSETS}), how="cross")
        .join(pl.DataFrame({"day": range(7)}), how="cross")
        .join(shapes, how="cross")
        # without a secondary skill every work block is on the primary
        .filter(pl.col("secondary_skill").is_not_null() | (pl.col("derivation") == 0))
        .pipe(problem.new_int_var, "shift_agent_count_var", lb=0, ub=lambda row: row["headcount"]))

    # the shapes worked on a day add up to the agents whose week includes that day
    on_duty = (shift_weeks
        .explode("workweek_days")
        .rename({"workweek_days": "day"})
        .group_by("skillgroup_id", "start_offset", "day")
        .agg(pl.col("week_agent_count_var").alias("week_agent_count_list")))
    (shift_days
        .group_by(*SKILLGROUP, "start_offset", "day")
        .agg(pl.col("shift_agent_count_var").alias("shift_agent_count_list"))
        .join(on_duty, on=["skillgroup_id", "start_offset", "day"])
        .pipe(problem.add, lambda row: (sum(row["shift_agent_count_list"]) == sum(row["week_agent_count_list"]),)))

    # ==================== 3. intervals_supply: coverage and shortfall ====================
    contributions = (shift_days
        .join(coverage, on=[*SHAPE, "start_offset"])
        .with_columns(skill=pl.when(pl.col("skill_view") == 0)
                        .then(pl.col("primary_skill"))
                        .otherwise(pl.col("secondary_skill")))
        .group_by("skill", "day", "slot")
        .agg(pl.col("shift_agent_count_var").alias("shift_agent_count_list"),
             pl.col("per_agent").alias("per_agent_list")))

    # supply can't exceed every eligible agent working
    eligible = (skillgroups
        .unpivot(["primary_skill", "secondary_skill"], index="headcount", value_name="skill")
        .group_by("skill")
        .agg(supply_cap=2 * pl.col("headcount").sum()))

    problem.label_grain(["skill", "day", "slot", "demand", "supply_cap"], "intervals_supply",
                        keys=["skill", "day", "slot"])
    intervals_supply = (intervals
        .join(contributions, on=["skill", "day", "slot"], how="left")
        .with_columns(pl.col("shift_agent_count_list").fill_null([]),
                      pl.col("per_agent_list").fill_null([]))
        .join(eligible, on="skill", how="left")
        .with_columns(pl.col("supply_cap").fill_null(0))
        .pipe(problem.new_int_var, "supply_val", lb=0, ub=lambda row: row["supply_cap"])
        .pipe(problem.add, lambda row: (row["supply_val"] ==
                                        cp_model.LinearExpr.weighted_sum(row["shift_agent_count_list"],
                                                                         row["per_agent_list"]),))
        .pipe(problem.new_int_var, "shortfall_val", lb=0, ub=lambda row: 2 * row["demand"])
        .pipe(problem.add, lambda row: (row["shortfall_val"] >=
                                        2 * row["demand"] - row["supply_val"],)))  # supply counts a working agent as 2

    shortfall_vars = [problem.store.get(v) for v in intervals_supply["shortfall_val"]]
    problem.minimize(sum(shortfall_vars))

    # a saved solve hints every grain, derived ones too: CP-SAT does not fill in unhinted variables
    if warm_start is None and not cold:
        warm_start = Snapshot.load(WARM_START_PATH)
    if warm_start is not None:
        for grain in ("shift_weeks", "shift_days", "intervals_supply"):
            problem.hint_grain(grain, warm_start)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.repair_hint = True
    solver.parameters.hint_conflict_limit = 100000
    solver.parameters.cp_model_presolve = True
    solver.parameters.num_search_workers = workers
    if seed is not None:
        solver.parameters.random_seed = seed
    solver.parameters.log_search_progress = True
    status = problem.solve(solver)
    print(f"Solver status: {solver.status_name(status)}")
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"No schedule found: {solver.status_name(status)}")

    print(f"Objective {solver.objective_value / 4:.2f} h short, best bound {solver.best_objective_bound / 4:.2f} h")
    if snapshot_to:
        problem.snapshot(solver).save(snapshot_to)
    return {
        "intervals": (dfor_solved(intervals_supply, problem, solver)
            .join(calls, on=["day", "slot", "skill"])
            .select("day", "slot", "skill", "calls", "demand",
                    pl.col("supply_val").alias("supply"),
                    # from supply, so it is exact even if the search stops before tightening shortfall
                    (2 * pl.col("demand") - pl.col("supply_val")).clip(0).alias("shortfall"))
            .sort("skill", "day", "slot")),
        "agents": agent_schedules(dfor_solved(shift_weeks, problem, solver), dfor_solved(shift_days, problem, solver)),
    }


def agent_schedules(weeks: pl.DataFrame, days: pl.DataFrame) -> pl.DataFrame:
    """Deal the solved counts out to individual agents: one row per agent and day worked."""
    pool = ["skillgroup_id", "start_offset", "day"]
    agents = (weeks
        .filter(pl.col("week_agent_count_var") > 0)
        .with_columns(agent=pl.int_ranges(0, pl.col("week_agent_count_var")))
        .explode("agent")
        .sort("skillgroup_id", "start_offset", "workweek_id", "agent")
        .with_columns(agent_id=pl.int_range(pl.len()))
        .select("agent_id", *SKILLGROUP, "start_offset", "workweek_days")
        .explode("workweek_days")
        .rename({"workweek_days": "day"})
        .sort("agent_id", "day")
        .with_columns(seat=pl.col("agent_id").rank("ordinal").over(pool)))
    shapes = (days
        .filter(pl.col("shift_agent_count_var") > 0)
        .with_columns(agent=pl.int_ranges(0, pl.col("shift_agent_count_var")))
        .explode("agent")
        .sort(*pool, *SHAPE)
        .with_columns(seat=pl.int_range(1, pl.len() + 1).over(pool))
        .select(*pool, "seat", *SHAPE))
    return (agents
        .join(shapes, on=[*pool, "seat"], how="left")
        .drop("seat")
        .sort("agent_id", "day"))
