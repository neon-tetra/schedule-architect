"""Solve results as text for the agent, and the status line the user sees while it looks."""
import polars as pl

from core import views
from core.scenario_context import ScenarioContext
from core.solve_run import SolveRun
from solver.erlang import ErlangC

MAX_ROWS = 100

DEFAULT_BY = {"coverage": ["queue"], "activity": ["hour"], "shifts": []}
ALLOWED_BY = {"coverage": {"queue", "day", "hour", "interval"},
              "activity": {"day", "hour", "interval", "group"},
              "shifts": set()}

NOTES = {
    "coverage": (f"Agent hours. service_level is the estimated % of calls answered within "
                 f"{ErlangC.ANSWER_WITHIN_SECONDS:.0f}s (target {ErlangC.TARGET_SL:.0%}); met_target is the % of "
                 f"queue half hours at or above target."),
    "activity": ("Agent hours of everyone skilled for the queue. scheduled coverage = on_queue + on_break / 2. "
                 "unassigned is a work block given to a secondary skill the agent doesn't have."),
    "shifts": ("Each break and lunch is a half hour starting at the time shown. Without a day filter, one row per set "
               "of agents sharing a start time and days off; breaks and blocks vary by day, so they show the most "
               "common layout and layouts counts how many are used. With a day, one row per start time and layout."),
}


def _table(frame: pl.DataFrame) -> str:
    text = frame.head(MAX_ROWS).write_csv(separator="|")
    if frame.height > MAX_ROWS:
        text += f"{frame.height - MAX_ROWS} more rows not shown: narrow the filters or group by fewer levels.\n"
    return text


def run_totals(context: ScenarioContext, run: SolveRun) -> str:
    total = views.coverage(run, context.profiles, by=[]).row(0, named=True)
    return (f"{run.run_id} '{run.label}': short {total['short']} of {total['required']} required agent hours, "
            f"service level {total['service_level']}%")


def run_summary(context: ScenarioContext, run: SolveRun) -> str:
    """The coarse result of a solve: queue totals, shortfall by day and queue, and the change from the run before."""
    by_queue = (views.coverage(run, context.profiles, by=["queue"])
                .with_columns(short_share=(pl.col("short") / pl.col("short").sum() * 100).fill_nan(0).round(1))
                .sort("short", descending=True))
    by_day = (views.coverage(run, context.profiles, by=["day", "queue"])
              .pivot(on="queue", index="day", values="short"))
    lines = [
        run_totals(context, run), "",
        f"{NOTES['coverage']} short_share is the queue's % of all short hours.",
        _table(by_queue),
        "Short agent hours by day and queue",
        _table(by_day),
    ]
    earlier = [other for other in context.recent_solves() if other.run_id != run.run_id]
    if earlier:
        previous = earlier[-1]
        lines += [
            f"Change from the previous run. {run_totals(context, previous)}",
            _change_note(run.run_id, previous.run_id),
            _table(views.coverage_change(run, previous, context.profiles, by=["queue"])),
        ]
    return "\n".join(lines)


def _change_note(run_id: str, other_id: str) -> str:
    return f"_before is {other_id}; _change is {run_id} minus {other_id}."


def results_text(context: ScenarioContext, run_id: str, view: str, by: list[str] | None, queue: str | None,
                 day: str | None, start: int | None, end: int | None, sort: str,
                 compare_to: str | None) -> str:
    """One view of one run, as get_results returns it."""
    run = context.get_run(run_id)
    context.check_queue(queue)
    by = DEFAULT_BY[view] if by is None else by

    if set(by) - ALLOWED_BY[view]:
        raise ValueError(f"The {view} view can group by {sorted(ALLOWED_BY[view]) or 'nothing'}")
    if view != "coverage" and (compare_to or sort != "time"):
        raise ValueError("compare_to and sort apply only to the coverage view")

    if view == "coverage":
        filters = dict(queue=queue, day=day, start=start, end=end)
        if compare_to:
            frame = views.coverage_change(run, context.get_run(compare_to), context.profiles, by, **filters)
        else:
            frame = views.coverage(run, context.profiles, by, **filters)
        if sort == "short":
            frame = frame.sort("short", descending=True, maintain_order=True)
    elif view == "activity":
        if queue is None:
            raise ValueError("The activity view needs a queue")
        frame = views.activity(run, queue, by, day=day, start=start, end=end)
    else:
        if start is not None or end is not None:
            raise ValueError("The shifts view filters by queue and day only")
        frame = views.shifts(run, queue=queue, day=day)

    notes = [NOTES[view]]
    if view == "shifts":
        notes.append(f"{frame['agents'].sum()} agents in all these rows; use this total, don't add them up.")
    if compare_to:
        notes.append(_change_note(run_id, compare_to))
    if "hour" in by and (end is None or end > 19):
        notes.append("The 19:00 hour covers 19:00-19:30 only.")
    if by and "day" not in by and day is None:
        notes.append("Rows total all seven days.")

    scope = ", ".join(filter(None, [queue, day, _hours(start, end)]))
    title = f"{run.run_id} '{run.label}' {view}" + (f" ({scope})" if scope else "")
    return "\n".join([title, " ".join(notes), _table(frame)])


def _hours(start: int | None, end: int | None) -> str | None:
    if start is None and end is None:
        return None
    return f"{8 if start is None else start:02d}:00-{f'{end:02d}:00' if end is not None else '19:30'}"


def status_line(run: str, view: str, by: list[str] | None, queue: str | None, day: str | None,
                start: int | None, end: int | None, compare_to: str | None) -> str:
    """What the user sees for a get_results call, e.g. "Checking Floral coverage by hour, Saturday (Initial Run)"."""
    subject = " ".join(filter(None, [queue and queue.replace("_", " ").title(), view]))
    levels = DEFAULT_BY[view] if by is None else by
    grouped = f" by {' and '.join(levels)}" if levels else ""
    scope = ", ".join(filter(None, [day, _hours(start, end)]))
    runs = f"{run} vs {compare_to}" if compare_to else run
    return f"Checking {subject}{grouped}" + (f", {scope}" if scope else "") + f" ({runs})"
