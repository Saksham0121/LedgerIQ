"""feedback remembers dataset and transactions

Revision ID: f3b6bf6781bb
Revises: 5c1e0a7d93b4
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f3b6bf6781bb"
down_revision = "5c1e0a7d93b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # no rows yet: feedback had no endpoint before this
    op.add_column("feedback", sa.Column("dataset_id", sa.Integer(), nullable=False))
    op.add_column(
        "feedback", sa.Column("txn_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False)
    )
    op.create_index(op.f("ix_feedback_dataset_id"), "feedback", ["dataset_id"], unique=False)
    op.create_foreign_key(
        op.f("fk_feedback_dataset_id_datasets"),
        "feedback",
        "datasets",
        ["dataset_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_feedback_dataset_id_datasets"), "feedback", type_="foreignkey")
    op.drop_index(op.f("ix_feedback_dataset_id"), table_name="feedback")
    op.drop_column("feedback", "txn_ids")
    op.drop_column("feedback", "dataset_id")
