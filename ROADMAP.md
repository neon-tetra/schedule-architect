# Roadmap: results and charts

Goal: after each solve the agent starts from a coarse summary, drills into what looks wrong, and shows the user the same slice as a chart.

## Principles

- Simple and minimal: less code, clear over defensive.
- One source of truth: each run stores Polars DataFrames; text and charts are derived from them.
- Code does the arithmetic, the agent does the investigating, the prompt supplies the judgment.
- One step at a time, with a review after each. Unexpected structural changes are reviewed before they are made.

## Design

**Stored per run** (`SolveRun`)

Solver frames are stored as returned. How they are decoded, aggregated, extended (e.g. forecast calls) and presented is still to be discussed.

| Frame | One row per |
|---|---|
| `intervals` | day, slot, queue: forecast calls, demand, supply, shortfall |
| `schedules` | shift, day: every shift decision |
| `contributions` | day, slot, queue, shift: supply per agent and in total |
| `roster` | skill group: agent count |

**Tools**

| Tool | Returns |
|---|---|
| `run_solve(label)` | Queue totals (required, short, % unfilled, share of all shortfall, change from the previous run) and shortfall by day and queue |
| `get_results(run_id, status, queue?, day?, by?, compare_to?)` | A filtered table; `by` is gaps, hour, day or shift |
| `show_chart(kind, run_id, status, queue?, day?, compare_to?)` | A chart of the same slice; `kind` is coverage, heatmap, comparison or summary |
| `define_roster`, `query_status` | Unchanged |

- Results are pipe-delimited text with readable days and times, and state their units (agent half hours).
- `status` is a short note shown to the user, e.g. "Checking floral on Saturday".
- % unfilled is a share of staffing, not of calls dropped.

## Steps

1. **Store solver frames:** return coverage and shift frames through the solve subprocess and keep them on the run.
2. **Views:** agree what gets decoded and aggregated (shift times, forecast calls), then build it.
3. **Run summary:** the new `run_solve` result.
4. **Drill-down:** `get_results`, and status messages in the chat.
5. **Charts:** coverage first, then heatmap, comparison and summary, in the light theme; replaces `presentation/`.
6. **Words:** system prompt, welcome message, tool descriptions and error text, reviewed together. Try `medium` effort, and avoid narrating a step twice.
7. **Check and deploy:** a few questions with known answers, a full walkthrough, then a new image.

## Pinned

| Item | When |
|---|---|
| Supply scores a present agent as 2 (break 1), but shortfall subtracts it from demand in whole agents; the snapshot would need regenerating | Revisit before the demo video |
| Shifts per skill group is 2 (was 3 until commit `50d870d`); 3 means a larger model and a new snapshot | Revisit later |
| No shift covers 19:30–20:00 (latest ends 19:30, so `scheduler.py` keeps slots 16–38 of 16–39) | Revisit later |
| Change-based roster tool (`adjust_roster`) in place of `define_roster` | Medium priority |
| Message limit per passphrase | Before wider distribution |
| Keep more than five runs per session | With step 4 |
| Compaction or clearing old tool results | Only if sessions get long |
| Tie results to the service level target; surplus staffing view | Maybe |
