# Schedule Architect
 
A Claude agent that works through call center staffing problems with a user.  The user directs changes in plain English - the agent drives an Erlang C demand model and a CP-SAT scheduling model, then interprets the results and suggests what to try next.
  
Live demo: [schedule-architect.neon-tetra.com](https://schedule-architect.neon-tetra.com), by passphrase.
 
---
 
## What it does
 
The app opens on a pre-loaded scenario: a retail call center with six queues (Account Services, Online Orders, Photo, Floral, Bakery, Escalations) and a 52-agent roster with deliberate coverage gaps.  The starting roster is already solved, so the agent opens with charts of that saved run, points out where coverage falls short, suggests roster changes, and re-solves to compare runs.  Starter and follow-up buttons suggest next steps, and the user can always type their own.
 
---
 
## How it works

Chainlit handles the browser.  Each user message starts an agent turn run by the Anthropic SDK's tool runner: Claude streams its reply and calls tools to change the roster, run the solver, look into the results, show a chart or check status until it has an answer.  The solver converts queue volumes into per-interval staffing requirements with Erlang C, then builds a CP-SAT model that decides how many agents of each skill group work each start time, set of days off and shift shape (break and lunch layout, and which skill each work block is on) to minimize shortfall.
 
| Folder | Role |
|---|---|
| `app.py` | Chainlit adapter: shows streamed text, solve progress, status lines and charts |
| `agent/` | Session history and turn loop, tools, system prompt |
| `core/` | Scenario state, solve history, result views, chart data, shared Polars schemas, the default scenario |
| `solver/` | Erlang C requirements and the CP-SAT schedule model |
| `public/` | The chart element (React and SVG) and login script |
| `docs/` | Passphrase landing page (served by GitHub Pages) and architecture diagram source |
 
---
 
## Design notes
 
**One fixed prompt.** The session is a guided tour (introduction, exploration, wrap-up) with the agent in character as an analyst's assistant, weaving charts into what it says.  A single system prompt describes all three phases and Claude judges where the user is.  The prompt and tool list never change during a session and history is only appended to, so the conversation is cached.

**The SDK runs the loop.** Tools are typed async functions, with schemas generated from their signatures.  A turn's messages are kept only if the whole turn succeeds.  The UI receives events (text, progress, chart) through one callback, so the loop doesn't depend on Chainlit.

**Solves off the event loop.** Each solve runs in its own process, so its memory is freed afterwards, and the app reports elapsed time while the user waits.  One solve runs at a time across all users, because each needs several gigabytes of memory.  Solves can run on the app's machine or on an Azure Container Instance that starts when a visitor's chat opens and exits when idle.  The solver's time limit is 60 seconds on the container and 120 locally.

**Named solve history.** `ScenarioContext` holds the current roster and the last twenty solves.  The agent names each run when it calls the solver ("Initial Run", "Add 2 Photo + 2 Floral"), so the agent and user can compare runs by name.
 
**Model written with dfor.** The CP-SAT model is built with [dfor](https://github.com/neon-tetra/dfor), so variables and constraints are created as Polars pipelines over named data.  The model reads like data transformation code, and every constraint carries a name, so infeasibility diagnosis (QuickXplain) reports conflicts in scheduling terms instead of variable indices.

**A saved starting point, disclosed.**  The starting roster's first run is solved ahead of time with a long search (10 minutes on the worker's container size) and saved in the repo, so the tour opens with results and no wait.  The same solve is saved as a warm start: every later solve, whatever the roster, hints the solver from it, and the solver repairs the hint where the roster has changed.  Without it the search is much noisier at the one-minute limit.  It is one saved solve of the default roster, not a library of answers; a roster far from the default gets little from it.  `python -m solver.make_starting_run` regenerates both, and a test fails when the model, queue profiles or starting roster change and they haven't been.
 
---
 
## Status
 
Working: streamed chat, the guided prompt, roster changes, solves with live progress, solve history, drill-down into results with estimated service level, summary, coverage, heatmap, comparison and schedule charts, Erlang C demand curves, the CP-SAT model, and a passphrase-gated deployment on Azure Container Apps.

Next:
- Putting service level and cost up front, including roster cost in the summary chart
- A small library of named, parameterized constraint templates the agent can select and configure at runtime (e.g. *"at least one Photo agent starting at 8am every day"*)
 
---
 
## Running it
 
Requires Python 3.12.  A solve uses about 8 GB of committed memory with the default 6 solver workers (set `SOLVER_WORKERS` to change this), so 16 GB of RAM is recommended.
 
```bash
git clone https://github.com/neon-tetra/schedule-architect.git
cd schedule-architect
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
 
Copy `.env.example` to `.env` and fill in all three settings, then start the app with `chainlit run app.py`.  Sign in with one of your passphrases.

`pytest` runs the smoke tests, including one full solve of about two minutes.

The UI uses [`chainlit-community`](https://github.com/chainlit-community/chainlit), the maintained fork of Chainlit.  Don't install the original `chainlit` package alongside it.
 
---
 
## License
 
MIT.  See [LICENSE](LICENSE).
 