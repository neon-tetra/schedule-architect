import asyncio
import threading
import time
from typing import Literal

import polars as pl
from anthropic import beta_async_tool
from pydantic import BaseModel

from agent import gate, results
from core import charts
from core.frames import ROSTER_SCHEMA
from core.scenario_context import ScenarioContext
from core.solve_run import SolveRun
from solver.erlang import ErlangC
from solver.job import solve_in_subprocess
from solver.scheduler import TIME_LIMIT_SECONDS

# shared by all users and held by the solving thread, so a cancelled turn can't let a second solve start
SOLVE_LOCK = threading.Lock()


Day = Literal["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class RosterEntry(BaseModel):
    primary_skill:   str
    secondary_skill: str | None = None
    count:           int


def _roster_text(roster: pl.DataFrame) -> str:
    table = roster.with_columns(pl.col("secondary_skill").fill_null("none")).write_csv(separator="|")
    return f"Roster ({roster['count'].sum()} agents)\n{table}"


def make_tools(context: ScenarioContext, emit, user_label: str) -> list:
    """The agent's tools for one session; emit(kind, data) sends events to the UI."""

    @beta_async_tool
    async def run_solve(label: str) -> str:
        """Run the schedule optimizer on the current roster. Returns totals by queue and shortfall by day and queue.
        Takes about two minutes.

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

        run = SolveRun(run_id=context.next_run_id(), label=label, roster=roster, **solved)
        context.add_solve(run)
        return results.run_summary(context, run)

    @beta_async_tool
    async def define_roster(entries: list[RosterEntry]) -> str:
        """Replace the entire roster. Include every skill group, not only the ones that change.

        Args:
            entries: One entry per skill group: primary queue id, optional secondary queue id, agent count.
        """
        context.check_queue(*[s for e in entries for s in (e.primary_skill, e.secondary_skill)])
        context.update_roster(pl.DataFrame([e.model_dump() for e in entries], schema=ROSTER_SCHEMA))
        return _roster_text(context.roster)

    @beta_async_tool
    async def get_results(run_id: str, view: Literal["coverage", "activity", "shifts"],
                          by: list[Literal["queue", "day", "hour", "interval", "group"]] | None = None,
                          queue: str | None = None, day: Day | None = None,
                          start: int | None = None, end: int | None = None,
                          sort: Literal["time", "short"] = "time", compare_to: str | None = None) -> str:
        """Look into a solve run. Call it several times, narrowing down, to find why a queue is short.

        Args:
            run_id: The solve run to read, e.g. "run_01".
            view: "coverage" is where and how badly: calls, required, scheduled, short, surplus and service level.
                "activity" is why: what the agents skilled for one queue are doing (on it, on break, on their
                other queue, at lunch, off shift, day off). "shifts" is what the optimizer chose: each shift's
                skill group, headcount, days, hours, breaks and queue blocks.
            by: Grouping levels, combined in order. coverage: queue (default), day, hour, interval.
                activity: day, hour (default), interval, group. Not used by shifts. Use interval only when half
                hour detail matters. An empty list gives one total row.
            queue: Queue id to filter to. Required for activity; for activity and shifts it selects the agents
                skilled for the queue.
            day: One day to filter to.
            start: First hour of the day to include, 8 to 19.
            end: Hour to stop before, 9 to 20.
            sort: coverage only: "short" puts the largest shortfall first.
            compare_to: coverage only: another run id, to show the change from it.
        """
        text = results.results_text(context, run_id, view, by, queue, day, start, end, sort, compare_to)
        await emit("status", results.status_line(run_id, view, by, queue, day, start, end, compare_to))
        return text

    @beta_async_tool
    async def show_chart(kind: Literal["summary", "coverage", "heatmap", "comparison", "schedule"], run_id: str, intro: str,
                         queue: str | None = None, day: Day | None = None,
                         start: int | None = None, end: int | None = None,
                         compare_to: str | None = None) -> str:
        """Show a chart to the user at this point in the reply. The filters mean the same as in get_results.

        Args:
            kind: "summary" is headline figures with service level by queue (by day for one queue, by hour for
                one queue and day). "coverage" is agents covered, short and surplus by hour; the user can switch
                queue and day. "heatmap" is short hours by day and hour, or by queue and hour when only a day is
                given. "comparison" is service level and short hours for two runs, broken down like summary. "schedule"
                is the shifts themselves: a half hour timeline of who works, breaks and lunches, with heads
                scheduled, plus a table of shift types; the user can switch queue and day.
            run_id: The solve run to chart, e.g. "run_01".
            intro: The paragraph the user reads directly above this chart, written to them: the finding it
                supports and what to look for. Markdown. This is the only place for text leading into the chart.
            queue: Queue id. For coverage, heatmap and schedule it is the opening selection.
            day: One day. For coverage, heatmap and schedule it is the opening selection.
            start: First hour of the day to include, 8 to 19.
            end: Hour to stop before, 9 to 20.
            compare_to: comparison only, and required for it: the earlier run to compare against.
        """
        chart = charts.build(context, kind, run_id, queue, day, start, end, compare_to)
        await emit("chart", {"intro": intro, "props": chart})
        return (f"The user now sees your intro with a {kind} chart of {run_id} under it. Don't repeat the intro. "
                f"Continue with another chart or close the reply.")

    @beta_async_tool
    async def query_status() -> str:
        """Get the current roster and the totals of recent solve runs."""
        runs = "\n".join(results.run_totals(context, r) for r in context.recent_solves()) or "No solves yet."
        return f"{_roster_text(context.roster)}\nRecent runs\n{runs}"

    return [run_solve, define_roster, get_results, show_chart, query_status]
