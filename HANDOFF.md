# Handoff, 2026-11-29

## Where things stand

- **Branch:** `results-and-charts`, merged to `main`.
- **App:** shut down. Image `v6`, revision `schedule-architect--0000006`, deployed 2026-11-29.
- **Plan:** `ROADMAP.md` (design, steps, pinned items).
- **Done:** roadmap steps 1 to 6: stored frames, views, run summary, drill-down, charts and the tour guide prompt.
- **In progress:** solve containers. The code is written and checked against a pretend Azure, with one real solve through the worker; it has never created a real container. See `ROADMAP.md`.
- **Next:** test it against Azure, then the model rewrite, then the demo video.
- **Known problem:** edited rosters can solve badly on small machines. In the cloud benchmark the 629.5 hour cross-training result became about 290.
- **Pending polish:** chart colors and formatting, Chainlit's logo, avatar and button colors, and `docs/C4_container.png` (its `.puml` source is current).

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

## Views and drill-down

- `core/views.py` builds coverage, activity and shifts; `agent/results.py` turns them into text, the run summary and status lines. `get_results` is registered in `agent/tools.py`.
- Checked against one saved solve: activity reconciles with coverage, activity states add up to eligible headcount, and total shortfall matches the stored frame.
- A turn allows 25 tool iterations and a session keeps 20 runs.

## Live session, 2026-11-29

- Both solves, the status lines and `get_results` worked.
- The agent used only the `coverage` view, yet stated causes. The tour guide prompt now asks it to check `activity` and `shifts` first.
- Adding six secondary skills gave a worse result (1282 against 1240, still falling at the time limit). See the model rewrite notes in `ROADMAP.md`.

## Restoring the app

```
az containerapp revision activate --name schedule-architect --resource-group schedule-architect-rg --revision schedule-architect--0000006
```

Use `deactivate` with the same arguments when finished. It has not been seen to scale to zero on its own.
