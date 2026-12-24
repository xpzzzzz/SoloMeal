"""The meals a user has arranged for the coming days."""

import sqlalchemy as sa
from alembic import op

revision = "d2f8b6a41c73"
down_revision = "c5e1f7a92d38"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "meal_schedules",
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("meals", sa.JSON(), nullable=False),
        sa.Column("prefer", sa.String(20), nullable=False, server_default=""),
        sa.Column("budget", sa.Numeric(8, 2), nullable=True),
        sa.Column("budget_id", sa.String(36), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade():
    op.drop_table("meal_schedules")
