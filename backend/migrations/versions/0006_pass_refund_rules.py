"""the refund rules each pass was sold under: terms version, grace days and both per-hour AI cost floors

Revision ID: 0006
Revises: 0005

Existing rows were all sold under the terms below (version 2026-12-17.2: 7 days, $1.26 live, $0.54 mock), so they
are backfilled with these literal values, not with whatever the settings are when the migration runs.
"""
import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

SOLD_UNDER = {"terms_version": "2026-12-17.2", "refund_grace_days": 7,
              "min_ai_cost_per_hour_usd": 1.26, "min_ai_cost_per_hour_mock_usd": 0.54}


def upgrade() -> None:
    with op.batch_alter_table('passes') as b:
        b.add_column(sa.Column('terms_version', sa.String(length=40), nullable=True))
        b.add_column(sa.Column('refund_grace_days', sa.Integer(), nullable=True))
        b.add_column(sa.Column('min_ai_cost_per_hour_usd', sa.Float(), nullable=True))
        b.add_column(sa.Column('min_ai_cost_per_hour_mock_usd', sa.Float(), nullable=True))
    passes = sa.table('passes', *(sa.column(k) for k in SOLD_UNDER))
    op.execute(passes.update().values(**SOLD_UNDER))
    with op.batch_alter_table('passes') as b:
        b.alter_column('terms_version', existing_type=sa.String(length=40), nullable=False)
        b.alter_column('refund_grace_days', existing_type=sa.Integer(), nullable=False)
        b.alter_column('min_ai_cost_per_hour_usd', existing_type=sa.Float(), nullable=False)
        b.alter_column('min_ai_cost_per_hour_mock_usd', existing_type=sa.Float(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table('passes') as b:
        b.drop_column('min_ai_cost_per_hour_mock_usd')
        b.drop_column('min_ai_cost_per_hour_usd')
        b.drop_column('refund_grace_days')
        b.drop_column('terms_version')
