from types import SimpleNamespace
from typing import Optional, List
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from services.database.models import (
    User,
    UserSession,
    Agent,
    WhatsAppChannelMapping,
    SCIMToken,
    ApiKey,
    Invitation,
    Subscription,
)


def _is_postgres(db: AsyncSession) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def _row_to_ns(row) -> Optional[SimpleNamespace]:
    if row is None:
        return None
    return SimpleNamespace(**dict(row._mapping))


async def lookup_user_by_email(db: AsyncSession, email: str):
    """Bootstrap user lookup by email prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM auth_lookup_user_by_email(:email)"),
            {"email": email},
        )
        return _row_to_ns(res.first())
    res = await db.execute(select(User).where(User.email == email))
    return res.scalar_one_or_none()


async def lookup_user_by_id(db: AsyncSession, user_id: str):
    """Bootstrap user lookup by ID prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM auth_lookup_user_by_id(:user_id)"),
            {"user_id": user_id},
        )
        return _row_to_ns(res.first())
    res = await db.execute(select(User).where(User.id == user_id))
    return res.scalar_one_or_none()


async def lookup_session_by_hash(db: AsyncSession, token_hash: str):
    """Bootstrap session lookup by token hash prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM auth_lookup_session(:token_hash)"),
            {"token_hash": token_hash},
        )
        return _row_to_ns(res.first())
    res = await db.execute(
        select(UserSession).where(UserSession.session_token_hash == token_hash)
    )
    return res.scalar_one_or_none()


async def lookup_agent_public(db: AsyncSession, agent_id: str):
    """Bootstrap agent lookup by ID prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM public_lookup_agent(:agent_id)"),
            {"agent_id": agent_id},
        )
        return _row_to_ns(res.first())
    res = await db.execute(select(Agent).where(Agent.id == agent_id))
    return res.scalar_one_or_none()


async def lookup_wa_mapping_by_phone(db: AsyncSession, phone_number_id: str):
    """Bootstrap WhatsApp channel mapping lookup by phone_number_id prior to tenant context."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM lookup_wa_mapping(:phone_number_id)"),
            {"phone_number_id": phone_number_id},
        )
        return _row_to_ns(res.first())
    res = await db.execute(
        select(WhatsAppChannelMapping).where(
            WhatsAppChannelMapping.phone_number_id == phone_number_id,
            WhatsAppChannelMapping.is_active == True,
        )
    )
    return res.scalar_one_or_none()


async def lookup_scim_tokens(db: AsyncSession, token_id: Optional[str] = None) -> List:
    """Bootstrap SCIM token lookup prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM lookup_scim_token(:token_id)"),
            {"token_id": token_id},
        )
        return [SimpleNamespace(**dict(r._mapping)) for r in res.fetchall()]
    if token_id is not None:
        res = await db.execute(select(SCIMToken).where(SCIMToken.id == token_id))
    else:
        res = await db.execute(select(SCIMToken).where(SCIMToken.is_revoked == False))
    return list(res.scalars().all())


async def lookup_api_key_by_hash(db: AsyncSession, key_hash: str):
    """Bootstrap API key lookup by SHA-256 hash prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM lookup_api_key_by_hash(:key_hash)"),
            {"key_hash": key_hash},
        )
        return _row_to_ns(res.first())
    res = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_active == True)
    )
    return res.scalar_one_or_none()


async def lookup_invitation_by_token(db: AsyncSession, token: str):
    """Bootstrap invitation lookup by token prior to tenant context binding."""
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT * FROM auth_lookup_invitation_by_token(:token)"),
            {"token": token},
        )
        return _row_to_ns(res.first())
    res = await db.execute(select(Invitation).where(Invitation.token == token))
    return res.scalar_one_or_none()


async def lookup_subscription_org_by_stripe(
    db: AsyncSession, customer_id: Optional[str], subscription_id: Optional[str]
) -> Optional[str]:
    """Bootstrap subscription organization_id lookup for Stripe webhooks prior to tenant context binding."""
    if not customer_id and not subscription_id:
        return None
    if _is_postgres(db):
        res = await db.execute(
            text("SELECT lookup_subscription_org_by_stripe(:cid, :sid)"),
            {"cid": customer_id, "sid": subscription_id},
        )
        return res.scalar_one_or_none()
    stmt = select(Subscription.organization_id).where(
        (Subscription.stripe_customer_id == customer_id) | (Subscription.stripe_subscription_id == subscription_id)
    )
    res = await db.execute(stmt)
    return res.scalar_one_or_none()
