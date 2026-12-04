"""Views of a solve run, decoded and aggregated from its stored frames. Tool text and charts read these.

Each stored interval row covers a half hour; every quantity returned here is in agent hours.
"""
import polars as pl

from core.solve_run import SolveRun
from solver.erlang import ErlangC
from solver.pattern_model import SHAPE_LABELS
from solver.shift_patterns import EARLIEST_START_TIME_SLOT, SHIFT_LENGTH_SLOTS

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SLOT_HOURS = 0.5

# grouping level -> the column(s) it groups on, in sort order
LEVELS = {"queue": ["queue"], "day": ["day"], "hour": ["hour"], "interval": ["slot"],
          "group": ["primary_skill", "secondary_skill"]}

SHAPE = ["shift_family_id", "derivation"]
COHORT = ["primary_skill", "secondary_skill", "start_offset"]

ACTIVITIES = ["on_queue", "on_break", "other_queue", "unassigned", "lunch", "off_shift", "day_off"]


def clock(slot: int) -> str:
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
        frame = frame.with_columns(pl.col("hour").map_elements(lambda h: clock(h * 2), return_dtype=pl.Utf8))
    if "slot" in frame.columns:
        frame = (frame.with_columns(pl.col("slot").map_elements(clock, return_dtype=pl.Utf8))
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

def agent_states(run: SolveRun) -> pl.DataFrame:
    """One row per cohort, day and half hour: what its agents are doing, and for which queue.

    A cohort is the agents of one skill group with the same start time and the same shape that day, or the
    ones with the day off.
    """
    slots = run.intervals.select(pl.col("slot").unique().sort())
    people = run.agents.select("agent_id", *COHORT).unique()
    label = pl.col("label")
    return (people
        .join(pl.DataFrame({"day": range(len(DAYS))}), how="cross")
        # a day not worked has no shape
        .join(run.agents.select("agent_id", "day", *SHAPE), on=["agent_id", "day"], how="left")
        .group_by(*COHORT, "day", *SHAPE).agg(agents=pl.len())
        .join(slots, how="cross")
        .join(SHAPE_LABELS, on=SHAPE, how="left")
        .with_columns(position=pl.col("slot") - EARLIEST_START_TIME_SLOT - pl.col("start_offset"))
        .with_columns(label=pl.when(pl.col("shift_family_id").is_null()).then(None)
                              .when(pl.col("position").is_between(0, SHIFT_LENGTH_SLOTS - 1))
                              .then(pl.col("labels").list.get(pl.col("position").clip(0, SHIFT_LENGTH_SLOTS - 1)))
                              .otherwise(pl.lit("X")))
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
    states = agent_states(run).filter((pl.col("primary_skill") == queue) | (pl.col("secondary_skill") == queue))
    here, state = pl.col("assigned") == queue, pl.col("state")
    elsewhere = state.is_in(["work", "break"]) & ~here
    conditions = {
        "on_queue": (state == "work") & here,
        "on_break": (state == "break") & here,
        "other_queue": elsewhere,
        **{name: state == name for name in ["unassigned", "lunch", "off_shift", "day_off"]},
    }
    hours = pl.col("agents") * SLOT_HOURS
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
    return "; ".join(f"{clock(begin)}-{clock(stop)} {queue}" for queue, begin, stop in blocks)


def layout(shape: dict, start_offset: int, primary: str, secondary: str | None) -> dict:
    """A shape worked from a start time, as the times of its breaks and lunch and its queue blocks."""
    labels = SHAPE_LABELS.filter((pl.col("shift_family_id") == shape["shift_family_id"])
                                 & (pl.col("derivation") == shape["derivation"]))["labels"][0].to_list()
    begin = EARLIEST_START_TIME_SLOT + start_offset
    at = {label[:-1] if label != "L" else "L": begin + i for i, label in enumerate(labels)}
    return {"begin": begin, "labels": labels, "breaks": [at["R1"], at["R2"]], "lunch": at["L"],
            "blocks": _blocks(labels, begin, primary, secondary)}


def daily_shifts(run: SolveRun, queue: str | None = None) -> pl.DataFrame:
    """One row per skill group, start time, shape and day: how many agents work it."""
    worked = run.agents
    if queue is not None:
        worked = worked.filter((pl.col("primary_skill") == queue) | (pl.col("secondary_skill") == queue))
    return worked.group_by(*COHORT, *SHAPE, "day").agg(agents=pl.len()).sort(*COHORT, "day", *SHAPE)


def shifts(run: SolveRun, queue: str | None = None, day: str | None = None) -> pl.DataFrame:
    """The shifts in use. For one day, a row per start time and layout; for the week, a row per set of agents
    who share a start time and days off.

    Breaks and queue blocks can differ from day to day, so the week view shows each set's most common layout
    and how many layouts it uses.
    """
    daily = daily_shifts(run, queue)
    rows = []
    if day is not None:
        for row in daily.filter(pl.col("day") == DAYS.index(day)).iter_rows(named=True):
            shift = layout(row, row["start_offset"], row["primary_skill"], row["secondary_skill"])
            rows.append({
                "group": _group_name(row["primary_skill"], row["secondary_skill"]),
                "agents": row["agents"], "days": DAYS[row["day"]][:3],
                "hours": f"{clock(shift['begin'])}-{clock(shift['begin'] + SHIFT_LENGTH_SLOTS)}",
                "breaks": " ".join(clock(s) for s in shift["breaks"]), "lunch": clock(shift["lunch"]),
                "blocks": shift["blocks"]})
    else:
        worked = run.agents
        if queue is not None:
            worked = worked.filter((pl.col("primary_skill") == queue) | (pl.col("secondary_skill") == queue))
        by_agent = worked.group_by("agent_id", *COHORT).agg(pl.col("day").sort().alias("days"))
        cohorts = (worked.join(by_agent.select("agent_id", "days"), on="agent_id")
            .with_columns(week=pl.col("days").list.eval(pl.element().cast(pl.Utf8)).list.join("")))
        for key, cohort in cohorts.group_by([*COHORT, "week"], maintain_order=True):
            primary, secondary, start_offset, _ = key
            used = cohort.group_by(SHAPE).len().sort("len", *SHAPE, descending=[True, False, False])
            shift = layout(used.row(0, named=True), start_offset, primary, secondary)
            rows.append({
                "group": _group_name(primary, secondary),
                "agents": cohort["agent_id"].n_unique(),
                "days": " ".join(DAYS[d][:3] for d in cohort["days"][0]),
                "hours": f"{clock(shift['begin'])}-{clock(shift['begin'] + SHIFT_LENGTH_SLOTS)}",
                "breaks": " ".join(clock(s) for s in shift["breaks"]), "lunch": clock(shift["lunch"]),
                "blocks": shift["blocks"], "layouts": used.height})
    if not rows:
        raise ValueError("No shifts match")
    return pl.DataFrame(rows).sort("group", "hours", "days")
