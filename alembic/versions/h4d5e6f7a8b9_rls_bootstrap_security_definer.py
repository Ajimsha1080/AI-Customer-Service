"""add narrow SECURITY DEFINER RLS bootstrap lookup functions

Revision ID: h4d5e6f7a8b9
Revises: g3c4d5e6f7a8
Create Date: 2026-11-29 01:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = 'h4d5e6f7a8b9'
down_revision: Union[str, Sequence[str], None] = 'g3c4d5e6f7a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


FUNCTIONS_SQL = """
CREATE OR REPLACE FUNCTION auth_lookup_user_by_email(p_email VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    email VARCHAR,
    hashed_password VARCHAR,
    full_name VARCHAR,
    role VARCHAR,
    custom_role_id VARCHAR,
    is_active BOOLEAN,
    mfa_enabled BOOLEAN,
    email_verified BOOLEAN,
    created_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        u.id::VARCHAR,
        u.organization_id::VARCHAR,
        u.email::VARCHAR,
        u.hashed_password::VARCHAR,
        u.full_name::VARCHAR,
        u.role::VARCHAR,
        u.custom_role_id::VARCHAR,
        u.is_active,
        u.mfa_enabled,
        u.email_verified,
        u.created_at
    FROM users u
    WHERE LOWER(u.email) = LOWER(p_email)
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION auth_lookup_user_by_id(p_user_id VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    email VARCHAR,
    hashed_password VARCHAR,
    full_name VARCHAR,
    role VARCHAR,
    custom_role_id VARCHAR,
    is_active BOOLEAN,
    mfa_enabled BOOLEAN,
    email_verified BOOLEAN,
    created_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        u.id::VARCHAR,
        u.organization_id::VARCHAR,
        u.email::VARCHAR,
        u.hashed_password::VARCHAR,
        u.full_name::VARCHAR,
        u.role::VARCHAR,
        u.custom_role_id::VARCHAR,
        u.is_active,
        u.mfa_enabled,
        u.email_verified,
        u.created_at
    FROM users u
    WHERE u.id = p_user_id
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION auth_lookup_session(p_token_hash VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    user_id VARCHAR,
    organization_id VARCHAR,
    is_revoked BOOLEAN,
    expires_at TIMESTAMPTZ,
    last_activity_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        s.id::VARCHAR,
        s.user_id::VARCHAR,
        s.organization_id::VARCHAR,
        s.is_revoked,
        s.expires_at,
        s.last_activity_at
    FROM user_sessions s
    WHERE s.session_token_hash = p_token_hash
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION public_lookup_agent(p_agent_id VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    property_id VARCHAR,
    name VARCHAR,
    agent_type VARCHAR,
    status VARCHAR,
    description TEXT,
    primary_language VARCHAR,
    supported_languages JSON
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        a.id::VARCHAR,
        a.organization_id::VARCHAR,
        a.property_id::VARCHAR,
        a.name::VARCHAR,
        a.agent_type::VARCHAR,
        a.status::VARCHAR,
        a.description::TEXT,
        a.primary_language::VARCHAR,
        a.supported_languages::JSON
    FROM agents a
    WHERE a.id = p_agent_id
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION lookup_wa_mapping(p_phone_number_id VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    property_id VARCHAR,
    agent_id VARCHAR,
    is_active BOOLEAN
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        w.id::VARCHAR,
        w.organization_id::VARCHAR,
        w.property_id::VARCHAR,
        w.agent_id::VARCHAR,
        w.is_active
    FROM whatsapp_channel_mappings w
    WHERE w.phone_number_id = p_phone_number_id
      AND w.is_active = TRUE
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION lookup_scim_token(p_token_id VARCHAR DEFAULT NULL)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    token_hash VARCHAR,
    is_revoked BOOLEAN,
    expires_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        t.id::VARCHAR,
        t.organization_id::VARCHAR,
        t.token_hash::VARCHAR,
        t.is_revoked,
        t.expires_at
    FROM scim_tokens t
    WHERE (p_token_id IS NOT NULL AND t.id = p_token_id)
       OR (p_token_id IS NULL AND t.is_revoked = FALSE);
$$;

CREATE OR REPLACE FUNCTION lookup_api_key_by_hash(p_key_hash VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    name VARCHAR,
    key_prefix VARCHAR,
    scopes JSON,
    rate_limit_per_minute INTEGER,
    expires_at TIMESTAMPTZ,
    is_active BOOLEAN
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        k.id::VARCHAR,
        k.organization_id::VARCHAR,
        k.name::VARCHAR,
        k.key_prefix::VARCHAR,
        k.scopes::JSON,
        k.rate_limit_per_minute,
        k.expires_at,
        k.is_active
    FROM api_keys k
    WHERE k.key_hash = p_key_hash
      AND k.is_active = TRUE
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION auth_lookup_invitation_by_token(p_token VARCHAR)
RETURNS TABLE (
    id VARCHAR,
    organization_id VARCHAR,
    email VARCHAR,
    role VARCHAR,
    invited_by_user_id VARCHAR,
    expires_at TIMESTAMPTZ,
    accepted_at TIMESTAMPTZ
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        i.id::VARCHAR,
        i.organization_id::VARCHAR,
        i.email::VARCHAR,
        i.role::VARCHAR,
        i.invited_by_user_id::VARCHAR,
        i.expires_at,
        i.accepted_at
    FROM invitations i
    WHERE i.token = p_token
    LIMIT 1;
$$;
"""


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("ALTER TABLE scim_tokens ADD COLUMN IF NOT EXISTS is_revoked BOOLEAN NOT NULL DEFAULT FALSE;"))
        op.execute(sa.text("ALTER TABLE audit_logs ALTER COLUMN hash TYPE VARCHAR(128), ALTER COLUMN prev_hash TYPE VARCHAR(128);"))
        for stmt in FUNCTIONS_SQL.split("$$;"):
            clean = stmt.strip()
            if clean:
                op.execute(sa.text(clean + "$$;"))
        for fn in (
            "auth_lookup_user_by_email(VARCHAR)",
            "auth_lookup_user_by_id(VARCHAR)",
            "auth_lookup_session(VARCHAR)",
            "public_lookup_agent(VARCHAR)",
            "lookup_wa_mapping(VARCHAR)",
            "lookup_scim_token(VARCHAR)",
            "lookup_api_key_by_hash(VARCHAR)",
            "auth_lookup_invitation_by_token(VARCHAR)",
        ):
            op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {fn} TO PUBLIC;"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for fn in (
            "auth_lookup_user_by_email(VARCHAR)",
            "auth_lookup_user_by_id(VARCHAR)",
            "auth_lookup_session(VARCHAR)",
            "public_lookup_agent(VARCHAR)",
            "lookup_wa_mapping(VARCHAR)",
            "lookup_scim_token(VARCHAR)",
            "lookup_api_key_by_hash(VARCHAR)",
            "auth_lookup_invitation_by_token(VARCHAR)",
        ):
            op.execute(sa.text(f"DROP FUNCTION IF EXISTS {fn};"))
