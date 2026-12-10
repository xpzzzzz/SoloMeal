"""Per-ingredient nutrition settings on top of the bundled reference library."""
import sqlalchemy as sa
from alembic import op

revision = "c4e8a2f61d07"
down_revision = "b3d5f7a91030"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ingredient_nutrition",
        sa.Column("ingredient_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("reference_id", sa.String(length=64), nullable=True),
        sa.Column("per_100", sa.JSON(), nullable=True),
        sa.Column("basis", sa.String(length=2), server_default="g", nullable=False),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("food_group", sa.String(length=16), nullable=True),
        sa.Column("grams_per_piece", sa.Numeric(precision=10, scale=3), nullable=True),
        sa.Column("g_per_ml", sa.Numeric(precision=6, scale=3), nullable=True),
        sa.Column("edible_fraction", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("mode IN ('reference', 'custom', 'skip')", name="ck_nutrition_mode"),
        sa.CheckConstraint("basis IN ('g', 'ml')", name="ck_nutrition_basis"),
        sa.CheckConstraint(
            "edible_fraction IS NULL OR (edible_fraction > 0 AND edible_fraction <= 1)",
            name="ck_nutrition_edible",
        ),
        sa.CheckConstraint(
            "grams_per_piece IS NULL OR grams_per_piece > 0", name="ck_nutrition_piece"
        ),
        sa.CheckConstraint("g_per_ml IS NULL OR g_per_ml > 0", name="ck_nutrition_density"),
        sa.ForeignKeyConstraint(
            ["ingredient_id", "user_id"], ["ingredients.id", "ingredients.user_id"]
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("ingredient_id"),
    )
    op.create_index(
        op.f("ix_ingredient_nutrition_user_id"), "ingredient_nutrition", ["user_id"], unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_ingredient_nutrition_user_id"), table_name="ingredient_nutrition")
    op.drop_table("ingredient_nutrition")
