"""add narrow SECURITY DEFINER lookup for Stripe subscription org

Revision ID: i5e6f7a8b9c0
Revises: h4d5e6f7a8b9
Create Date: 2026-11-29 20:46:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'i5e6f7a8b9c0'
down_revision: Union[str, Sequence[str], None] = 'h4d5e6f7a8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION lookup_subscription_org_by_stripe(
    p_customer_id VARCHAR,
    p_subscription_id VARCHAR
)
RETURNS VARCHAR
LANGUAGE sql
SECURITY DEFINER
STABLE
SET search_path = public
AS $$
    SELECT s.organization_id
    FROM subscriptions s
    WHERE (p_customer_id IS NOT NULL AND s.stripe_customer_id = p_customer_id)
       OR (p_subscription_id IS NOT NULL AND s.stripe_subscription_id = p_subscription_id)
    LIMIT 1;
$$;
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(FUNCTION_SQL))
        op.execute(sa.text("GRANT EXECUTE ON FUNCTION lookup_subscription_org_by_stripe(VARCHAR, VARCHAR) TO PUBLIC;"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("DROP FUNCTION IF EXISTS lookup_subscription_org_by_stripe(VARCHAR, VARCHAR);"))
