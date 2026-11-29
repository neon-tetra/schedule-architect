# Handoff, 2026-11-28

## Where things stand

- **Branch:** `results-and-charts`. It also carries the landing page tagline commit, which is not on `origin/main`, so the live page does not show the tagline until it is merged.
- **Plan:** `ROADMAP.md` (design, steps, pinned items).
- **Done:** step 1. `build_and_solve` returns `intervals` and `schedules`; both cross the solve subprocess and are stored on `SolveRun` with `roster`.
- **App:** shut down (all Azure revisions inactive). The deployed image predates this branch.

## Stored per run

| Frame | Shape on the default roster | Contents |
|---|---|---|
| `roster` | 8 x 3 | primary_skill, secondary_skill, count |
| `intervals` | 966 x 6 | day, slot, skill, demand, supply, shortfall |
| `schedules` | 112 x 12 | one row per shift and day: skills, agent counts, ids, shift codes, working day |

Shift family, variant and start offset are codes; `solver/shift_patterns.py` maps them to work, break and lunch blocks.

## Not yet verified

- No full solve has run since step 1. Pushing the branch runs `pytest` in GitHub Actions, which covers `build_and_solve` but not the subprocess handoff in `solver/job.py`.
- Next check: one solve through `solve_in_subprocess`, printing the shapes of the returned frames.

## Next: views (to be discussed before code)

What to decode, aggregate and add, and how to present it to the agent and the user. Direction agreed so far:

- A coarse summary after each solve: queue totals, and shortfall by day and queue.
- A drill-down tool with filters, and a chart tool taking the same filters.
- A short status message per tool call, shown to the user.
- Charts in the light theme, replacing `presentation/`.

Open: how much code precomputes versus how much the agent works out by drilling down.

## Restoring the app

```
az containerapp revision activate --name schedule-architect --resource-group schedule-architect-rg --revision schedule-architect--0000005
```

Use `deactivate` with the same arguments when finished. It has not been seen to scale to zero on its own.
