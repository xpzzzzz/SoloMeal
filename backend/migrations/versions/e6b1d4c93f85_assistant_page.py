"""When a conversation was last used, and what a user marked as a wrong answer."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = "e6b1d4c93f85"
down_revision = "d2f8b6a41c73"
branch_labels = None
depends_on = None


def upgrade():
    # Nobody knows when an older conversation was used, so it stays empty and is listed last.
    op.add_column("agent_sessions", sa.Column(
        "updated_at", sa.DateTime().with_variant(DATETIME(fsp=6), "mysql"), nullable=True))
    # Empty for an answer nobody complained about; the note itself may be blank.
    op.add_column("agent_runs", sa.Column("wrong_note", sa.String(500), nullable=True))


def downgrade():
    op.drop_column("agent_runs", "wrong_note")
    op.drop_column("agent_sessions", "updated_at")
