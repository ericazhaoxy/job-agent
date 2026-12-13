"""Runs the agent once and returns everything it produced."""

from __future__ import annotations

import asyncio
from typing import Callable

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from .agent import root_agent
from .llm import MODELS, is_retryable
from .vault import corpus_of

APP_NAME = "job_agent"
USER_ID = "local_user"

# Friendly names for the progress panel in the web app.
STEP_LABELS = {
    "read_job_posting": "Reading the job posting",
    "research_company": "Researching the company with Google Search",
    "analyze_fit": "Scoring your fit across all your materials",
    "select_and_tailor": "Choosing projects and tailoring the story for this role",
}


async def _run(vault_data: dict, job_input: str, settings: dict, on_step: Callable[[str], None]) -> dict:
    sessions = InMemorySessionService()
    runner = Runner(app_name=APP_NAME, agent=root_agent, session_service=sessions)
    session = await sessions.create_session(
        app_name=APP_NAME, user_id=USER_ID,
        state={"vault": vault_data["vault"], "corpus": corpus_of(vault_data["sources"]),
               "job_input": job_input, **settings},
    )
    message = types.Content(role="user", parts=[types.Part(text="Analyze this job for me.")])
    async for event in runner.run_async(user_id=USER_ID, session_id=session.id, new_message=message):
        for call in event.get_function_calls():
            on_step(STEP_LABELS.get(call.name, call.name))
    final = await sessions.get_session(app_name=APP_NAME, user_id=USER_ID, session_id=session.id)
    return dict(final.state)


def run_agent(vault_data: dict, job_input: str, settings: dict | None = None,
              on_step: Callable[[str], None] = print) -> dict:
    """Run the agent, moving to the next Gemini model if one is busy or out of quota."""
    import time
    last_error = None
    for model in MODELS + MODELS:  # second round after a pause, for temporary overloads
        if last_error is not None and model == MODELS[0]:
            on_step("All models busy, waiting 20 seconds before trying again…")
            time.sleep(20)
        root_agent.model = model
        on_step(f"Thinking with {model}")
        try:
            return asyncio.run(_run(vault_data, job_input, settings or {}, on_step))
        except Exception as exc:
            if not is_retryable(exc):
                raise
            last_error = exc
            on_step(f"{model} is busy or out of free quota, switching model…")
    raise RuntimeError("All Gemini models are busy or out of free quota. Wait a few minutes, "
                       f"or enable billing in Google AI Studio. ({last_error})")
