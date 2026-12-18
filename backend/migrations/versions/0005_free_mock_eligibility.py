"""free-mock eligibility that survives account deletion

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

import backend.db

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('free_mock_eligibility',
    sa.Column('email_key', sa.String(length=64), nullable=False),
    sa.Column('created_at', backend.db.UTCDateTime(), nullable=False),
    sa.Column('in_use', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('give_backs', sa.Integer(), server_default='0', nullable=False),
    sa.PrimaryKeyConstraint('email_key')
    )


def downgrade() -> None:
    op.drop_table('free_mock_eligibility')
