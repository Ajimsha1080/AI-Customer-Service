"""widen users.mfa_secret to TEXT for envelope-encrypted secrets

Revision ID: j6f7a8b9c0d1
Revises: i5e6f7a8b9c0
Create Date: 2026-11-29 20:49:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'j6f7a8b9c0d1'
down_revision: Union[str, Sequence[str], None] = 'i5e6f7a8b9c0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("users", "mfa_secret", type_=sa.Text(), existing_type=sa.String(length=255), existing_nullable=True)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("users", "mfa_secret", type_=sa.String(length=255), existing_type=sa.Text(), existing_nullable=True)
