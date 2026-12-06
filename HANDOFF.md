# Handoff, 2026-11-29

## Where things stand

- **Branch:** `main`. **App:** live, image `v9.5` (session end, session logging, failed-turn message, stray text after the buttons dropped; effort back to medium after high effort produced runaway first replies), revision `schedule-architect--v9-5-retry-and-cache-logs`, deployed 2026-12-05. `v9.1` (revision `schedule-architect--v9-1-high-effort`) ran at high effort and should not be restored; `v9` and `v8` (revision `schedule-architect--0000007`) are before it.
- **Plan:** `ROADMAP.md` (design, steps, pinned items).
- **Done:** roadmap steps 1 to 6 (stored frames, views, run summary, drill-down, charts, tour guide prompt) and solve containers.
- **Next:** see "After V1" in `ROADMAP.md`.
- **Pending polish:** chart colors and formatting, Chainlit's logo, avatar and button colors, and `docs/C4_container.png` (its `.puml` source is current).

## Deployment

The app logs each session as `[agent <id>]` lines (visitor message, each step's tool calls and text, tool errors, failures). Read them with `az monitor log-analytics query -w <customerId>` on `ContainerAppConsoleLogs_CL`.

| Part | Setting |
|---|---|
| Web app | Container App `schedule-architect` in `schedule-architect-rg`, 0.5 vCPU / 1 GiB, 0 to 1 replicas |
| Solve worker | Container Instance `schedule-solver` in `schedule-solver-rg`, 8 vCPU / 16 GB, created by the app |
| Registry | `neontetraschedarch` |
| Identities | The app's system identity may manage containers in `schedule-solver-rg`; the worker pulls its image as `schedule-solver-pull` |
| Budgets | $50 a month on the app group, $25 on the worker group, alerts only |

To release, build and push `:vN`, then point **both** the app and the worker at it:

```
az containerapp update -g schedule-architect-rg -n schedule-architect --image <registry>/schedule-architect:vN --set-env-vars ACI_IMAGE=<registry>/schedule-architect:vN
```

To take the app offline, use `az containerapp revision deactivate` (and `activate` to restore) with the group, name and revision.

The subscription's 10 core quota fits one worker, so Azure solves from a development machine fail while the live worker is up. Give a development run its own `ACI_NAME`.

## Verified live, 2026-11-29

- A headless walkthrough ran two solves (starting roster, then a roster change) with charts and no errors.
- The worker was ready 23 s after sign-in and exited 5 minutes after the last message.
- The web app scaled to zero about 6 minutes after the browser closed; the next page load took 28 s.
- With the browser closed, both stop by themselves. An open tab is the likely reason the older deployment stayed up (not tested).

## Stored per run

| Frame | Shape on the default roster | Contents |
|---|---|---|
| `roster` | 8 x 3 | primary_skill, secondary_skill, count |
| `intervals` | 966 x 7 | day, slot, skill, calls, demand (agents), supply and shortfall (2 per working agent, 1 on break) |
| `agents` | 260 x 8 | one row per agent and day worked: skill group, start offset, shape (break layout and which skill each work block is on) |

Shape and start offset are codes; `solver/pattern_model.py` (`SHAPE_LABELS`) maps a shape to its work, break and lunch half hours.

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
