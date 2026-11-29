import polars as pl

from core.solve_run import SolveRun
from core.frames import QUEUE_PROFILE_SCHEMA, ROSTER_SCHEMA
from solver.erlang import ErlangC

MAX_SOLVE_HISTORY = 20

class ScenarioContext:

    def __init__(self, profiles: pl.DataFrame, roster: pl.DataFrame):
        assert set(profiles.schema.keys()) == QUEUE_PROFILE_SCHEMA.keys(), "QueueProfile DataFrame schema mismatch."
        assert set(roster.schema.keys())   == ROSTER_SCHEMA.keys(), "Roster DataFrame schema mismatch."
        self.profiles = profiles
        self.roster   = roster
        self._solves: list[SolveRun] = []
        self._run_counter = 0

    # ── Roster ────────────────────────────────────────────────────────────────

    def update_roster(self, roster: pl.DataFrame):
        self.roster = roster

    # ── Solves ────────────────────────────────────────────────────────────────

    def next_run_id(self) -> str:
        self._run_counter += 1
        return f"run_{self._run_counter:02d}"

    def add_solve(self, result: SolveRun):
        self._solves.append(result)
        if len(self._solves) > MAX_SOLVE_HISTORY:
            self._solves.pop(0)

    def recent_solves(self) -> list[SolveRun]:
        return list(self._solves)

    def get_run(self, run_id: str) -> SolveRun:
        runs = {run.run_id: run for run in self._solves}
        if run_id not in runs:
            raise ValueError(f"Unknown run id '{run_id}'; available runs are {list(runs) or 'none yet'}")
        return runs[run_id]

    def check_queue(self, *queues: str | None):
        known = set(self.profiles["id"])
        unknown = {q for q in queues if q} - known
        if unknown:
            raise ValueError(f"Unknown queue ids {sorted(unknown)}; valid ids are {sorted(known)}")

    # ── Dynamic prompt content ────────────────────────────────────────────────

    def get_detailed_summary(self) -> str:
        # Subject to change: results still need to be tied to the service level target.
        queues = self.profiles.select("id", "weekly_volume", "aht_seconds", "monthly_cost")
        roster = self.roster.with_columns(pl.col("secondary_skill").fill_null("none"))
        return "\n".join([
            "## Service Level Target",
            f"{ErlangC.TARGET_SL:.0%} of calls answered within {ErlangC.ANSWER_WITHIN_SECONDS:.0f} seconds, "
            f"with {ErlangC.SHRINKAGE:.0%} shrinkage.",
            "",
            "## Queues",
            queues.write_csv(separator="|"),
            f"## Starting Roster ({self.roster['count'].sum()} agents)",
            roster.write_csv(separator="|"),
        ])
