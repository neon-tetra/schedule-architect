"""Views of a solve run, decoded and aggregated from its stored frames. Tool text and charts read these.

Each stored interval row covers a half hour; every quantity returned here is in agent hours.
"""
import polars as pl

from core.solve_run import SolveRun
from solver.erlang import ErlangC
from solver.shift_patterns import EARLIEST_START_TIME_SLOT, PAD, SHIFT_LENGTH_SLOTS, pattern_menu

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SLOT_HOURS = 0.5

# grouping level -> the column(s) it groups on, in sort order
LEVELS = {"queue": ["queue"], "day": ["day"], "hour": ["hour"], "interval": ["slot"],
          "group": ["primary_skill", "secondary_skill"]}

# a pattern's labels don't depend on the skill view, so one view is enough to decode a shift
PATTERN_LABELS = pattern_menu.filter(pl.col("skill_view") == 0).select("pattern_id", "labels")

ACTIVITIES = ["on_queue", "on_break", "other_queue", "unassigned", "lunch", "off_shift", "day_off"]


def _clock(slot: int) -> str:
    return f"{slot // 2:02d}:{slot % 2 * 30:02d}"


def _group_name(primary: str, secondary: str | None) -> str:
    return f"{primary}+{secondary}" if secondary else primary


def _filtered(frame: pl.DataFrame, day: str | None, start: int | None, end: int | None) -> pl.DataFrame:
    """start and end are hours of the day; end is exclusive."""
    if day is not None:
        frame = frame.filter(pl.col("day") == DAYS.index(day))
    if start is not None:
        frame = frame.filter(pl.col("slot") >= start * 2)
    if end is not None:
        frame = frame.filter(pl.col("slot") < end * 2)
    if frame.is_empty():
        raise ValueError("No intervals match; the schedule covers 08:00 to 19:30")
    return frame.with_columns(hour=pl.col("slot") // 2)


def _aggregate(frame: pl.DataFrame, by: list[str], aggregations: list[pl.Expr]) -> pl.DataFrame:
    keys = [column for level in by for column in LEVELS[level]]
    if not keys:
        return frame.select(aggregations)
    return frame.group_by(keys).agg(aggregations).sort(keys, nulls_last=True)


def _readable(frame: pl.DataFrame) -> pl.DataFrame:
    """Key columns as day names, clock times and skill group names."""
    if "day" in frame.columns:
        frame = frame.with_columns(pl.col("day").replace_strict(dict(enumerate(DAYS)), return_dtype=pl.Utf8))
    if "hour" in frame.columns:
        frame = frame.with_columns(pl.col("hour").map_elements(lambda h: _clock(h * 2), return_dtype=pl.Utf8))
    if "slot" in frame.columns:
        frame = (frame.with_columns(pl.col("slot").map_elements(_clock, return_dtype=pl.Utf8))
                 .rename({"slot": "interval"}))
    if "primary_skill" in frame.columns:
        names = [_group_name(p, s) for p, s in frame.select("primary_skill", "secondary_skill").iter_rows()]
        frame = frame.select(pl.Series("group", names), pl.exclude("primary_skill", "secondary_skill"))
    return frame


# ── coverage: where and how badly ────────────────────────────────────────────

def _coverage_intervals(run: SolveRun, profiles: pl.DataFrame) -> pl.DataFrame:
    """One row per day, half hour and queue. Short and surplus are taken here, before any summing."""
    handle_time = dict(profiles.select("id", "aht_seconds").iter_rows())
    agents = pl.col("supply") / 2  # the solver counts a working agent as 2
    return (run.intervals
        .rename({"skill": "queue"})
        .with_columns(
            required=pl.col("demand") * SLOT_HOURS,
            scheduled=agents * SLOT_HOURS,
            short=pl.col("shortfall") / 2 * SLOT_HOURS,
            surplus=(agents - pl.col("demand")).clip(lower_bound=0) * SLOT_HOURS,
            service_level=pl.struct("queue", "calls", "supply").map_elements(
                lambda row: ErlangC.achieved_service_level(row["calls"], handle_time[row["queue"]], row["supply"] / 2),
                return_dtype=pl.Float64))
        # tolerance for float error when a queue is staffed exactly to the target
        .with_columns(met_target=pl.col("service_level") >= ErlangC.TARGET_SL - 1e-9))


def coverage(run: SolveRun, profiles: pl.DataFrame, by: list[str], queue: str | None = None,
             day: str | None = None, start: int | None = None, end: int | None = None) -> pl.DataFrame:
    """Staffing against requirement, grouped by any of queue, day, hour, interval."""
    frame = _coverage_intervals(run, profiles)
    if queue is not None:
        frame = frame.filter(pl.col("queue") == queue)
    result = _aggregate(_filtered(frame, day, start, end), by, [
        pl.col("calls").sum().round(0).cast(pl.Int64),
        pl.col("required", "scheduled", "short", "surplus").sum().round(2),
        # service level is weighted by calls; met_target is the share of queue half hours at or above target
        ((pl.col("service_level") * pl.col("calls")).sum() / pl.col("calls").sum() * 100).round(1)
            .alias("service_level"),
        (pl.col("met_target").mean() * 100).round(1).alias("met_target"),
    ])
    return _readable(result)


def coverage_change(run: SolveRun, other: SolveRun, profiles: pl.DataFrame, by: list[str], **filters) -> pl.DataFrame:
    """Coverage of another run and this one side by side, with the change (run minus other)."""
    now = coverage(run, profiles, by, **filters)
    before = coverage(other, profiles, by, **filters)
    keys = now.columns[:now.columns.index("calls")]
    joined = (now.join(before, on=keys, how="left", suffix="_before", maintain_order="left") if keys
              else now.join(before, how="cross", suffix="_before"))
    changed = ["scheduled", "short", "service_level", "met_target"]
    return joined.select(
        *keys, "required",
        *[expr for name in changed
          for expr in (f"{name}_before", name,
                       (pl.col(name) - pl.col(f"{name}_before")).round(2).alias(f"{name}_change"))])


# ── activity: what the agents who could cover a queue are doing ──────────────

def _agent_states(run: SolveRun) -> pl.DataFrame:
    """One row per used shift template, day and half hour: what its agents are doing, and for which queue."""
    slots = run.intervals.select(pl.col("slot").unique().sort())
    label = pl.col("label")
    return (run.schedules
        .filter(pl.col("schedule_agent_count_var") > 0)
        .join(slots, how="cross")
        .with_columns(pattern_id=pl.col("shift_family_var") * 16 + pl.col("shift_derivation_var"),
                      position=pl.col("slot") - pl.col("shift_start_offset_var") - EARLIEST_START_TIME_SLOT + PAD)
        .join(PATTERN_LABELS, on="pattern_id")
        .with_columns(label=pl.when(pl.col("schedule_day_active_var") == 1)
                              .then(pl.col("labels").list.get(pl.col("position"))))
        # labels are like W1A or R2B: the last letter is the primary (A) or secondary (B) skill
        .with_columns(assigned=pl.when(label.str.ends_with("A")).then("primary_skill")
                                 .when(label.str.ends_with("B")).then("secondary_skill"))
        .with_columns(state=pl.when(label.is_null()).then(pl.lit("day_off"))
                              .when(label == "X").then(pl.lit("off_shift"))
                              .when(label == "L").then(pl.lit("lunch"))
                              .when(pl.col("assigned").is_null()).then(pl.lit("unassigned"))
                              .when(label.str.starts_with("R")).then(pl.lit("break"))
                              .otherwise(pl.lit("work"))))


def activity(run: SolveRun, queue: str, by: list[str], day: str | None = None,
             start: int | None = None, end: int | None = None) -> pl.DataFrame:
    """Agent hours of everyone skilled for the queue, split by what they were doing.

    on_break is a break taken during this queue's work, and covers it at half rate, so
    coverage's scheduled = on_queue + on_break / 2. unassigned is a work block given to a
    secondary skill the agent doesn't have.
    """
    states = _agent_states(run).filter((pl.col("primary_skill") == queue) | (pl.col("secondary_skill") == queue))
    here, state = pl.col("assigned") == queue, pl.col("state")
    elsewhere = state.is_in(["work", "break"]) & ~here
    conditions = {
        "on_queue": (state == "work") & here,
        "on_break": (state == "break") & here,
        "other_queue": elsewhere,
        **{name: state == name for name in ["unassigned", "lunch", "off_shift", "day_off"]},
    }
    hours = pl.col("schedule_agent_count_var") * SLOT_HOURS
    result = _aggregate(_filtered(states, day, start, end), by, [
        hours.sum().alias("eligible"),
        *[hours.filter(conditions[name].fill_null(False)).sum().alias(name) for name in ACTIVITIES],
    ])
    return _readable(result)


# ── shifts: what the solver chose ────────────────────────────────────────────

def _blocks(labels: list[str], first_slot: int, primary: str, secondary: str | None) -> str:
    """The shift's work as time ranges by queue; a break stays inside its block, lunch splits blocks."""
    queues = {"A": primary, "B": secondary or "unassigned"}
    blocks: list[list] = []  # [queue, first slot, end slot]
    for slot, label in enumerate(labels, start=first_slot):
        if label == "L":
            continue
        queue = queues[label[-1]]
        if blocks and blocks[-1][0] == queue and blocks[-1][2] == slot:
            blocks[-1][2] = slot + 1
        else:
            blocks.append([queue, slot, slot + 1])
    return "; ".join(f"{_clock(begin)}-{_clock(stop)} {queue}" for queue, begin, stop in blocks)


def shifts(run: SolveRun, queue: str | None = None, day: str | None = None) -> pl.DataFrame:
    """One row per used shift template: who is on it, when, and which queues it covers."""
    used = run.schedules.filter(pl.col("schedule_agent_count_var") > 0)
    if queue is not None:
        used = used.filter((pl.col("primary_skill") == queue) | (pl.col("secondary_skill") == queue))
    labels_by_pattern = dict(PATTERN_LABELS.iter_rows())

    rows = []
    for template in used.partition_by("schedule_id", maintain_order=True):
        first = template.row(0, named=True)
        working = template.filter(pl.col("schedule_day_active_var") == 1)["day"].sort().to_list()
        if day is not None and DAYS.index(day) not in working:
            continue
        pattern = first["shift_family_var"] * 16 + first["shift_derivation_var"]
        labels = labels_by_pattern[pattern][PAD:PAD + SHIFT_LENGTH_SLOTS]
        begin = EARLIEST_START_TIME_SLOT + first["shift_start_offset_var"]
        at = {label[:-1] if label != "L" else "L": begin + i for i, label in enumerate(labels)}
        rows.append({
            "group": _group_name(first["primary_skill"], first["secondary_skill"]),
            "agents": first["schedule_agent_count_var"],
            "days": " ".join(DAYS[d][:3] for d in working),
            "hours": f"{_clock(begin)}-{_clock(begin + SHIFT_LENGTH_SLOTS)}",
            "breaks": f"{_clock(at['R1'])} {_clock(at['R2'])}",
            "lunch": _clock(at["L"]),
            "blocks": _blocks(labels, begin, first["primary_skill"], first["secondary_skill"]),
        })
    if not rows:
        raise ValueError("No shifts match")
    return pl.DataFrame(rows)
