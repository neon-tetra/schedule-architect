import asyncio
import threading
import time
from typing import Literal

import polars as pl
from anthropic import beta_async_tool
from pydantic import BaseModel

from agent import gate
from core.frames import ROSTER_SCHEMA
from core.scenario_context import ScenarioContext
from core.solve_run import SolveRun
from solver.erlang import ErlangC
from solver.job import solve_in_subprocess
from solver.scheduler import TIME_LIMIT_SECONDS

# shared by all users and held by the solving thread, so a cancelled turn can't let a second solve start
SOLVE_LOCK = threading.Lock()


class RosterEntry(BaseModel):
    primary_skill:   str
    secondary_skill: str | None = None
    count:           int


def _roster_text(roster: pl.DataFrame) -> str:
    table = roster.with_columns(pl.col("secondary_skill").fill_null("none")).write_csv(separator="|")
    return f"Roster ({roster['count'].sum()} agents)\n{table}"


def _totals(run: SolveRun) -> str:
    return (f"{run.run_id} '{run.label}': shortfall {run.intervals['shortfall'].sum()} "
            f"of {run.intervals['demand'].sum()} required agent-intervals")


# placeholder summary until the results logic is designed
def _solve_summary(run: SolveRun) -> str:
    by_queue = (run.intervals.group_by("skill")
        .agg(pl.col("demand").sum(), pl.col("shortfall").sum())
        .sort("shortfall", descending=True))
    return f"{_totals(run)}\n\n{by_queue.write_csv(separator='|')}"


def make_tools(context: ScenarioContext, emit, user_label: str) -> list:
    """The agent's tools for one session; emit(kind, data) sends events to the UI."""

    @beta_async_tool
    async def run_solve(label: str) -> str:
        """Run the schedule optimizer on the current roster and return the shortfall by queue. Takes about two minutes.

        Args:
            label: Short descriptive name for this run, e.g. "Initial Run" or "Add 2 Photo agents".
        """
        gate.claim_solve(user_label)
        intervals = pl.concat([ErlangC.requirements_curve(p) for p in context.profiles.iter_rows(named=True)])
        roster = context.roster
        started = threading.Event()

        def solve():
            with SOLVE_LOCK:
                started.set()
                return solve_in_subprocess(roster, intervals)

        task = asyncio.create_task(asyncio.to_thread(solve))
        start = None
        while not task.done():
            if started.is_set():
                start = start or time.monotonic()
            await emit("progress", {"label": label, "waiting": start is None,
                                    "elapsed": time.monotonic() - start if start else 0.0,
                                    "limit": TIME_LIMIT_SECONDS})
            await asyncio.wait([task], timeout=1)
        solved = await task
        await emit("progress", {"label": label, "done": True})

        run = SolveRun(run_id=context.next_run_id(), label=label, intervals=solved, roster=roster)
        context.add_solve(run)
        return _solve_summary(run)

    @beta_async_tool
    async def define_roster(entries: list[RosterEntry]) -> str:
        """Replace the entire roster. Include every skill group, not only the ones that change.

        Args:
            entries: One entry per skill group: primary queue id, optional secondary queue id, agent count.
        """
        known = set(context.profiles["id"])
        unknown = {s for e in entries for s in (e.primary_skill, e.secondary_skill) if s} - known
        if unknown:
            raise ValueError(f"Unknown queue ids {sorted(unknown)}; valid ids are {sorted(known)}")
        context.update_roster(pl.DataFrame([e.model_dump() for e in entries], schema=ROSTER_SCHEMA))
        return _roster_text(context.roster)

    @beta_async_tool
    async def show_chart(kind: Literal["coverage", "summary"], run_id: str, queue: str | None = None) -> str:
        """Show a chart to the user at this point in the reply.

        Args:
            kind: "coverage" for staffing required versus scheduled, "summary" for headline figures.
            run_id: The solve run to chart, e.g. "run_01".
            queue: Queue id to focus on, or omit for all queues.
        """
        await emit("chart", {"kind": kind, "run_id": run_id, "queue": queue})
        return "Charts are not built yet: the user sees a placeholder here, so don't describe what a chart shows."

    @beta_async_tool
    async def query_status() -> str:
        """Get the current roster and the totals of recent solve runs."""
        runs = "\n".join(_totals(r) for r in context.recent_solves()) or "No solves yet."
        return f"{_roster_text(context.roster)}\nRecent runs\n{runs}"

    return [run_solve, define_roster, show_chart, query_status]
