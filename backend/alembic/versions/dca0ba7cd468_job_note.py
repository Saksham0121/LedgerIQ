"""job note

Revision ID: dca0ba7cd468
Revises: 67ca1324455a
"""

import sqlalchemy as sa
from alembic import op

revision = "dca0ba7cd468"
down_revision = "67ca1324455a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("note", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "note")
