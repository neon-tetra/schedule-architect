"""Data for the chart element (public/elements/Chart.jsx), built from the same views as the agent's tables."""
import polars as pl

from core import views
from core.scenario_context import ScenarioContext
from core.solve_run import SolveRun
from solver.erlang import ErlangC

ALL = "all"  # the "all queues" choice
WEEK = "week"
TARGET = ErlangC.TARGET_SL * 100


def _queue_names(profiles: pl.DataFrame) -> dict[str, str]:
    return dict(profiles.select("id", "name").iter_rows())


def _scope(names: dict, queue: str | None, day: str | None, start: int | None, end: int | None) -> str:
    parts = [names[queue] if queue else "All queues", day or "all week"]
    if start is not None or end is not None:
        parts.append(f"{8 if start is None else start:02d}:00 to {'19:30' if end is None else f'{end:02d}:00'}")
    return ", ".join(parts)


def _hour_label(hour: str) -> str:
    return hour[:2]


def _bucket_hours(hour: str) -> float:
    return 0.5 if hour == "19:00" else 1.0  # no shift covers 19:30 to 20:00


def _breakdown(queue: str | None, day: str | None) -> str:
    """The level that is still open once the filters are applied."""
    if queue is None:
        return "queue"
    return "day" if day is None else "hour"


def _breakdown_name(names: dict, level: str, value: str) -> str:
    return names[value] if level == "queue" else value


def coverage(context: ScenarioContext, run: SolveRun, queue=None, day=None, start=None, end=None) -> dict:
    """Average agents covered, short and surplus by hour, for every queue and day, so the user can switch."""
    names = _queue_names(context.profiles)
    slices = {}
    for queue_id in [None, *names]:
        filters = dict(queue=queue_id, start=start, end=end)
        for by_day, day_count in ((False, len(views.DAYS)), (True, 1)):
            levels = ["day"] if by_day else []
            hourly = views.coverage(run, context.profiles, [*levels, "hour"], **filters)
            totals = views.coverage(run, context.profiles, levels, **filters)
            for total in totals.iter_rows(named=True):
                key_day = total["day"] if by_day else WEEK
                hours = hourly.filter(pl.col("day") == key_day) if by_day else hourly
                slices[f"{queue_id or ALL}|{key_day}"] = {
                    "short": total["short"],
                    "required": total["required"],
                    "service_level": total["service_level"],
                    "rows": [{
                        "label": _hour_label(row["hour"]),
                        "covered": (row["required"] - row["short"]) / (day_count * _bucket_hours(row["hour"])),
                        "short": row["short"] / (day_count * _bucket_hours(row["hour"])),
                        "surplus": row["surplus"] / (day_count * _bucket_hours(row["hour"])),
                    } for row in hours.iter_rows(named=True)],
                }
    return {
        "kind": "coverage",
        "queues": [{"id": ALL, "name": "All queues"}, *({"id": i, "name": n} for i, n in names.items())],
        "days": [{"id": WEEK, "name": "Week"}, *({"id": d, "name": d[:3]} for d in views.DAYS)],
        "queue": queue or ALL,
        "day": day or WEEK,
        "slices": slices,
    }


def heatmap(context: ScenarioContext, run: SolveRun, queue=None, day=None, start=None, end=None) -> dict:
    """Short agent hours by hour: queue by hour for one day, otherwise day by hour for each queue."""
    names = _queue_names(context.profiles)

    def grid(table: pl.DataFrame, key: str, order: list[str], label) -> dict:
        columns = table["hour"].unique().sort().to_list()
        cells = {(row[key], row["hour"]): row for row in table.iter_rows(named=True)}
        return {
            "columns": [_hour_label(h) for h in columns],
            "rows": [{"id": item, "name": label(item),
                      "cells": [{k: cells[item, h][k] for k in ("short", "required", "scheduled")} for h in columns]}
                     for item in order],
        }

    if day is not None and queue is None:
        grids = {d: grid(views.coverage(run, context.profiles, ["queue", "hour"], day=d, start=start, end=end),
                         "queue", list(names), names.get)
                 for d in views.DAYS}
        tabs, selected, highlight = [{"id": d, "name": d[:3]} for d in views.DAYS], day, None
        title = "Short agent hours by queue and hour"
    else:
        grids = {q or ALL: grid(views.coverage(run, context.profiles, ["day", "hour"], queue=q, start=start, end=end),
                                "day", views.DAYS, lambda d: d[:3])
                 for q in [None, *names]}
        tabs = [{"id": ALL, "name": "All queues"}, *({"id": i, "name": n} for i, n in names.items())]
        selected, highlight = queue or ALL, day
        title = "Short agent hours by day and hour"
    return {"kind": "heatmap", "title": title, "tabs": tabs, "selected": selected, "highlight": highlight,
            "selector": "tabs" if tabs[0]["id"] in views.DAYS else "menu", "grids": grids}


