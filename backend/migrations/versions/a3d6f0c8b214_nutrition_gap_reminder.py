"""Opt-in afternoon reminder of today's nutrition gap, off for every existing profile."""

import sqlalchemy as sa
from alembic import op

revision = "a3d6f0c8b214"
down_revision = "e7b3d9a52c41"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("nutrition_profiles",
                  sa.Column("remind_gap", sa.Boolean(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("nutrition_profiles", "remind_gap")
