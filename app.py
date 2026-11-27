import os

import chainlit as cl  # also loads .env, so keep it above the key check
from agent.agent_session import AgentSession

if not os.getenv("ANTHROPIC_API_KEY"):
    raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env locally, or to the host's app settings.")

# Static text, so it costs no API call. It is not added to the agent's history.
WELCOME_MESSAGE = """\
**Welcome to Schedule Architect.**

You're the workforce planner for a retail call center with six customer queues. A starting roster is already loaded, and it has some coverage gaps to find.

You can ask me about the queues or the current roster, or ask me to run the schedule optimizer.\
"""

@cl.on_chat_start
async def on_chat_start():
    cl.user_session.set("session", AgentSession())
    await cl.Message(content=WELCOME_MESSAGE).send()

# app.py
@cl.on_message
async def on_message(message: cl.Message):
    session = cl.user_session.get("session")
    
    cl_msg = cl.Message(content="")
    await cl_msg.send()

    async def on_token(text: str): #Create pass-through function for streaming tokens back to chainlit as they arrive from anthropic
        await cl_msg.stream_token(text) 

    result = await session.run_turn(message.content, on_token=on_token) #on_token callback allows streaming token to chainlit as they arrive
    
    cl_msg.content = result.display_text
    await cl_msg.update()
    # render result.charts etc. here in future