# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running

```powershell
pip install -r requirements.txt      # copy .env.example to .env and fill in all three settings
chainlit run app.py
pytest                               # includes one full solve, about two minutes
```

## Layout

| Path | Role |
|---|---|
| `app.py` | Chainlit adapter: turns session events into messages |
| `agent/session.py` | `Session`: history and one turn of the SDK tool runner |
| `agent/tools.py` | `run_solve`, `define_roster`, `get_results`, `show_chart`, `query_status`, `suggest_next_steps` (buttons under the reply) |
| `agent/results.py` | Result text for the agent and the user's status lines |
| `agent/prompts.py` | Welcome message and the fixed system prompt |
| `core/` | `ScenarioContext`, `SolveRun`, schemas, default scenario, `views.py` (coverage, activity, shifts), `charts.py` (chart data) |
| `solver/` | `ErlangC` requirements and `pattern_model.build_and_solve` (CP-SAT via the `dfor` package) |
| `public/elements/Chart.jsx` | The charts: one Chainlit custom element, hand-drawn in SVG |
| `public/login.js` | Locks the unused email field on Chainlit's login page |
| `docs/` | **Published** at schedule-architect.neon-tetra.com (GitHub Pages): `index.html` posts the passphrase to the app |

## Deployment

The app runs on Azure Container Apps at schedule-architect-app.neon-tetra.com, from an image built with the `Dockerfile`.
Pushing to `main` updates the landing page and runs tests; the app changes only when a new image is deployed.

## Conventions

- Keep code minimal: prefer letting it fail over added error handling and long docstrings.
- Keep the system prompt and tool list fixed within a session, and only append to history.
- Access is gated by passphrases (`agent/gate.py`) through Chainlit's password login; solve limits are held in memory.
- The solver needs several GB of memory; each solve runs in a subprocess (`solver/job.py`), serialized with a lock in `agent/tools.py`.
- `solver/backend.py` solves locally, or with `SOLVER_BACKEND=aci` on a worker container: `solver/remote.py` creates it, `solver/worker.py` runs in it.
- Nothing in Azure may carry a standing charge: the worker exits when idle.