def comparison(context: ScenarioContext, run: SolveRun, before: SolveRun, queue=None, day=None,
               start=None, end=None) -> dict:
    """Short hours and service level of two runs, broken down by whatever the filters leave open."""
    names = _queue_names(context.profiles)
    level = _breakdown(queue, day)
    filters = dict(queue=queue, day=day, start=start, end=end)

    def rows(by: list[str]) -> list[dict]:
        return list(views.coverage_change(run, before, context.profiles, by, **filters).iter_rows(named=True))

    def point(name: str, row: dict) -> dict:
        return {"name": name, "short_before": row["short_before"], "short": row["short"],
                "service_level_before": row["service_level_before"], "service_level": row["service_level"]}

    return {
        "kind": "comparison",
        "title": f"What changed: {_scope(names, queue, day, start, end)}",
        "before": before.label,
        "after": run.label,
        "target": TARGET,
        "total": point("Total", rows([])[0]),
        "rows": [point(_breakdown_name(names, level, row[level]), row) for row in rows([level])],
    }


def summary(context: ScenarioContext, run: SolveRun, queue=None, day=None, start=None, end=None) -> dict:
    """Headline figures, and service level broken down by whatever the filters leave open."""
    names = _queue_names(context.profiles)
    level = _breakdown(queue, day)
    filters = dict(queue=queue, day=day, start=start, end=end)
    total = views.coverage(run, context.profiles, [], **filters).row(0, named=True)
    table = views.coverage(run, context.profiles, [level], **filters)
    return {
        "kind": "summary",
        "title": _scope(names, queue, day, start, end),
        "run": run.label,
        "target": TARGET,
        "total": {k: total[k] for k in ("service_level", "short", "required", "met_target", "calls")},
        "level": level,
        "rows": [{"name": _breakdown_name(names, level, row[level]),
                  "service_level": row["service_level"], "short": row["short"]}
                 for row in table.iter_rows(named=True)],
    }


def schedule(context: ScenarioContext, run: SolveRun, queue=None, day=None, start=None, end=None) -> dict:
    """Every shift in use, half hour by half hour: who is scheduled, on which queue, and when they break.

    Half hours rather than hours, so breaks and lunches stay visible. A shift is a skill group, a start time and a
    break layout; it covers the days on which that many agents work it. Cell codes: P or S working the primary or
    secondary queue, U work with no queue, lower case the same during a break, L lunch, empty off shift.
    """
    names = _queue_names(context.profiles)
    slots = [s for s in run.intervals["slot"].unique().sort().to_list()
             if (start is None or s >= start * 2) and (end is None or s < end * 2)]
    if not slots:
        raise ValueError("No intervals match; the schedule covers 08:00 to 19:30")

    shifts = []
    daily = views.daily_shifts(run)
    # the same shift on several days with the same number of agents is one entry
    for key, rows in daily.group_by([*views.COHORT, *views.SHAPE, "agents"], maintain_order=True):
        primary, secondary, start_offset, family, derivation, agents = key
        shape = views.layout({"shift_family_id": family, "derivation": derivation}, start_offset, primary, secondary)
        worked = set(rows["day"])
        pattern = dict(zip(range(shape["begin"], shape["begin"] + len(shape["labels"])), shape["labels"]))

        def code(label: str | None) -> str:
            if label is None:
                return ""
            if label == "L":
                return "L"
            assigned = "P" if label.endswith("A") else "S" if secondary else "U"
            return assigned.lower() if label.startswith("R") else assigned

        shifts.append({
            "primary": primary,
            "secondary": secondary,
            "agents": agents,
            "days": [d in worked for d in range(len(views.DAYS))],
            "from": views.clock(shape["begin"]),
            "to": views.clock(shape["begin"] + len(shape["labels"])),
            "breaks": [views.clock(s) for s in shape["breaks"]],
            "lunch": [views.clock(shape["lunch"])],
            "cells": [code(pattern.get(s)) for s in slots],
        })

    shifts.sort(key=lambda s: (s["from"], s["primary"], s["secondary"] or "", s["cells"]))
    return {
        "kind": "schedule",
        "queues": [{"id": ALL, "name": "All queues"}, *({"id": i, "name": n} for i, n in names.items())],
        "days": views.DAYS,
        "queue": queue or ALL,
        "day": day or views.DAYS[0],
        "times": [views.clock(s) for s in slots],
        "shifts": shifts,
    }


def build(context: ScenarioContext, kind: str, run_id: str, queue: str | None = None, day: str | None = None,
          start: int | None = None, end: int | None = None, compare_to: str | None = None) -> dict:
    """Props for one chart; the filters mean the same as in get_results."""
    run = context.get_run(run_id)
    context.check_queue(queue)
    if (kind == "comparison") != bool(compare_to):
        raise ValueError("compare_to is required for a comparison chart and applies only to it")
    filters = dict(queue=queue, day=day, start=start, end=end)
    if kind == "comparison":
        return comparison(context, run, context.get_run(compare_to), **filters)
    builders = {"coverage": coverage, "heatmap": heatmap, "summary": summary, "schedule": schedule}
    props = builders[kind](context, run, **filters)
    return {**props, "run": run.label}
