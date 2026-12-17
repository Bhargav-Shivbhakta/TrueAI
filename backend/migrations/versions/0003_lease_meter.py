"""lease meter: session, kind, pass and debited seconds on each credential lease

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('credential_leases') as b:
        b.add_column(sa.Column('pass_id', sa.String(length=32), nullable=True))
        b.add_column(sa.Column('session_id', sa.String(length=64), server_default='', nullable=False))
        b.add_column(sa.Column('kind', sa.String(length=12), server_default='', nullable=False))
        b.add_column(sa.Column('debit_seconds', sa.Integer(), server_default='0', nullable=False))
        b.create_index(b.f('ix_credential_leases_pass_id'), ['pass_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('credential_leases') as b:
        b.drop_index(b.f('ix_credential_leases_pass_id'))
        b.drop_column('debit_seconds')
        b.drop_column('kind')
        b.drop_column('session_id')
        b.drop_column('pass_id')
