import os

import chainlit as cl  # also loads .env, so keep it above the key check

from agent import gate
from agent.prompts import WELCOME_MESSAGE
from agent.session import Session

if not os.getenv("ANTHROPIC_API_KEY"):
    raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env locally, or to the host's app settings.")
gate.phrases()  # fail at startup if PASSPHRASES is missing or malformed

BAR_WIDTH    = 20
STARTERS     = ["Show me where the gaps are", "How does the optimizer work?", "What if we cross-train some agents?"]
ACCESS_ENDED = "This passphrase is no longer active. Please get in touch for a new one."
GOODBYE      = ("[Code on GitHub](https://github.com/neon-tetra/schedule-architect) · "
                "[Contact the creator](mailto:andrew@neontetra.co) · "
                "[Start a new session](/)")
SESSION_OVER = "This session has ended. Use **Start a new session** above to begin again."


class ChatView:
    """Turns the session's events into Chainlit messages."""

    def __init__(self):
        self.reply       = None
        self.progress    = None
        self.suggestions = []   # buttons the agent asked for, shown once its reply is done
        self.buttons     = None # the message currently carrying buttons
        self.ending      = False # the agent has said goodbye and closed the chat
        self.ended       = False

    async def emit(self, kind: str, data):
        if kind == "text":
            if self.ending or self.suggestions:  # buttons and the end call close the reply; anything after is stray
                return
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
        elif kind == "suggestions":
            self.suggestions = data
        elif kind == "end":
            self.ending = True
        elif kind == "chart":
            await self.close_reply()
            element = cl.CustomElement(name="Chart", props=data["props"], display="inline")  # public/elements/Chart.jsx
            await cl.Message(content=data["intro"], elements=[element]).send()

    async def close_reply(self):
        if self.reply:
            await self.reply.send()
            self.reply = None

    async def show_buttons(self, options: list[str], text: str = ""):
        await self.clear_buttons()
        actions = [cl.Action(name="ask", payload={"text": option}, label=option) for option in options]
        self.buttons = await cl.Message(content=text, actions=actions).send()

    async def clear_buttons(self):
        if self.buttons:
            await self.buttons.remove()  # the buttons go with their message
            self.buttons = None

    async def say_goodbye(self):
        await self.clear_buttons()
        await cl.Message(content=GOODBYE).send()
        await cl.context.emitter.send_window_message({"type": "session_ended"})  # public/login.js locks the input
        self.ending, self.ended = False, True

    async def show_progress(self, data: dict):
        if data.get("done"):
            text = f"Solve complete: **{data['label']}**"
        elif data["waiting"]:
            text = f"**{data['label']}** is waiting for the solver to be ready..."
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
    await view.show_buttons(STARTERS, WELCOME_MESSAGE)


async def answer(text: str):
    session = cl.user_session.get("session")
    if session is None:
        await cl.Message(content=ACCESS_ENDED).send()
        return
    view = cl.user_session.get("view")
    if view.ended:  # no more model calls once the agent has closed the chat
        await cl.Message(content=SESSION_OVER).send()
        return
    await view.clear_buttons()
    view.suggestions = []
    try:
        await session.turn(text)
    except Exception:  # the session has logged the details
        await view.close_reply()
        await cl.Message(content="Sorry, something went wrong on my end. Please try that again, or ask it a different way.").send()
        return
    await view.close_reply()
    if view.ending:
        await view.say_goodbye()
    elif view.suggestions:
        await view.show_buttons(view.suggestions)


@cl.on_message
async def on_message(message: cl.Message):
    await answer(message.content)


@cl.action_callback("ask")
async def on_ask(action: cl.Action):
    text = action.payload["text"]
    await cl.Message(content=text, type="user_message").send()  # shows the click as the user's message
    await answer(text)
