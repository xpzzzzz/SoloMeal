"""Daily nutrition targets and meal logs."""
import sqlalchemy as sa
from alembic import op

revision = "e7b3d9a52c41"
down_revision = "c4e8a2f61d07"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('nutrition_profiles',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='0', nullable=False),
    sa.Column('template', sa.String(length=10), server_default='nrv', nullable=False),
    sa.Column('targets', sa.JSON(), nullable=True),
    sa.Column('focus', sa.JSON(), nullable=False),
    sa.Column('hide_energy', sa.Boolean(), server_default='0', nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("template IN ('nrv', 'custom')", name='ck_nutrition_template'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('meal_logs',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('eaten_on', sa.Date(), nullable=False),
    sa.Column('meal_slot', sa.String(length=10), nullable=False),
    sa.Column('source_type', sa.String(length=10), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=False),
    sa.Column('cooking_id', sa.String(length=36), nullable=True),
    sa.Column('operation_id', sa.String(length=36), nullable=True),
    sa.Column('portion', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('items', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=8), server_default='active', nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("meal_slot IN ('breakfast', 'lunch', 'dinner', 'snack')", name='ck_meal_slot'),
    sa.CheckConstraint("source_type IN ('cooking', 'inventory', 'food', 'label', 'note')", name='ck_meal_source'),
    sa.CheckConstraint("status IN ('active', 'deleted', 'voided')", name='ck_meal_status'),
    sa.CheckConstraint('portion IS NULL OR portion > 0', name='ck_meal_portion'),
    sa.ForeignKeyConstraint(['cooking_id', 'user_id'], ['cooking_records.id', 'cooking_records.user_id'], ),
    sa.ForeignKeyConstraint(['operation_id', 'user_id'], ['operations.id', 'operations.user_id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'user_id', name='uq_meal_owner')
    )
    op.create_index('ix_meal_logs_cooking', 'meal_logs', ['user_id', 'cooking_id'], unique=False)
    op.create_index('ix_meal_logs_day', 'meal_logs', ['user_id', 'eaten_on'], unique=False)


def downgrade():
    op.drop_index('ix_meal_logs_day', table_name='meal_logs')
    op.drop_index('ix_meal_logs_cooking', table_name='meal_logs')
    op.drop_table('meal_logs')
    op.drop_table('nutrition_profiles')
