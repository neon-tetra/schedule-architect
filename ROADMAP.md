# Roadmap: results and charts

Goal: after each solve the agent starts from a coarse summary, drills into what looks wrong, and shows the user the same slice as a chart.

## Principles

- Simple and minimal: less code, clear over defensive.
- One source of truth: each run stores Polars DataFrames; text and charts are derived from them.
- Code does the arithmetic, the agent does the investigating, the prompt supplies the judgment.
- One step at a time, with a review after each. Unexpected structural changes are reviewed before they are made.

## Design

**Stored per run** (`SolveRun`)

Solver frames are stored as returned. Views (`core/views.py`) decode and aggregate them on request.

| Frame | One row per |
|---|---|
| `intervals` | day, slot, queue: forecast calls, demand, supply, shortfall |
| `agents` | agent, day worked: skill group, start time and shape |
| `roster` | skill group: agent count |

**Tools**

| Tool | Returns |
|---|---|
| `run_solve(label)` | Queue totals (calls, required, scheduled, short, surplus, service level, intervals meeting target) and shortfall by day and queue |
| `get_results(run_id, view, by?, queue?, day?, start?, end?, sort?, compare_to?)` | One view of one run, filtered and aggregated |
| `show_chart(kind, run_id, queue?, day?, start?, end?, compare_to?)` | A chart of the same slice; `kind` is summary, coverage, heatmap, comparison or schedule |
| `define_roster`, `query_status` | Unchanged |

| `view` | Answers | Returns | `by` options |
|---|---|---|---|
| `coverage` | Where and how badly? | calls, required, scheduled, short, surplus, service level, intervals meeting target | queue (default), day, hour, interval |
| `activity` | Why? | agents eligible for one queue: on it, on break, on their other queue, unassigned, at lunch, off shift, day off | day, hour (default), interval, group |
| `shifts` | What did the solver choose? | skill group, headcount, days, hours, breaks, lunch, queue blocks | none |

- The agent investigates with several calls; code does not surface causes.
- Time is shown by the hour and quantities in agent hours. `interval` gives half hours.
- Short and surplus are computed per queue and half hour, then summed, so they never net against each other.
- Service level is estimated with Erlang C on scheduled agents and weighted by calls.
- `activity` needs a queue. `compare_to` applies to `coverage`.
- Results are pipe-delimited text, capped in length. The chat shows a short status line written by code for each call.
- % unfilled is a share of staffing, not of calls dropped.

## Steps

Steps 1 to 6 are done.

1. **Store solver frames:** return coverage and shift frames through the solve subprocess and keep them on the run.
2. **Views:** coverage, activity and shifts.
3. **Run summary:** the new `run_solve` result.
4. **Drill-down:** `get_results`, and status messages in the chat.
5. **Charts:** a custom React element (`public/elements/Chart.jsx`) fed by `core/charts.py`, in the light theme. Colors and formatting get a later pass.
6. **Words:** system prompt, welcome message, tool descriptions and error text, reviewed together. The prompt casts the agent as a tour guide, `show_chart` carries each chart's lead-in text, and effort is `medium`.
7. **Check and deploy:** a few questions with known answers, a full walkthrough, then a new image.

A working video demo is recorded and distributed after these steps, before the model rewrite.

## After this roadmap

- **Separate solve containers:** run solves outside the app (design and benchmark below).
- **Model rewrite.** An edited roster starts from a poor repaired warm start and can still be improving at the time limit, while the default roster replays a one hour snapshot, so edits can look worse than they are. To address there:
  - a warm start that stays feasible when headcounts change;
  - the cost of presolve (about 30 of the 120 seconds);
  - the limit of two shifts per skill group, which means added skills don't strictly add options;
  - lower bounds too weak to show how good a schedule is.

## Solve containers

