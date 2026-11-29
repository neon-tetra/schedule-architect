import os

import chainlit as cl  # also loads .env, so keep it above the key check

from agent import gate
from agent.prompts import WELCOME_MESSAGE
from agent.session import Session

if not os.getenv("ANTHROPIC_API_KEY"):
    raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env locally, or to the host's app settings.")
gate.phrases()  # fail at startup if PASSPHRASES is missing or malformed

BAR_WIDTH    = 20
ACCESS_ENDED = "This passphrase is no longer active. Please get in touch for a new one."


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
        elif kind == "status":
            await self.close_reply()
            await cl.Message(content=f"*{data}*").send()
        elif kind == "chart":
            await self.close_reply()
            element = cl.CustomElement(name="Chart", props=data["props"], display="inline")  # public/elements/Chart.jsx
            await cl.Message(content=data["intro"], elements=[element]).send()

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


# registering this turns on Chainlit's login; the username field is ignored
@cl.password_auth_callback
async def login(username: str, password: str):
    label = gate.login(password)
    return cl.User(identifier=label, display_name="Guest") if label else None


@cl.on_chat_start
async def on_chat_start():
    label = cl.user_session.get("user").identifier
    # a login cookie can outlive a removed passphrase
    if not gate.is_active(label):
        await cl.Message(content=ACCESS_ENDED).send()
        return
    view = ChatView()
    cl.user_session.set("view", view)
    cl.user_session.set("session", Session(view.emit, label))
    await cl.Message(content=WELCOME_MESSAGE).send()


@cl.on_message
async def on_message(message: cl.Message):
    session = cl.user_session.get("session")
    if session is None:
        await cl.Message(content=ACCESS_ENDED).send()
        return
    await session.turn(message.content)
    await cl.user_session.get("view").close_reply()
