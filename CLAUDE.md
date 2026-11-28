# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running

```powershell
pip install -r requirements.txt      # copy .env.example to .env and add ANTHROPIC_API_KEY
chainlit run app.py
pytest                               # includes one full solve, about two minutes
```

## Layout

| Path | Role |
|---|---|
| `app.py` | Chainlit adapter: turns session events into messages |
| `agent/session.py` | `Session`: history and one turn of the SDK tool runner |
| `agent/tools.py` | `run_solve`, `define_roster`, `show_chart` (placeholder), `query_status` |
| `agent/prompts.py` | Welcome message and the fixed system prompt |
| `core/` | `ScenarioContext`, `SolveRun`, schemas, default scenario |
| `solver/` | `ErlangC` requirements and `scheduler.build_and_solve` (CP-SAT via the `dfor` package) |
| `presentation/` | Plotly builders, not yet adapted to the current `SolveRun` |

## Conventions

- Keep code minimal: prefer letting it fail over added error handling and long docstrings.
- Keep the system prompt and tool list fixed within a session, and only append to history.
- Access is gated by passphrases (`agent/gate.py`) through Chainlit's password login; solve limits are held in memory.
- The solver needs several GB of memory; each solve runs in a subprocess (`solver/job.py`), serialized with a lock in `agent/tools.py`.