**Design.** One Azure Container Instance (8 vCPU, 16 GB, 8 solver workers) runs `solver.worker`. It is requested when a visitor's chat opens (after login), kept alive by their messages, shared by all sessions, billed only while running (about $0.008 a minute at list price), and exits after 5 idle minutes. The solver limit is 90 s with this backend (60 s until 2026-12-05) and 120 s locally (`SOLVER_TIME_LIMIT` overrides). One worker, because the subscription allows 10 Container Instances cores per region; one per session needs a quota increase.

**Benchmark, 2026-11-29.** Short agent hours with a 120 s limit, two runs each, on a Container Instance:

| Roster | Size | At 60 s | At 120 s | Peak resident memory |
|---|---|---|---|---|
| Starting | 4 vCPU, 6 workers | 310, 310 | 310, 310 | 5.5 GB |
| Starting | 8 vCPU, 8 workers | 310, 310 | 310, 310 | 6.5 GB |
| Cross-train 3 to floral | 4 vCPU, 6 workers | 642.5, 693.25 | 290.25, 311.75 | 5.6 GB |
| Cross-train 3 to floral | 8 vCPU, 8 workers | 290.75, 290.75 | 290.25, 286.75 | 6.6 GB |

Search starts about 17.5 s in at either size, and the container took about 64 s from request to running. The development machine (5.9 GB usable) gave 629.5 on the cross-training roster, so don't judge solve quality there.

**Live** since 2026-11-29. The web app (0.5 vCPU / 1 GiB) and the worker both stop when unused.

**To do**

- Hardware survey, 2026-12-05 (Central US quota is now 32 cores): 16 cores gave 10-25% fewer hours short on cold solves but nothing on the saved-start path the app uses, and 2 of 3 saved-start runs at 16 workers on one roster crashed OR-tools (`Check failed: heuristics.fixed_search != nullptr`, at the time limit). Stay at 8 cores and 8 workers. With the saved start, 90 s beat 60 s by about 2-7% (medians).
- The strongest guarantee that adding staff never looks worse is a hint carried over from the previous run (not built).
- Replacing an exited worker mid-session is checked only against the pretend Azure.
- Session limits that survive a restart (solve counts reset when the app sleeps).
- The app reaches the worker over plain HTTP with a one-off token; add TLS or private networking if the data ever matters.

## After V1

1. Done: the starting roster's solved frames are saved in the repo and load as `run_0`, so the tour opens with charts and no wait. The prompt, welcome message and buttons are rewritten for visitors new to call centers.
2. Make service level and cost the focus of summaries, charts and the prompt. Roster cost belongs in the summary chart.
   - Scenario redesign (next release): demand curves so that photo tracks account services and floral tracks online orders, making the best fix a change in which skills sit on which primary queue. Needs a cold-versus-hinted check of the fix and probably a second saved solution.
   - Contact link and landing page context; stream the welcome message.
3. Record the demo video.
4. Model rewrite (above), including breaks that fall at the same time for everyone on a shift.
5. Chart colors, Chainlit logo and theming, the C4 diagram.

## Pinned

| Item | When |
|---|---|
| Shifts per skill group is 2 (was 3 until commit `50d870d`); 3 means a larger model and a new snapshot | With the model rewrite |
| No shift covers 19:30–20:00 (latest ends 19:30, so `pattern_model.py` keeps slots 16–38 of 16–39) | Revisit later |
| Change-based roster tool (`adjust_roster`) in place of `define_roster` | Medium priority |
| Message limit per passphrase | Before wider distribution |
| Compaction or clearing old tool results | Only if sessions get long |
| Roster cost beside run comparisons | Maybe |
| Weight the solver's shortfall by its service level cost | If the two often disagree; with the model rewrite |
| Seed the pattern model from an LP relaxation: solve with fractional agent counts (about 3 s, proven floor of 134 h on the starting roster), round to a legal schedule, pass as a hint. Untested; rounding may cost a lot at these small headcounts, and CP-SAT already uses its own LP internally. Needs LP support in dfor first, not an ad hoc script on the server | After the pattern model is live, if pure CP-SAT still converges too slowly |
