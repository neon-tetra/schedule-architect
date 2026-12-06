import json
import secrets
import time

from anthropic import AsyncAnthropic

from agent.prompts import SYSTEM_PROMPT
from agent.tools import make_tools
from core.scenario_context import ScenarioContext
from core.scenarios import starting_run
from core.scenarios.default import DF_QUEUE_PROFILES, DF_STARTING_ROSTER
from core.solve_run import SolveRun
from solver import backend

MODEL          = "claude-sonnet-5-5"
MAX_TOKENS     = 16000
MAX_ITERATIONS = 25


class Session:

    def __init__(self, emit, label: str):
        context      = ScenarioContext(profiles=DF_QUEUE_PROFILES, roster=DF_STARTING_ROSTER)
        # the starting roster is already solved, so results are there before the visitor asks for a solve
        context.add_solve(SolveRun(run_id=context.next_run_id(), label="Initial Run", roster=DF_STARTING_ROSTER,
                                   **starting_run.load()))
        self.id      = secrets.token_hex(3)  # tells sessions apart in the logs
        self.emit    = emit
        self.history = []
        self.client  = AsyncAnthropic()
        self.tools   = make_tools(context, emit, label)
        # built once, so the cached prefix never changes during a session
        self.system  = f"{SYSTEM_PROMPT}\n\n{context.get_detailed_summary()}"
        backend.warm()  # a session starts after login, so the solver gets a head start

    def _log(self, text: str):
        print(f"[agent {self.id}] {text}", flush=True)

    async def turn(self, text: str):
        try:
            await self._turn(text)
        except Exception as error:
            self._log(f"turn failed: {type(error).__name__}: {str(error)[:300]}")
            raise

    async def _turn(self, text: str):
        backend.warm()  # keeps the solver from idling out while the visitor is active
        began, steps = time.monotonic(), 0
        self._log(f"user: {text[:200]!r}")
        messages = [*self.history, {"role": "user", "content": text}]
        runner = self.client.beta.messages.tool_runner(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            max_iterations=MAX_ITERATIONS,
            system=self.system,
            tools=self.tools,
            messages=list(messages),
            stream=True,
            cache_control={"type": "ephemeral"},
            output_config={"effort": "medium"},
            thinking={"type": "between_tools"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

        spoke = False
        async for stream in runner:
            new_block, said = True, []
            async for event in stream:
                if event.type == "content_block_start":
                    new_block = True
                # notes written between tool calls arrive as thinking blocks
                elif event.type in ("text", "thinking"):
                    chunk = event.text if event.type == "text" else event.thinking
                    if chunk:
                        said.append(chunk)
                        await self.emit("text", "\n\n" + chunk if new_block and spoke else chunk)
                        new_block, spoke = False, True

            reply = await stream.get_final_message()
            await self.emit("usage", reply.usage)
            if reply.stop_reason not in ("end_turn", "tool_use"):
                self._log(f"step {steps + 1} said: {''.join(said)[:300]!r}")
                raise RuntimeError(f"Reply stopped early: {reply.stop_reason} after {reply.usage.output_tokens} tokens")
            messages.append({"role": "assistant", "content": reply.content})
            steps += 1
            calls = [f"{block.name}({json.dumps(block.input)[:150]})" for block in reply.content if block.type == "tool_use"]
            self._log(f"step {steps}: {reply.stop_reason}, {reply.usage.output_tokens} tokens, tools {calls or '-'}")
            if said:
                self._log(f"step {steps} said: {''.join(said)[:300]!r}")

            results = await runner.generate_tool_call_response()  # runs the tools
            if results:
                messages.append(results)
                for part in results.get("content", []) if isinstance(results, dict) else []:
                    if isinstance(part, dict) and part.get("is_error"):
                        self._log(f"tool error: {str(part.get('content'))[:300]}")

        self._log(f"turn done: {steps} steps, {time.monotonic() - began:.0f}s")
        if steps >= MAX_ITERATIONS:  # the runner stops quietly at its limit
            await self.emit("text", "\n\nThat one took more steps than I'm allowed in a single reply, so I stopped. "
                                    "Try a narrower question and I'll pick it up from there.")
        self.history = messages  # only a completed turn is kept
