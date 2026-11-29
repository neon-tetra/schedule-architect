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
| `intervals` | 966 x 7 | day, slot, skill, calls, demand (agents), supply and shortfall (2 per working agent, 1 on break) |
| `schedules` | 112 x 12 | one row per shift and day: skills, agent counts, ids, shift codes, working day |
| `contributions` | 4508 x 6 | day, slot, skill, schedule_id, per_agent (0, 1 or 2), supply (per_agent x agents on the shift) |

Shift family, variant and start offset are codes; `solver/shift_patterns.py` maps them to work, break and lunch blocks.

## Verified, 2026-11-29

- One solve of the default roster through `solve_in_subprocess` returned the shapes above. `contributions` sums to `intervals.supply`, shortfall equals `max(2 * demand - supply, 0)`, and every skill group's headcount is assigned.
- That run: feasible, shortfall 1240 of 6298 required half-agent units (19.7%).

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
