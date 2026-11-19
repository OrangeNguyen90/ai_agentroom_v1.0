"""Initial PostgreSQL schema.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def ts():
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table("projects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_code", sa.String(64), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("repository_url", sa.Text()),
        sa.Column("local_path", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", ts(), nullable=False),
        sa.Column("updated_at", ts(), nullable=False))
    op.create_table("tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("task_code", sa.String(64), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(16), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("assigned_agent", sa.String(32)),
        sa.Column("created_at", ts(), nullable=False),
        sa.Column("updated_at", ts(), nullable=False),
        sa.Column("completed_at", ts()),
        sa.CheckConstraint("priority in ('low','normal','high','critical')", name="ck_task_priority"),
        sa.CheckConstraint("status in ('created','planning','human_review','execution','testing','gemini_review','human_acceptance','paused','failed','completed','cancelled')", name="ck_task_status"))
    op.create_index("ix_tasks_project_status", "tasks", ["project_id", "status"])
    op.create_table("task_steps",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("assigned_agent", sa.String(32)),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("input_data", JSONB(), nullable=False),
        sa.Column("output_data", JSONB(), nullable=False),
        sa.Column("started_at", ts()),
        sa.Column("finished_at", ts()),
        sa.UniqueConstraint("task_id", "step_number"))
    op.create_table("agent_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("agent_name", sa.String(32), nullable=False),
        sa.Column("execution_mode", sa.String(32), nullable=False),
        sa.Column("model_identifier", sa.String(100)),
        sa.Column("prompt_text", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", ts(), nullable=False),
        sa.Column("finished_at", ts()),
        sa.Column("error_message", sa.Text()))
    op.create_table("approvals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("requested_action", sa.String(64), nullable=False),
        sa.Column("action_payload", JSONB(), nullable=False),
        sa.Column("risk_level", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("requested_at", ts(), nullable=False),
        sa.Column("approved_at", ts()),
        sa.Column("reviewer", sa.String(120)),
        sa.Column("review_note", sa.Text()),
        sa.CheckConstraint("status in ('pending','approved','rejected','used')", name="ck_approval_status"))
    op.create_index("ix_approvals_task_status", "approvals", ["task_id", "status"])
    op.create_table("repository_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("branch_name", sa.String(200), nullable=False),
        sa.Column("commit_sha", sa.String(64), nullable=False),
        sa.Column("working_tree_status", sa.Text(), nullable=False),
        sa.Column("captured_at", ts(), nullable=False))
    op.create_table("artifacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("artifact_type", sa.String(64), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("created_at", ts(), nullable=False))
    op.create_table("audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("tasks.id", ondelete="RESTRICT")),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(120), nullable=False),
        sa.Column("event_payload", JSONB(), nullable=False),
        sa.Column("created_at", ts(), nullable=False))
    op.create_index("ix_audit_events_task_id", "audit_events", ["task_id"])
    op.create_table("application_settings",
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", JSONB(), nullable=False))


def downgrade() -> None:
    for table in ("application_settings", "audit_events", "artifacts", "repository_snapshots", "approvals", "agent_runs", "task_steps", "tasks", "projects"):
        op.drop_table(table)

