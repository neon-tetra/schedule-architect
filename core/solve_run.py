from pydantic import BaseModel, model_validator, ConfigDict
from core.frames import INTERVAL_SCHEMA, ROSTER_SCHEMA
import polars as pl

class SolveRun(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    run_id:    str
    label:     str
    roster:    pl.DataFrame
    # solver results, as build_and_solve returns them
    intervals: pl.DataFrame
    schedules: pl.DataFrame   # one row per shift and day
    contributions: pl.DataFrame   # one row per interval and shift that can cover its queue


    @model_validator(mode="after")
    def validate_frames(self):
        #assert df schemas
        assert self.intervals.schema.keys() == INTERVAL_SCHEMA.keys(), "Interval DataFrame schema mismatch."
        assert self.roster.schema.keys()    == ROSTER_SCHEMA.keys(),   "Roster DataFrame schema mismatch."
        return self
  