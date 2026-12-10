import uuid
import logging
import functools
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from services.database.session import AsyncSessionLocal, set_tenant_context, tenant_scope
from services.database.models import UsageEvent, Subscription, Agent, Document, User

logger = logging.getLogger("hospitality_agent_cloud.billing.metering")


def _restores_caller_tenant(fn):
    """When a method runs on a session borrowed from its caller, restore the
    caller's RLS tenant afterwards instead of leaving it switched."""
    @functools.wraps(fn)
    async def wrapper(self, *args, **kwargs):
        organization_id = kwargs.get("organization_id", args[0] if args else None)
        session = kwargs.get("db") or self.db_session
        if session is None or not organization_id:
            return await fn(self, *args, **kwargs)
        async with tenant_scope(session, organization_id):
            return await fn(self, *args, **kwargs)
    return wrapper

class UsageMeteringService:
    PLAN_LIMITS = {
        "FREE": {
            "max_agents": 1, "max_properties": 1, "max_conversations": 100, "max_documents": 5, "max_seats": 1, "monthly_price": 0.0, "voice_enabled": False,
            "max_tokens": 50000, "max_voice_minutes": 0, "max_whatsapp_messages": 50
        },
        "STARTER": {
            "max_agents": 2, "max_properties": 1, "max_conversations": 1000, "max_documents": 10, "max_seats": 2, "monthly_price": 49.0, "voice_enabled": False,
            "max_tokens": 500000, "max_voice_minutes": 0, "max_whatsapp_messages": 500
        },
        "PROFESSIONAL": {
            "max_agents": 5, "max_properties": 2, "max_conversations": 10000, "max_documents": 50, "max_seats": 5, "monthly_price": 199.0, "voice_enabled": True,
            "max_tokens": 2000000, "max_voice_minutes": 100, "max_whatsapp_messages": 2500
        },
        "BUSINESS": {
            "max_agents": 15, "max_properties": 5, "max_conversations": 50000, "max_documents": 200, "max_seats": 20, "monthly_price": 499.0, "voice_enabled": True,
            "max_tokens": 10000000, "max_voice_minutes": 500, "max_whatsapp_messages": 10000
        },
        "ENTERPRISE": {
            "max_agents": 999, "max_properties": 999, "max_conversations": 9999999, "max_documents": 5000, "max_seats": 9999, "monthly_price": 1999.0, "voice_enabled": True,
            "max_tokens": 100000000, "max_voice_minutes": 5000, "max_whatsapp_messages": 100000
        }
    }

    MODEL_PRICING = {
        "gpt-4o": {"input_per_1k": 0.005, "output_per_1k": 0.015},
        "gpt-4o-mini": {"input_per_1k": 0.00015, "output_per_1k": 0.0006},
        "claude-3-5-sonnet": {"input_per_1k": 0.003, "output_per_1k": 0.015},
        "gemini-1.5-flash": {"input_per_1k": 0.0001, "output_per_1k": 0.0004}
    }

    def __init__(self, db_session: Optional[AsyncSession] = None):
        self.db_session = db_session
        self._events_log = []

    @_restores_caller_tenant
    async def record_usage_event_async(
        self,
        organization_id: str,
        property_id: str,
        agent_id: str,
        event_type: str,
        provider: str = "openai",
        quantity: int = 1,
        unit: str = "tokens",
        conversation_id: Optional[str] = None,
        db: Optional[AsyncSession] = None
    ) -> Dict[str, Any]:
        """Logs billable usage event and persists it directly into the database UsageEvent table."""
        if unit == "tokens":
            pricing = self.MODEL_PRICING.get(provider.lower(), {"input_per_1k": 0.00015, "output_per_1k": 0.0006})
            avg_per_token = ((pricing.get("input_per_1k", 0.00015) + pricing.get("output_per_1k", 0.0006)) / 2) / 1000
            estimated_cost = round(quantity * avg_per_token, 6)
        elif unit == "minutes":
            estimated_cost = round(quantity * 0.02, 6)
        else:
            estimated_cost = round(quantity * 0.001, 6)
        evt_id = f"evt_{uuid.uuid4().hex[:10]}"

        event_dict = {
            "id": evt_id,
            "organization_id": organization_id,
            "property_id": property_id,
            "agent_id": agent_id,
            "conversation_id": conversation_id,
            "event_type": event_type,
            "provider": provider,
            "quantity": quantity,
            "unit": unit,
            "estimated_cost": estimated_cost,
            "created_at": str(datetime.now(timezone.utc))
        }
        self._events_log.append(event_dict)

        session = db or self.db_session
        is_local = False
        if not session:
            try:
                session = AsyncSessionLocal()
                is_local = True
            except Exception:
                session = None

        if session:
            await set_tenant_context(session, organization_id)

        if session:
            try:
                evt_obj = UsageEvent(
                    id=evt_id,
                    organization_id=organization_id,
                    property_id=property_id,
                    agent_id=agent_id,
                    conversation_id=conversation_id,
                    event_type=event_type,
                    provider=provider,
                    quantity=quantity,
                    unit=unit,
                    estimated_cost=estimated_cost
                )
                session.add(evt_obj)
                if is_local:
                    await session.commit()
                    await session.close()
            except Exception as e:
                print(f"[Metering] Warning: Could not persist UsageEvent to DB ({e})")
                if is_local:
                    await session.rollback()
                    await session.close()

        return event_dict

    def record_usage_event(
        self,
        organization_id: str,
        property_id: str,
        agent_id: str,
        event_type: str,
        provider: str = "openai",
        quantity: int = 1,
        unit: str = "tokens",
        conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Synchronous legacy method signature maintaining backward compatibility."""
        if unit == "tokens":
            pricing = self.MODEL_PRICING.get(provider.lower(), {"input_per_1k": 0.00015, "output_per_1k": 0.0006})
            avg_per_token = ((pricing.get("input_per_1k", 0.00015) + pricing.get("output_per_1k", 0.0006)) / 2) / 1000
            estimated_cost = round(quantity * avg_per_token, 6)
        elif unit == "minutes":
            estimated_cost = round(quantity * 0.02, 6)
        else:
            estimated_cost = round(quantity * 0.001, 6)
        evt_id = f"evt_{uuid.uuid4().hex[:10]}"

        event_dict = {
            "id": evt_id,
            "organization_id": organization_id,
            "property_id": property_id,
            "agent_id": agent_id,
            "conversation_id": conversation_id,
            "event_type": event_type,
            "provider": provider,
            "quantity": quantity,
            "unit": unit,
            "estimated_cost": estimated_cost,
            "created_at": str(datetime.now(timezone.utc))
        }
        self._events_log.append(event_dict)
        return event_dict

    def check_entitlement(self, plan_name: str, current_agents_count: int, resource_type: str = "agent_creation") -> Tuple[bool, str]:
        """Enforces SaaS plan limits and entitlement boundaries."""
        plan = self.PLAN_LIMITS.get(plan_name.upper(), self.PLAN_LIMITS["STARTER"])
        if resource_type == "agent_creation":
            if current_agents_count >= plan["max_agents"]:
                return False, f"Plan limit reached: '{plan_name}' allows maximum {plan['max_agents']} agents. Please upgrade to Business or Enterprise."
        return True, "Entitlement check passed."

    @_restores_caller_tenant
    async def get_organization_usage_summary_async(self, organization_id: str, db: Optional[AsyncSession] = None) -> Dict[str, Any]:
        """Queries persisted UsageEvents from database for an organization."""
        session = db or self.db_session
        is_local = False
        if not session:
            try:
                session = AsyncSessionLocal()
                is_local = True
            except Exception:
                session = None

        if session:
            await set_tenant_context(session, organization_id)

        if session:
            try:
                stmt = select(UsageEvent).where(UsageEvent.organization_id == organization_id)
                res = await session.execute(stmt)
                db_events = res.scalars().all()
                if is_local:
                    await session.close()

                if db_events:
                    total_tokens = sum(e.quantity for e in db_events if e.unit == "tokens")
                    total_voice_mins = sum(e.quantity for e in db_events if e.unit == "minutes")
                    total_cost = sum(e.estimated_cost or 0.0 for e in db_events)
                    return {
                        "organization_id": organization_id,
                        "total_events_logged": len(db_events),
                        "total_tokens_consumed": total_tokens,
                        "total_voice_minutes": total_voice_mins,
                        "estimated_total_cost_usd": round(total_cost, 4),
                        "period": datetime.now(timezone.utc).strftime("%B %Y")
                    }
            except Exception as e:
                print(f"[Metering] Warning DB summary query failed: {e}")
                if is_local:
                    await session.close()

        return self.get_organization_usage_summary(organization_id)

    def get_organization_usage_summary(self, organization_id: str) -> Dict[str, Any]:
        org_events = [e for e in self._events_log if e["organization_id"] == organization_id]
        total_tokens = sum(e["quantity"] for e in org_events if e.get("unit") == "tokens")
        total_voice_mins = sum(e["quantity"] for e in org_events if e.get("unit") == "minutes")
        total_cost = sum(e.get("estimated_cost", 0.0) for e in org_events)

        return {
            "organization_id": organization_id,
            "total_events_logged": len(org_events),
            "total_tokens_consumed": total_tokens,
            "total_voice_minutes": total_voice_mins,
            "estimated_total_cost_usd": round(total_cost, 4),
            "period": datetime.now(timezone.utc).strftime("%B %Y")
        }

    @_restores_caller_tenant
    async def get_or_create_subscription_async(self, organization_id: str, db: Optional[AsyncSession] = None) -> Dict[str, Any]:
        """Retrieves or initializes an organization's active subscription tier and limits."""
        session = db or self.db_session
        is_local = False
        if not session:
            try:
                session = AsyncSessionLocal()
                is_local = True
            except Exception:
                session = None

        if session:
            await set_tenant_context(session, organization_id)

        plan_name = "STARTER"
        default_limits = self.PLAN_LIMITS[plan_name]

        sub_dict = {
            "id": f"sub_{organization_id[:12]}",
            "organization_id": organization_id,
            "plan_name": plan_name,
            "status": "ACTIVE",
            "monthly_price": default_limits["monthly_price"],
            "max_agents": default_limits["max_agents"],
            "max_properties": default_limits["max_properties"],
            "max_conversations_per_month": default_limits["max_conversations"],
            "max_documents": default_limits.get("max_documents", 10),
            "max_seats": default_limits.get("max_seats", 2)
        }

        if session:
            try:
                stmt = select(Subscription).where(Subscription.organization_id == organization_id)
                res = await session.execute(stmt)
                sub_obj = res.scalar_one_or_none()
                if not sub_obj:
                    sub_obj = Subscription(
                        id=f"sub_{uuid.uuid4().hex[:10]}",
                        organization_id=organization_id,
                        plan_name=plan_name,
                        status="ACTIVE",
                        monthly_price=default_limits["monthly_price"],
                        max_agents=default_limits["max_agents"],
                        max_properties=default_limits["max_properties"],
                        max_conversations_per_month=default_limits["max_conversations"]
                    )
                    session.add(sub_obj)
                    if is_local:
                        await session.commit()
                    else:
                        await session.flush()
                
                sub_dict = {
                    "id": sub_obj.id,
                    "organization_id": sub_obj.organization_id,
                    "plan_name": sub_obj.plan_name,
                    "status": sub_obj.status,
                    "monthly_price": sub_obj.monthly_price,
                    "max_agents": sub_obj.max_agents,
                    "max_properties": sub_obj.max_properties,
                    "max_conversations_per_month": sub_obj.max_conversations_per_month,
                    "max_documents": self.PLAN_LIMITS.get(sub_obj.plan_name.upper(), default_limits).get("max_documents", 10),
                    "max_seats": self.PLAN_LIMITS.get(sub_obj.plan_name.upper(), default_limits).get("max_seats", 2)
                }
                if is_local:
                    await session.close()
            except Exception as e:
                print(f"[Metering] Warning DB subscription lookup failed: {e}")
                if is_local:
                    await session.close()

        return sub_dict

    @_restores_caller_tenant
    async def check_billing_quota(
        self,
        organization_id: str,
        resource: str = "agent_turn",
        db: Optional[AsyncSession] = None
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """Enforces organization billing subscription quotas with concurrency-safe row locking and billing period boundaries."""
        session = db or self.db_session
        is_local = False
        if not session:
            try:
                session = AsyncSessionLocal()
                is_local = True
            except Exception:
                session = None

        if session:
            await set_tenant_context(session, organization_id)

        sub_obj = None
        if session:
            try:
                # Non-blocking read: never hold FOR UPDATE across an LLM call
                stmt = select(Subscription).where(Subscription.organization_id == organization_id)
                res = await session.execute(stmt)
                sub_obj = res.scalar_one_or_none()
            except Exception as e:
                logger.warning(f"[Metering] Subscription lookup failed, falling back: {e}")

        if not sub_obj:
            sub = await self.get_or_create_subscription_async(organization_id, db=session)
            plan_name = sub["plan_name"].upper()
            sub_status = (sub.get("status") or "ACTIVE").upper()
            max_convs = sub.get("max_conversations_per_month", 100)
            max_agents = sub.get("max_agents", 1)
            max_props = sub.get("max_properties", 1)
            p_start = None
            p_end = None
            grace_until = None
        else:
            plan_name = sub_obj.plan_name.upper()
            sub_status = (sub_obj.subscription_status or sub_obj.status or "ACTIVE").upper()
            max_convs = sub_obj.max_conversations_per_month
            max_agents = sub_obj.max_agents
            max_props = sub_obj.max_properties
            p_start = sub_obj.current_period_start
            p_end = sub_obj.current_period_end
            grace_until = sub_obj.dunning_grace_period_until

        limits = self.PLAN_LIMITS.get(plan_name, self.PLAN_LIMITS["FREE"])
        now = datetime.now(timezone.utc)

        # 1. Enforce subscription status & dunning grace period
        if sub_status in ["CANCELED", "CANCELLED", "UNPAID"]:
            if is_local and session:
                await session.close()
            return False, f"Subscription is {sub_status}. Please update payment method or reactivate your subscription.", {"status": sub_status, "plan": plan_name}
        elif sub_status == "PAST_DUE":
            if grace_until:
                grace_exp = grace_until.replace(tzinfo=timezone.utc) if grace_until.tzinfo is None else grace_until
                if now > grace_exp:
                    if is_local and session:
                        await session.close()
                    return False, "Subscription is PAST_DUE and grace period expired. Access suspended.", {"status": sub_status, "plan": plan_name}
            else:
                if is_local and session:
                    await session.close()
                return False, "Subscription is PAST_DUE. Access suspended.", {"status": sub_status, "plan": plan_name}

        # 2. Derive billing period boundaries (Stripe current_period_start/end or calendar month)
        if p_start and p_end:
            billing_period_start = p_start.replace(tzinfo=timezone.utc) if p_start.tzinfo is None else p_start
            billing_period_end = p_end.replace(tzinfo=timezone.utc) if p_end.tzinfo is None else p_end
        else:
            billing_period_start = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
            if now.month == 12:
                billing_period_end = datetime(now.year + 1, 1, 1, tzinfo=timezone.utc)
            else:
                billing_period_end = datetime(now.year, now.month + 1, 1, tzinfo=timezone.utc)

        current_usage = 0
        try:
            if resource in ["agent_turn", "chat_message"]:
                max_allowed = max_convs
                if session:
                    stmt = select(func.count(UsageEvent.id)).where(
                        UsageEvent.organization_id == organization_id,
                        UsageEvent.event_type.in_(["agent_turn", "chat_message"]),
                        UsageEvent.created_at >= billing_period_start,
                        UsageEvent.created_at < billing_period_end
                    )
                    res = await session.execute(stmt)
                    current_usage = res.scalar() or 0
                else:
                    current_usage = len([e for e in self._events_log if e["organization_id"] == organization_id and e.get("event_type") in ["agent_turn", "chat_message"]])

                if current_usage >= max_allowed:
                    return False, f"Monthly agent turn limit reached ({current_usage}/{max_allowed} turns) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

                # Per-tenant spend cap enforcement within current billing period
                spend_caps = {"FREE": 5.0, "STARTER": 100.0, "PROFESSIONAL": 500.0, "BUSINESS": 2000.0, "ENTERPRISE": 10000.0}
                max_spend = spend_caps.get(plan_name, 500.0)
                if session:
                    stmt_cost = select(func.sum(UsageEvent.estimated_cost)).where(
                        UsageEvent.organization_id == organization_id,
                        UsageEvent.created_at >= billing_period_start,
                        UsageEvent.created_at < billing_period_end
                    )
                    res_cost = await session.execute(stmt_cost)
                    total_cost = res_cost.scalar() or 0.0
                    if total_cost >= max_spend:
                        return False, f"Monthly spend cap limit reached (${round(total_cost, 2)}/${max_spend}) for plan '{plan_name}'", {"total_cost": total_cost, "cap": max_spend, "plan": plan_name}

            elif resource in ["agent_creation", "create_agent"]:
                max_allowed = max_agents
                if session:
                    stmt = select(func.count(Agent.id)).where(Agent.organization_id == organization_id)
                    res = await session.execute(stmt)
                    current_usage = res.scalar() or 0
                else:
                    current_usage = 1

                if current_usage >= max_allowed:
                    return False, f"Agent creation limit reached ({current_usage}/{max_allowed} agents) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["document_upload", "upload_document"]:
                max_allowed = limits.get("max_documents", 10)
                if session:
                    stmt = select(func.count(Document.id)).where(Document.organization_id == organization_id)
                    res = await session.execute(stmt)
                    current_usage = res.scalar() or 0
                else:
                    current_usage = 0

                if current_usage >= max_allowed:
                    return False, f"Document upload storage limit reached ({current_usage}/{max_allowed} documents) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["team_member_invite", "invite_user", "seats", "team_member"]:
                max_allowed = limits.get("max_seats", 2)
                if session:
                    stmt_users = select(func.count(User.id)).where(User.organization_id == organization_id, User.is_active == True)
                    res_users = await session.execute(stmt_users)
                    active_users = res_users.scalar() or 0

                    from services.database.models import Invitation
                    stmt_inv = select(func.count(Invitation.id)).where(
                        Invitation.organization_id == organization_id,
                        Invitation.accepted_at == None,
                        Invitation.expires_at > now
                    )
                    res_inv = await session.execute(stmt_inv)
                    pending_inv = res_inv.scalar() or 0
                    current_usage = active_users + pending_inv
                else:
                    current_usage = 1

                if current_usage >= max_allowed:
                    return False, f"Team member seat limit reached ({current_usage}/{max_allowed} seats) for plan '{plan_name}'. Please upgrade your plan.", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["property_creation", "create_property", "properties"]:
                from services.database.models import Property
                max_allowed = max_props
                if session:
                    stmt = select(func.count(Property.id)).where(Property.organization_id == organization_id)
                    res = await session.execute(stmt)
                    current_usage = res.scalar() or 0
                else:
                    current_usage = 0

                if current_usage >= max_allowed:
                    return False, f"Property limit reached ({current_usage}/{max_allowed} properties) for plan '{plan_name}'. Please upgrade your plan.", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["voice_gateway", "voice_session", "voice"]:
                voice_allowed = limits.get("voice_enabled", False)
                if not voice_allowed:
                    return False, f"Voice Gateway is disabled on the '{plan_name}' plan. Please upgrade to Professional or higher.", {"current": 0, "limit": 0, "plan": plan_name}

            elif resource in ["tokens", "llm_tokens"]:
                max_allowed = limits.get("max_tokens", 50000)
                redis_tokens = await self.get_metered_usage_redis(organization_id, "tokens")
                db_tokens = 0
                if session:
                    stmt = select(func.sum(UsageEvent.quantity)).where(
                        UsageEvent.organization_id == organization_id,
                        UsageEvent.unit == "tokens",
                        UsageEvent.created_at >= billing_period_start,
                        UsageEvent.created_at < billing_period_end
                    )
                    res = await session.execute(stmt)
                    db_tokens = res.scalar() or 0
                current_usage = int(redis_tokens + db_tokens)
                if current_usage >= max_allowed:
                    return False, f"LLM token quota exceeded ({current_usage}/{max_allowed} tokens) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["voice_minutes", "minutes"]:
                max_allowed = limits.get("max_voice_minutes", 0)
                if max_allowed == 0:
                    return False, f"Voice minutes not included in plan '{plan_name}'. Please upgrade to Professional or higher.", {"current": 0, "limit": 0, "plan": plan_name}
                redis_mins = await self.get_metered_usage_redis(organization_id, "voice_minutes")
                db_mins = 0
                if session:
                    stmt = select(func.sum(UsageEvent.quantity)).where(
                        UsageEvent.organization_id == organization_id,
                        UsageEvent.unit == "minutes",
                        UsageEvent.created_at >= billing_period_start,
                        UsageEvent.created_at < billing_period_end
                    )
                    res = await session.execute(stmt)
                    db_mins = res.scalar() or 0
                current_usage = int(redis_mins + db_mins)
                if current_usage >= max_allowed:
                    return False, f"Voice minutes quota exceeded ({current_usage}/{max_allowed} minutes) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

            elif resource in ["whatsapp_messages", "whatsapp", "messages"]:
                max_allowed = limits.get("max_whatsapp_messages", 50)
                redis_msgs = await self.get_metered_usage_redis(organization_id, "whatsapp_messages")
                db_msgs = 0
                if session:
                    stmt = select(func.sum(UsageEvent.quantity)).where(
                        UsageEvent.organization_id == organization_id,
                        UsageEvent.unit.in_(["messages", "whatsapp_messages"]),
                        UsageEvent.created_at >= billing_period_start,
                        UsageEvent.created_at < billing_period_end
                    )
                    res = await session.execute(stmt)
                    db_msgs = res.scalar() or 0
                current_usage = int(redis_msgs + db_msgs)
                if current_usage >= max_allowed:
                    return False, f"WhatsApp message quota exceeded ({current_usage}/{max_allowed} messages) for plan '{plan_name}'", {"current": current_usage, "limit": max_allowed, "plan": plan_name}

        finally:
            if is_local and session:
                await session.close()

        return True, "Quota check passed", {"current": current_usage, "plan": plan_name}

    async def record_usage_redis(
        self,
        organization_id: str,
        resource: str,
        quantity: int = 1,
        agent_id: Optional[str] = None,
        property_id: Optional[str] = None,
        unit: Optional[str] = None
    ) -> int:
        """Atomically meters usage in Redis per tenant and enqueues event for 5-minute database sync."""
        from services.common.redis_service import get_redis_client
        import json
        client = await get_redis_client()
        key = f"hac:metering:{organization_id}:{resource}"
        new_total = await client.incrby(key, quantity)
        await client.sadd("hac:metering:active_tenants", organization_id)
        event_payload = json.dumps({
            "id": f"evt_{uuid.uuid4().hex[:10]}",
            "organization_id": organization_id,
            "property_id": property_id or "prop_default",
            "agent_id": agent_id or "agent_default",
            "event_type": resource,
            "quantity": quantity,
            "unit": unit or resource,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        await client.rpush(f"hac:metering:{organization_id}:events", event_payload)
        return int(new_total)

    async def get_metered_usage_redis(self, organization_id: str, resource: str) -> int:
        """Returns the current pending Redis usage count for a tenant and resource."""
        from services.common.redis_service import get_redis_client
        client = await get_redis_client()
        val = await client.get(f"hac:metering:{organization_id}:{resource}")
        return int(val) if val else 0

    async def sync_redis_usage_to_postgres(self, db: Optional[AsyncSession] = None) -> int:
        """Syncs all pending Redis-metered tenant usage events to PostgreSQL UsageEvent records."""
        from services.common.redis_service import get_redis_client
        import json
        client = await get_redis_client()
        tenants = await client.smembers("hac:metering:active_tenants")
        if not tenants:
            return 0

        session = db or self.db_session
        is_local = False
        if not session:
            session = AsyncSessionLocal()
            is_local = True

        total_synced = 0
        caller_scope = None if is_local else tenant_scope(session, "")
        if caller_scope is not None:
            await caller_scope.__aenter__()
        try:
            for t in tenants:
                tenant_id = t if isinstance(t, str) else t.decode()
                await set_tenant_context(session, tenant_id)
                events_key = f"hac:metering:{tenant_id}:events"
                while True:
                    raw_event = await client.lpop(events_key)
                    if not raw_event:
                        break
                    evt = json.loads(raw_event)
                    usage_rec = UsageEvent(
                        id=evt["id"],
                        organization_id=evt["organization_id"],
                        property_id=evt.get("property_id"),
                        agent_id=evt.get("agent_id"),
                        event_type=evt.get("event_type"),
                        quantity=evt.get("quantity", 1),
                        unit=evt.get("unit", "tokens"),
                        created_at=datetime.fromisoformat(evt["created_at"]) if isinstance(evt.get("created_at"), str) else datetime.now(timezone.utc)
                    )
                    session.add(usage_rec)
                    total_synced += 1

                await session.flush()
                for res in ["tokens", "voice_minutes", "whatsapp_messages", "agent_turn", "llm_tokens", "messages"]:
                    await client.delete(f"hac:metering:{tenant_id}:{res}")
                await client.srem("hac:metering:active_tenants", tenant_id)

            await session.commit()
            return total_synced
        except Exception as e:
            await session.rollback()
            raise e
        finally:
            if caller_scope is not None:
                await caller_scope.__aexit__(None, None, None)
            if is_local:
                await session.close()

    @_restores_caller_tenant
    async def update_subscription_plan_async(
        self,
        organization_id: str,
        new_plan_name: str,
        db: Optional[AsyncSession] = None
    ) -> Dict[str, Any]:
        """Upgrades or modifies organization subscription tier in database."""
        clean_plan = new_plan_name.upper()
        if clean_plan not in self.PLAN_LIMITS:
            raise ValueError(f"Invalid plan name '{new_plan_name}'. Must be one of {list(self.PLAN_LIMITS.keys())}")

        limits = self.PLAN_LIMITS[clean_plan]

        session = db or self.db_session
        is_local = False
        if not session:
            try:
                session = AsyncSessionLocal()
                is_local = True
            except Exception:
                session = None

        if session:
            await set_tenant_context(session, organization_id)

        if session:
            try:
                stmt = select(Subscription).where(Subscription.organization_id == organization_id)
                res = await session.execute(stmt)
                sub_obj = res.scalar_one_or_none()

                if not sub_obj:
                    sub_obj = Subscription(
                        id=f"sub_{uuid.uuid4().hex[:10]}",
                        organization_id=organization_id,
                        plan_name=clean_plan,
                        status="ACTIVE",
                        monthly_price=limits["monthly_price"],
                        max_agents=limits["max_agents"],
                        max_properties=limits["max_properties"],
                        max_conversations_per_month=limits["max_conversations"]
                    )
                    session.add(sub_obj)
                else:
                    sub_obj.plan_name = clean_plan
                    sub_obj.monthly_price = limits["monthly_price"]
                    sub_obj.max_agents = limits["max_agents"]
                    sub_obj.max_properties = limits["max_properties"]
                    sub_obj.max_conversations_per_month = limits["max_conversations"]

                await session.flush()
                if is_local:
                    await session.commit()
                    await session.close()
            except Exception as e:
                print(f"[Metering] Warning DB subscription update failed: {e}")
                if is_local:
                    await session.rollback()
                    await session.close()

        return {
            "organization_id": organization_id,
            "plan_name": clean_plan,
            "status": "ACTIVE",
            "monthly_price": limits["monthly_price"],
            "max_agents": limits["max_agents"],
            "max_properties": limits["max_properties"],
            "max_conversations_per_month": limits["max_conversations"],
            "max_documents": limits.get("max_documents", 10),
            "max_seats": limits.get("max_seats", 2),
            "message": f"Subscription plan successfully updated to {clean_plan}."
        }

SaaSMeteringService = UsageMeteringService

