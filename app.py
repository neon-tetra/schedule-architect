import os

import chainlit as cl  # also loads .env, so keep it above the key check

from agent.prompts import WELCOME_MESSAGE
from agent.session import Session

if not os.getenv("ANTHROPIC_API_KEY"):
    raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env locally, or to the host's app settings.")

BAR_WIDTH = 20


class ChatView:
    """Turns the session's events into Chainlit messages."""

    def __init__(self):
        self.reply    = None
        self.progress = None

    async def emit(self, kind: str, data):
        if kind == "text":
            if self.reply is None:
                self.reply = cl.Message(content="")
                data = data.lstrip()
            await self.reply.stream_token(data)
        elif kind == "progress":
            await self.close_reply()
            await self.show_progress(data)
        elif kind == "chart":
            await self.close_reply()
            target = data["queue"] or "all queues"
            await cl.Message(content=f"*[{data['kind']} chart for {data['run_id']}, {target}: coming soon]*").send()

    async def close_reply(self):
        if self.reply:
            await self.reply.send()
            self.reply = None

    async def show_progress(self, data: dict):
        if data.get("done"):
            text = f"Solve complete: **{data['label']}**"
        elif data["waiting"]:
            text = f"**{data['label']}** is waiting for another solve to finish..."
        else:
            done = min(data["elapsed"] / data["limit"], 1.0)
            bar = "█" * int(done * BAR_WIDTH) + "░" * (BAR_WIDTH - int(done * BAR_WIDTH))
            status = f"{done:.0%}" if done < 1 else "finishing up"
            text = f"Solving **{data['label']}**\n\n`{bar}` {status}"

        if self.progress is None:
            self.progress = await cl.Message(content=text).send()
        else:
            self.progress.content = text
            await self.progress.update()
        if data.get("done"):
            self.progress = None


@cl.on_chat_start
async def on_chat_start():
    view = ChatView()
    cl.user_session.set("view", view)
    cl.user_session.set("session", Session(view.emit))
    await cl.Message(content=WELCOME_MESSAGE).send()


@cl.on_message
async def on_message(message: cl.Message):
    view = cl.user_session.get("view")
    await cl.user_session.get("session").turn(message.content)
    await view.close_reply()
