"""case severity and department

Revision ID: 294b81c542f9
Revises: dca0ba7cd468
"""

import sqlalchemy as sa
from alembic import op

revision = "294b81c542f9"
down_revision = "dca0ba7cd468"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cases", sa.Column("severity", sa.String(length=8), server_default="low", nullable=False)
    )
    op.add_column("cases", sa.Column("department", sa.String(length=100), nullable=True))
    op.create_index(op.f("ix_cases_department"), "cases", ["department"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_cases_department"), table_name="cases")
    op.drop_column("cases", "department")
    op.drop_column("cases", "severity")
