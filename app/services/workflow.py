"""Persisted task workflow and approval decisions."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import AgentRun, Approval, AuditEvent, Task
from app.services.evidence import has_verified_test_result

TRANSITIONS: dict[str, set[str]] = {
    "created": {"planning", "cancelled"},
    "planning": {"human_review", "failed", "paused", "cancelled"},
    "human_review": {"execution", "testing", "planning", "cancelled"},
    "execution": {"testing", "failed", "paused", "cancelled"},
    "testing": {"gemini_review", "failed", "paused", "cancelled"},
    "gemini_review": {"human_acceptance", "failed", "paused", "cancelled"},
    "human_acceptance": {"completed", "gemini_review", "cancelled"},
    "paused": {"planning", "human_review", "execution", "testing", "gemini_review", "cancelled"},
    "failed": {"planning", "human_review", "execution", "testing", "gemini_review", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}


def record(session: Session, task_id: int | None, event_type: str, actor: str, payload: dict) -> None:
    session.add(AuditEvent(task_id=task_id, event_type=event_type, actor=actor, event_payload=payload))


def change_status(session: Session, task_id: int, new_status: str, actor: str, *, evidence: str = "") -> Task:
    task = session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise ValueError("Task not found")
    old = task.status
    if new_status not in TRANSITIONS.get(old, set()):
        raise ValueError(f"Invalid transition: {old} -> {new_status}")
    if new_status == "execution":
        approval = session.scalar(select(Approval).where(Approval.task_id == task_id, Approval.requested_action == "execute", Approval.status == "approved").order_by(Approval.id.desc()))
        if approval is None:
            raise ValueError("Execution requires an approved request")
    if old == "human_review" and new_status == "testing":
        if not evidence.strip():
            raise ValueError("Analysis review evidence is required before testing")
        responses = session.scalars(select(AgentRun.response_text).where(
            AgentRun.task_id == task_id,
            AgentRun.status == "completed",
            AgentRun.execution_mode.in_(["read-only", "manual"]),
        ))
        if not any(response and response.strip() for response in responses):
            raise ValueError("A completed read-only or manual analysis result is required before testing")
    if new_status == "completed" and not evidence.strip():
        raise ValueError("Acceptance evidence is required")
    if new_status == "completed" and not has_verified_test_result(session, task_id):
        raise ValueError("A stored test result artifact with an available file matching its SHA-256 checksum is required for completion")
    task.status = new_status
    if new_status == "completed":
        task.completed_at = datetime.now(timezone.utc)
    record(session, task_id, "task_status", actor, {"from": old, "to": new_status, "evidence": evidence})
    return task


def request_approval(session: Session, task_id: int, action: str, payload: dict, risk: str, actor: str) -> Approval:
    if action not in {"execute", "clone", "write", "push", "merge", "deploy"}:
        raise ValueError("Action is not allowlisted")
    if session.get(Task, task_id) is None:
        raise ValueError("Task not found")
    approval = Approval(task_id=task_id, requested_action=action, action_payload=payload, risk_level=risk, status="pending")
    session.add(approval)
    session.flush()
    record(session, task_id, "approval_requested", actor, {"approval_id": approval.id, "action": action})
    return approval


def decide_approval(session: Session, approval_id: int, approve: bool, reviewer: str, note: str) -> Approval:
    approval = session.get(Approval, approval_id, with_for_update=True)
    if approval is None or approval.status != "pending":
        raise ValueError("Approval is not pending")
    if not reviewer.strip():
        raise ValueError("Reviewer is required")
    approval.status = "approved" if approve else "rejected"
    approval.reviewer = reviewer.strip()
    approval.review_note = note
    approval.approved_at = datetime.now(timezone.utc)
    record(session, approval.task_id, "approval_decided", reviewer, {"approval_id": approval.id, "decision": approval.status, "note": note})
    return approval

