"""Which model and prompt version answered an agent run, and the tokens it reported."""

import sqlalchemy as sa
from alembic import op

revision = "c5e1f7a92d38"
down_revision = "a3d6f0c8b214"
branch_labels = None
depends_on = None


def upgrade():
    # Runs from before this column read as "not recorded": empty names and zero tokens.
    op.add_column("agent_runs", sa.Column("model_name", sa.String(120), nullable=False, server_default=""))
    op.add_column("agent_runs", sa.Column("prompt_version", sa.String(40), nullable=False, server_default=""))
    op.add_column("agent_runs", sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent_runs", sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    for name in ("completion_tokens", "prompt_tokens", "prompt_version", "model_name"):
        op.drop_column("agent_runs", name)
