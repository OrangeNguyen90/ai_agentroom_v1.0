"""Manual handoff for free web AI services."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.database.models import AgentRun
from app.services.workflow import record

OFFICIAL_URLS = {"ChatGPT": "https://chatgpt.com/", "Claude": "https://claude.ai/", "Gemini": "https://gemini.google.com/"}
ROLES = {"ChatGPT": "Requirements and synthesis", "Claude": "Planning and architecture review", "Codex": "Repository analysis and controlled execution", "Gemini": "Independent review"}


def create_handoff(session: Session, task_id: int, agent: str, prompt: str) -> AgentRun:
    if agent not in OFFICIAL_URLS or not prompt.strip():
        raise ValueError("Choose a supported web agent and enter a prompt")
    run = AgentRun(task_id=task_id, agent_name=agent, execution_mode="manual", prompt_text=prompt, status="waiting")
    session.add(run)
    session.flush()
    record(session, task_id, "handoff_created", "human", {"agent": agent, "run_id": run.id})
    return run


def record_response(session: Session, run_id: int, response: str) -> AgentRun:
    run = session.get(AgentRun, run_id, with_for_update=True)
    if run is None or run.execution_mode != "manual" or run.status != "waiting" or not response.strip():
        raise ValueError("Waiting manual run and response are required")
    run.response_text = response
    run.status = "completed"
    run.finished_at = datetime.now(timezone.utc)
    record(session, run.task_id, "handoff_completed", "human", {"run_id": run.id})
    return run

