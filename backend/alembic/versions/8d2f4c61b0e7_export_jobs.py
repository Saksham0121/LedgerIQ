"""export jobs

Revision ID: 8d2f4c61b0e7
Revises: f3b6bf6781bb
"""

from alembic import op

revision = "8d2f4c61b0e7"
down_revision = "f3b6bf6781bb"
branch_labels = None
depends_on = None


def allow(types: str) -> None:
    op.drop_constraint(op.f("ck_jobs_type_allowed"), "jobs", type_="check")
    op.create_check_constraint(op.f("ck_jobs_type_allowed"), "jobs", f"type IN ({types})")


def upgrade() -> None:
    allow("'ingest', 'analyze', 'explain', 'export'")
    op.create_index(op.f("ix_audit_log_created_at"), "audit_log", ["created_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_audit_log_created_at"), table_name="audit_log")
    op.execute("DELETE FROM jobs WHERE type = 'export'")
    allow("'ingest', 'analyze', 'explain'")
