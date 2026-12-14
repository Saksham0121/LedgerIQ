"""txn ids of any length

Revision ID: 5c1e0a7d93b4
Revises: 294b81c542f9
"""

import sqlalchemy as sa
from alembic import op

revision = "5c1e0a7d93b4"
down_revision = "294b81c542f9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("findings_raw", "findings"):
        op.alter_column(table, "txn_id", type_=sa.String(), existing_nullable=False)


def downgrade() -> None:
    for table in ("findings_raw", "findings"):
        op.alter_column(table, "txn_id", type_=sa.String(length=64), existing_nullable=False)
