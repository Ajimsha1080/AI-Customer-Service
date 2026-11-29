"""widen scim_tokens.token_hash and audit_logs.target_id to VARCHAR(255)

Revision ID: k7a8b9c0d1e2
Revises: j6f7a8b9c0d1
Create Date: 2026-11-29 21:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'k7a8b9c0d1e2'
down_revision: Union[str, Sequence[str], None] = 'j6f7a8b9c0d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("scim_tokens", "token_hash", type_=sa.String(length=255), existing_type=sa.String(length=64), existing_nullable=False)
        op.alter_column("audit_logs", "target_id", type_=sa.String(length=255), existing_type=sa.String(length=36), existing_nullable=False)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column("audit_logs", "target_id", type_=sa.String(length=36), existing_type=sa.String(length=255), existing_nullable=False)
        op.alter_column("scim_tokens", "token_hash", type_=sa.String(length=64), existing_type=sa.String(length=255), existing_nullable=False)
