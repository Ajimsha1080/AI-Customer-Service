import os
import sys

# Ensure repository root is in python path
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from services.database.session import AsyncSessionLocal, engine, Base, set_tenant_context
import services.database.models
from services.database.models import User, Organization, UserRole, Property, LiveUpdate, Restaurant, Agent, AgentType, Subscription
from apps.api.auth import hash_password

@pytest_asyncio.fixture(autouse=True, scope="function")
async def prepare_db():
    """Ensure DB schema and clean test fixtures exist for tests."""
    # Reset Redis test state (rate-limit keys, lockouts) between tests so suite runs do not bleed 429s
    try:
        from services.common.redis_service import get_redis_client
        r = await get_redis_client()
        if r:
            # Delete only this application's keys. Never FLUSHDB: a developer's local Redis
            # may be shared with other projects, and flushing it would destroy their data.
            for pattern in ("hac:*", "LIMITER*", "slowapi*"):
                async for key in r.scan_iter(match=pattern, count=500):
                    await r.delete(key)
    except Exception:
        pass
    # When Redis is unreachable locally, slowapi falls back to in-memory storage that flushdb() does not clear.
    try:
        from services.security.limiter import limiter as _slowapi_limiter
        _slowapi_limiter.reset()
    except Exception:
        pass

    if "sqlite" in str(engine.url):
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            res = await conn.execute(text("PRAGMA table_info(organizations)"))
            cols = [r[1] for r in res.fetchall()]
            if "byok_kms_arn" not in cols:
                await conn.execute(text("ALTER TABLE organizations ADD COLUMN byok_kms_arn VARCHAR(512)"))
            res_scim = await conn.execute(text("PRAGMA table_info(scim_tokens)"))
            scim_cols = [r[1] for r in res_scim.fetchall()]
            if "is_revoked" not in scim_cols:
                await conn.execute(text("ALTER TABLE scim_tokens ADD COLUMN is_revoked BOOLEAN DEFAULT 0 NOT NULL"))

    async with AsyncSessionLocal() as db:
        await set_tenant_context(db, "org_azure_group")
        await db.execute(text("DELETE FROM agents WHERE agent_type NOT IN ('CONCIERGE', 'BOOKING', 'AVAILABILITY', 'SUPPORT', 'ACTIVITIES', 'RESTAURANT', 'VOICE', 'HOSTEL_AI_AGENT')"))
        await db.execute(text("DELETE FROM live_updates WHERE id != 'notice_default_1'"))
        await db.execute(text("DELETE FROM restaurants WHERE id != 'rest_default_1'"))
        await db.flush()
        res_org = await db.execute(select(Organization).where(Organization.id == "org_azure_group"))
        org = res_org.scalar_one_or_none()
        if not org:
            org = Organization(id="org_azure_group", name="Azure Palm Hostel", slug="azure-palm-hostel", mfa_enforced=False, status="active")
            db.add(org)
            await db.flush()
        else:
            org.mfa_enforced = False
            org.status = "active"

        res_sub = await db.execute(select(Subscription).where(Subscription.organization_id == "org_azure_group"))
        sub = res_sub.scalar_one_or_none()
        if not sub:
            db.add(Subscription(
                id="sub_azure_enterprise",
                organization_id="org_azure_group",
                plan_name="ENTERPRISE",
                status="ACTIVE",
                subscription_status="active",
                max_agents=50,
                max_properties=20,
                max_conversations_per_month=50000
            ))
            await db.flush()
        else:
            sub.plan_name = "ENTERPRISE"
            sub.subscription_status = "active"

        res_prop = await db.execute(select(Property).where(Property.id == "prop_azure_palm_resort"))
        prop = res_prop.scalar_one_or_none()
        if not prop:
            prop = Property(
                id="prop_azure_palm_resort",
                organization_id="org_azure_group",
                name="Azure Palm Resort",
                property_type="RESORT",
                address="100 Ocean Drive",
                timezone="America/New_York",
                currency="USD"
            )
            db.add(prop)
            await db.flush()

        res_agt = await db.execute(select(Agent).where(Agent.id == "agt_hostel_01"))
        if not res_agt.scalar_one_or_none():
            db.add(Agent(
                id="agt_hostel_01",
                organization_id="org_azure_group",
                property_id="prop_azure_palm_resort",
                name="Azure Palm Concierge",
                agent_type=AgentType.CONCIERGE,
                status="ACTIVE"
            ))

        res_notice = await db.execute(select(LiveUpdate).where(LiveUpdate.id == "notice_default_1"))
        if not res_notice.scalars().first():
            db.add(LiveUpdate(
                id="notice_default_1",
                organization_id="org_azure_group",
                property_id="prop_azure_palm_resort",
                title="Welcome to Azure Palm",
                content="Breakfast is served from 7 AM to 10 AM daily in the main hall.",
                type="ANNOUNCEMENT",
                priority="NORMAL",
                is_active=True
            ))

        res_rest = await db.execute(select(Restaurant).where(Restaurant.id == "rest_default_1"))
        if not res_rest.scalars().first():
            db.add(Restaurant(
                id="rest_default_1",
                organization_id="org_azure_group",
                property_id="prop_azure_palm_resort",
                name="Azure Palm Dining",
                cuisine="Multicuisine",
                status="Open",
                menu_json={
                    "breakfast": ["Pancakes", "Coffee", "Fruit bowl"],
                    "lunch": ["Grilled Salmon", "Caesar Salad"],
                    "dinner": ["Ribeye Steak", "Lobster Pasta", "Red Wine"]
                },
                operating_hours="07:00 AM - 11:00 PM"
            ))

        users_to_seed = [
            ("usr_admin_01", "admin@azurehostel.com", UserRole.OWNER, "admin123"),
            ("usr_demo123", "demo@azurehostel.com", UserRole.STAFF, "admin123"),
            ("usr_viewer_01", "viewer@azurehostel.com", UserRole.VIEWER, "viewer123"),
            ("usr_superadmin", "superadmin@azurehostel.com", UserRole.SUPER_ADMIN, "superadmin123"),
        ]

        for u_id, email, role, pwd in users_to_seed:
            res_u = await db.execute(select(User).where(User.id == u_id))
            u_obj = res_u.scalar_one_or_none()
            if not u_obj:
                u_obj = User(
                    id=u_id,
                    organization_id=org.id,
                    email=email,
                    hashed_password=hash_password(pwd),
                    full_name=email.split("@")[0].title(),
                    role=role,
                    is_active=True,
                    mfa_enabled=False
                )
                db.add(u_obj)
            else:
                # Restore seed state that other tests may have changed (keeps the suite order-independent).
                u_obj.organization_id = org.id
                u_obj.role = role
                u_obj.mfa_enabled = False
                u_obj.is_active = True
                u_obj.locked_until = None
                u_obj.failed_login_attempts = 0
        await db.commit()

@pytest_asyncio.fixture
async def db_session():
    """Provides an isolated database session for tests (bound to default test tenant)."""
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, "org_azure_group")
        yield session
        await session.rollback()

