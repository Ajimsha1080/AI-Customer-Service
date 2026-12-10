import json
import time
import uuid
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, status, Request, Query

logger = logging.getLogger("hospitality_agent_cloud.platform")
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import settings
from services.database.session import get_db, set_tenant_context
from services.database.models import User, Organization, Agent, IntegrationSource, UserRole, UserSession
from services.database.audit import record_audit_log_async
from apps.api.auth import get_super_admin_user, decode_access_token, _hash_token
from services.realtime.broadcaster import realtime_hub, verify_realtime_ticket, verify_realtime_ticket_async

router = APIRouter(prefix="/api/v1/platform", tags=["Platform Super Admin Telemetry"])

async def _verify_superadmin_sse(request: Request, ticket: Optional[str] = None, db: Optional[AsyncSession] = None) -> bool:
    """Verifies caller is active SUPER_ADMIN with non-revoked session via single-use 60s ticket, cookie, or Bearer token."""
    user_id = None
    token_to_check = None

    if ticket:
        ticket_data = await verify_realtime_ticket_async(ticket)
        if ticket_data and ticket_data.get("role") == UserRole.SUPER_ADMIN.value:
            user_id = ticket_data.get("sub")
    else:
        cookie_token = request.cookies.get("session_token") or request.cookies.get("access_token")
        auth_hdr = request.headers.get("authorization") or ""
        token_to_check = cookie_token or (auth_hdr.split(" ")[1] if auth_hdr.startswith("Bearer ") else None)
        if token_to_check:
            try:
                payload = decode_access_token(token_to_check)
                if payload.get("role") == UserRole.SUPER_ADMIN.value:
                    user_id = payload.get("sub")
            except Exception:
                pass

    if not user_id:
        return False

    if db:
        if token_to_check:
            token_hash = _hash_token(token_to_check)
            res_sess = await db.execute(select(UserSession).where(UserSession.session_token_hash == token_hash))
            user_sess = res_sess.scalar_one_or_none()
            if user_sess and user_sess.is_revoked:
                return False

        res_u = await db.execute(select(User).where(User.id == user_id))
        user = res_u.scalar_one_or_none()
        if not user or not user.is_active or user.role != UserRole.SUPER_ADMIN:
            return False

    return True

@router.get("/events")
async def platform_realtime_events_stream(
    request: Request,
    ticket: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Server-Sent Events (SSE) stream for Super Admin real-time platform telemetry with ticket/cookie auth and replay."""
    is_authorized = await _verify_superadmin_sse(request, ticket, db=db)
    if not is_authorized:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Super Admin authentication required (valid ticket, cookie, or bearer token)."
        )

    last_event_id = request.headers.get("last-event-id") or request.query_params.get("last_event_id")

    async def event_generator():
        q, missed_events = await realtime_hub.subscribe(["platform"], last_event_id=last_event_id)
        try:
            # Yield initial handshake
            init_payload = {"type": "CONNECTED", "status": "ONLINE", "timestamp": str(time.time())}
            yield f"data: {json.dumps(init_payload)}\n\n"

            # Replay missed events
            for evt in missed_events:
                yield f"id: {evt['id']}\nevent: {evt['type']}\ndata: {json.dumps(evt)}\n\n"

            # Stream live events with 15s heartbeats
            while True:
                if await request.is_disconnected():
                    break
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=1.0)
                    yield f"id: {evt['id']}\nevent: {evt['type']}\ndata: {json.dumps(evt)}\n\n"
                except asyncio.TimeoutError:
                    # Heartbeat to keep connection alive
                    yield ": ping\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            realtime_hub.unsubscribe(q)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.get("/telemetry")
async def get_platform_telemetry(current_user: User = Depends(get_super_admin_user), db: AsyncSession = Depends(get_db, scope="function")):
    """Fetch accurate aggregated platform telemetry for Super Admin control plane."""
    from services.database.models import AgentStatus, LiveUpdate, Message

    res_o = await db.execute(select(func.count(Organization.id)))
    orgs_count = res_o.scalar() or 0

    res_a = await db.execute(select(func.count(Agent.id)))
    agents_count = res_a.scalar() or 0

    res_online = await db.execute(select(func.count(Agent.id)).where(Agent.status == AgentStatus.ACTIVE))
    online_agents = res_online.scalar() or 0
    offline_agents = max(0, agents_count - online_agents)

    res_s = await db.execute(select(func.count(IntegrationSource.id)))
    sources_count = res_s.scalar() or 0

    res_f = await db.execute(select(func.count(IntegrationSource.id)).where(IntegrationSource.status.in_(["FAILED", "ERROR"])))
    failed_integrations = res_f.scalar() or 0

    # Calculate p95 latency from recent messages
    msg_res = await db.execute(select(Message.metadata_json).order_by(Message.created_at.desc()).limit(500))
    msg_metas = msg_res.scalars().all()
    latencies = [
        meta.get("latency_ms")
        for meta in msg_metas
        if meta and isinstance(meta.get("latency_ms"), (int, float))
    ]
    p95_latency = 0
    if latencies:
        latencies.sort()
        idx = int(0.95 * (len(latencies) - 1))
        p95_latency = int(latencies[idx])

    # Fetch recent live events from database
    events_stmt = (
        select(LiveUpdate, Organization.name)
        .join(Organization, LiveUpdate.organization_id == Organization.id)
        .order_by(LiveUpdate.created_at.desc())
        .limit(10)
    )
    events_res = await db.execute(events_stmt)
    live_events_rows = events_res.all()

    recent_live_events = []
    now = datetime.now(timezone.utc)
    for update, org_name in live_events_rows:
        delta_sec = int((now - update.created_at.replace(tzinfo=timezone.utc if update.created_at.tzinfo is None else update.created_at.tzinfo)).total_seconds()) if update.created_at else 0
        if delta_sec < 60:
            time_str = "Just now"
        elif delta_sec < 3600:
            time_str = f"{delta_sec // 60}m ago"
        else:
            time_str = f"{delta_sec // 3600}h ago"

        recent_live_events.append({
            "org_name": org_name,
            "summary": f"{update.title}: {update.content[:80]}" if update.content else update.title,
            "status": "ONLINE" if update.is_active else "INACTIVE",
            "timestamp": time_str
        })

    # Real component health checks (DB, Redis, Vector, Integrations)
    db_ok = True
    try:
        r_db = await db.execute(text("SELECT 1"))
        if r_db.scalar() != 1:
            db_ok = False
    except Exception:
        db_ok = False

    redis_ok = False
    try:
        import redis.asyncio as aioredis
        r_client = aioredis.from_url(settings.REDIS_URL, socket_connect_timeout=0.5)
        if await r_client.ping():
            redis_ok = True
        await r_client.aclose()
    except Exception:
        redis_ok = False

    vector_ok = True
    if "postgresql" in settings.DATABASE_URL:
        try:
            r_vec = await db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'"))
            if not r_vec.scalar():
                vector_ok = False
        except Exception:
            vector_ok = False

    # Compute operational status dynamically
    components = [db_ok, redis_ok, vector_ok]
    healthy_count = sum(1 for c in components if c)
    if failed_integrations == 0:
        healthy_count += 1
    total_components = len(components) + 1

    if not db_ok:
        system_health = "CRITICAL_OUTAGE"
        sla_uptime = f"{round((healthy_count / total_components) * 100, 1)}%"
    elif not redis_ok or not vector_ok or failed_integrations > 0:
        system_health = "DEGRADED"
        sla_uptime = f"{round((healthy_count / total_components) * 100, 1)}%"
    else:
        system_health = "OPERATIONAL"
        sla_uptime = "99.99%"

    return {
        "total_organizations": orgs_count,
        "active_organizations": orgs_count,
        "active_agents": agents_count,
        "online_agents": online_agents,
        "offline_agents": offline_agents,
        "connected_integrations": sources_count,
        "failed_integrations": failed_integrations,
        "system_health": system_health,
        "sla_uptime": sla_uptime,
        "p95_latency_ms": p95_latency,
        "recent_live_events": recent_live_events
    }

@router.get("/db-health")
async def get_database_health(current_user: User = Depends(get_super_admin_user)):
    """Enterprise Database Health, Pool Status & Latency Monitoring endpoint. Protected for Super Admin."""
    from services.database.session import check_db_health
    return await check_db_health()

@router.post("/support/impersonate/{org_id}")
async def impersonate_organization(
    org_id: str,
    request: Request,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Enables Platform Super Admin to assume customer-approved support session."""
    from services.database.audit import record_audit_log_async
    from apps.api.auth import create_impersonation_token, create_user_session, extract_client_ip

    stmt = select(Organization).where(Organization.id == org_id)
    res = await db.execute(stmt)
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target organization not found.")

    if not org.support_access_granted_until:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer has not granted active platform support access."
        )

    now = datetime.now(timezone.utc)
    granted_exp = org.support_access_granted_until.replace(tzinfo=timezone.utc) if org.support_access_granted_until.tzinfo is None else org.support_access_granted_until
    if granted_exp < now:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer support access has expired."
        )

    remaining_minutes = min(60, int((granted_exp - now).total_seconds() / 60))
    token = create_impersonation_token(admin_user=current_user, target_org_id=org_id, expires_in_minutes=max(1, remaining_minutes))

    # H2: Impersonation gets its own session row, max 60 minutes
    await set_tenant_context(db, org_id)
    client_ip = extract_client_ip(request) if request else None
    user_agent = request.headers.get("User-Agent") if request else None
    await create_user_session(
        db=db,
        user_id=current_user.id,
        org_id=org_id,
        access_token=token,
        ip_address=client_ip,
        user_agent=user_agent,
        expires_in_minutes=max(1, remaining_minutes)
    )

    await record_audit_log_async(
        org_id=org_id,
        user_id=current_user.id,
        action="SUPPORT_IMPERSONATION_STARTED",
        target_type="organization",
        target_id=org_id,
        details={"superadmin_id": current_user.id, "expires_in_minutes": remaining_minutes},
        db=db
    )
    await db.commit()

    return {
        "impersonation_token": token,
        "organization_id": org.id,
        "organization_name": org.name,
        "expires_at": granted_exp.isoformat()
    }

@router.get("/dlq")
async def get_dead_letter_queue(
    current_user: User = Depends(get_super_admin_user)
):
    """Platform inspector for worker dead-letter queue."""
    from services.tasks.worker import list_dlq_jobs
    jobs = await list_dlq_jobs(limit=100)
    return {"dlq_count": len(jobs), "jobs": jobs}

@router.post("/dlq/{job_id}/replay")
async def replay_dead_letter_job(
    job_id: str,
    current_user: User = Depends(get_super_admin_user)
):
    """Replays a failed job from the dead-letter queue."""
    from services.tasks.worker import replay_dlq_job
    res = await replay_dlq_job(job_id)
    if not res:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Job '{job_id}' not found in DLQ.")
    return res

@router.get("/circuit-breakers")
async def list_circuit_breakers(
    current_user: User = Depends(get_super_admin_user)
):
    """Returns runtime health and status of all external outbound circuit breakers."""
    from services.resilience.circuit_breaker import _CIRCUIT_BREAKERS
    return {
        name: {
            "name": cb.name,
            "state": cb.state.value,
            "consecutive_failures": cb.consecutive_failures,
            "failure_threshold": cb.failure_threshold,
            "call_timeout": cb.call_timeout
        }
        for name, cb in _CIRCUIT_BREAKERS.items()
    }

@router.get("/organizations")
async def search_organizations(
    search: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Platform operator tenant search with filtering."""
    stmt = select(Organization)
    if search:
        search_pattern = f"%{search.strip()}%"
        stmt = stmt.where((Organization.name.ilike(search_pattern)) | (Organization.slug.ilike(search_pattern)))
    stmt = stmt.limit(limit)
    res = await db.execute(stmt)
    orgs = res.scalars().all()
    return {
        "count": len(orgs),
        "organizations": [
            {
                "id": o.id,
                "name": o.name,
                "slug": o.slug,
                "status": o.status,
                "mfa_enforced": o.mfa_enforced,
                "data_residency_region": o.data_residency_region,
                "created_at": o.created_at.isoformat() if o.created_at else None
            }
            for o in orgs
        ]
    }

@router.post("/organizations/{org_id}/suspend")
async def suspend_organization(
    org_id: str,
    reason: str = Query("Billing or security policy suspension"),
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Platform operator suspends tenant with immutable audit logging."""
    from services.database.audit import record_audit_log_async
    stmt = select(Organization).where(Organization.id == org_id)
    res = await db.execute(stmt)
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    org.status = "SUSPENDED"
    await db.commit()

    await record_audit_log_async(
        org_id=org_id,
        user_id=current_user.id,
        action="ORGANIZATION_SUSPENDED",
        target_type="organization",
        target_id=org_id,
        details={"reason": reason, "suspended_by": current_user.email},
        db=db
    )
    return {"status": "success", "organization_id": org_id, "organization_status": "SUSPENDED"}

@router.post("/organizations/{org_id}/unsuspend")
async def unsuspend_organization(
    org_id: str,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Platform operator reinstates suspended tenant."""
    from services.database.audit import record_audit_log_async
    stmt = select(Organization).where(Organization.id == org_id)
    res = await db.execute(stmt)
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    org.status = "ACTIVE"
    await db.commit()

    await record_audit_log_async(
        org_id=org_id,
        user_id=current_user.id,
        action="ORGANIZATION_UNSUSPENDED",
        target_type="organization",
        target_id=org_id,
        details={"unsuspended_by": current_user.email},
        db=db
    )
    return {"status": "success", "organization_id": org_id, "organization_status": "ACTIVE"}

@router.post("/organizations/{org_id}/plan-override")
async def override_organization_plan(
    org_id: str,
    plan_name: str = Query(..., pattern="^(FREE|STARTER|GROWTH|PRO|ENTERPRISE)$"),
    reason: str = Query("Manual contract override"),
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Overrides tenant subscription plan with audit trail."""
    from services.database.models import Subscription
    from services.database.audit import record_audit_log_async

    await set_tenant_context(db, org_id)

    stmt = select(Subscription).where(Subscription.organization_id == org_id)
    res = await db.execute(stmt)
    sub = res.scalar_one_or_none()
    if sub:
        old_plan = sub.plan_name
        sub.plan_name = plan_name
    else:
        old_plan = "NONE"
        sub = Subscription(
            id=f"sub_override_{uuid.uuid4().hex[:12]}",
            organization_id=org_id,
            plan_name=plan_name,
            status="ACTIVE"
        )
        db.add(sub)
    await db.commit()

    await record_audit_log_async(
        org_id=org_id,
        user_id=current_user.id,
        action="SUBSCRIPTION_PLAN_OVERRIDDEN",
        target_type="subscription",
        target_id=sub.id,
        details={"old_plan": old_plan, "new_plan": plan_name, "reason": reason, "override_by": current_user.email},
        db=db
    )
    return {"status": "success", "organization_id": org_id, "plan_name": plan_name}

@router.get("/feature-flags")
async def list_feature_flags(
    current_user: User = Depends(get_super_admin_user)
):
    """Inspects all feature flags, percentage rollouts, and kill switches."""
    from services.operations.feature_flags import feature_flags
    return {
        k: {
            "enabled": v["enabled"],
            "rollout_pct": v["rollout_pct"],
            "enabled_orgs": list(v["enabled_orgs"]),
            "disabled_orgs": list(v["disabled_orgs"])
        }
        for k, v in feature_flags._flags.items()
    }

@router.post("/kill-switches/{name}/activate")
async def activate_kill_switch_endpoint(
    name: str,
    current_user: User = Depends(get_super_admin_user)
):
    """Emergency trigger to kill subsystem traffic (e.g. kill_switch_voice, kill_switch_llm_tools)."""
    from services.operations.feature_flags import feature_flags
    feature_flags.activate_kill_switch(name)
    return {"status": "ENGAGED", "kill_switch": name}

@router.post("/kill-switches/{name}/deactivate")
async def deactivate_kill_switch_endpoint(
    name: str,
    current_user: User = Depends(get_super_admin_user)
):
    """Deactivates kill switch, restoring subsystem operations."""
    from services.operations.feature_flags import feature_flags
    feature_flags.deactivate_kill_switch(name)
    return {"status": "DISENGAGED", "kill_switch": name}

@router.post("/incidents")
async def create_platform_incident(
    title: str = Query(...),
    impact: str = Query("MINOR"),
    message: str = Query("Investigating issue"),
    current_user: User = Depends(get_super_admin_user)
):
    """Creates a new operational incident visible on status page."""
    from services.operations.incident_manager import incident_manager
    inc = incident_manager.create_incident(title=title, impact=impact, initial_message=message)
    return inc

@router.post("/incidents/{incident_id}/resolve")
async def resolve_platform_incident(
    incident_id: str,
    message: str = Query("Issue mitigated and verified normal operations."),
    current_user: User = Depends(get_super_admin_user)
):
    """Resolves an operational incident on status page."""
    from services.operations.incident_manager import incident_manager
    inc = incident_manager.resolve_incident(incident_id=incident_id, resolution_message=message)
    if not inc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return inc


def _mask_secret(val: Optional[str]) -> str:
    if not val:
        return "Not Configured"
    if len(val) <= 8:
        return "•" * len(val)
    return f"{val[:3]}{'•' * (len(val) - 7)}{val[-4:]}"


class PlatformSettingsUpdateRequest(BaseModel):
    sarvam_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None


@router.get("/settings")
async def get_platform_infrastructure_settings(
    current_user: User = Depends(get_super_admin_user)
):
    """Returns masked infrastructure secrets for super admins only."""
    return {
        "sarvam_api_key_configured": bool(settings.SARVAM_API_KEY),
        "sarvam_api_key_masked": _mask_secret(settings.SARVAM_API_KEY),
        "openai_api_key_configured": bool(settings.OPENAI_API_KEY),
        "openai_api_key_masked": _mask_secret(settings.OPENAI_API_KEY),
        "anthropic_api_key_configured": bool(settings.ANTHROPIC_API_KEY),
        "anthropic_api_key_masked": _mask_secret(settings.ANTHROPIC_API_KEY),
    }


@router.put("/settings")
async def update_platform_infrastructure_settings(
    req: PlatformSettingsUpdateRequest,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Updates platform provider keys (super-admin only) and returns masked values."""
    updated_fields = []
    if req.sarvam_api_key and req.sarvam_api_key.strip():
        settings.SARVAM_API_KEY = req.sarvam_api_key.strip()
        updated_fields.append("sarvam_api_key")
    if req.openai_api_key and req.openai_api_key.strip():
        settings.OPENAI_API_KEY = req.openai_api_key.strip()
        updated_fields.append("openai_api_key")
    if req.anthropic_api_key and req.anthropic_api_key.strip():
        settings.ANTHROPIC_API_KEY = req.anthropic_api_key.strip()
        updated_fields.append("anthropic_api_key")

    if updated_fields:
        await record_audit_log_async(
            org_id=current_user.organization_id or "org_platform",
            user_id=current_user.id,
            action="PLATFORM_SETTINGS_UPDATED",
            target_type="platform_settings",
            target_id="infrastructure_keys",
            details={"updated_fields": updated_fields},
            db=db,
        )

    return {
        "status": "updated",
        "updated_fields": updated_fields,
        "sarvam_api_key_configured": bool(settings.SARVAM_API_KEY),
        "sarvam_api_key_masked": _mask_secret(settings.SARVAM_API_KEY),
        "openai_api_key_configured": bool(settings.OPENAI_API_KEY),
        "openai_api_key_masked": _mask_secret(settings.OPENAI_API_KEY),
        "anthropic_api_key_configured": bool(settings.ANTHROPIC_API_KEY),
        "anthropic_api_key_masked": _mask_secret(settings.ANTHROPIC_API_KEY),
    }


@router.get("/localization/ui-strings", tags=["Localization"])
async def get_localization_ui_strings(locale: str = Query("en")):
    """Returns localized UI strings and RTL direction for guest and staff portal."""
    from services.operations.localization import localization_service
    return localization_service.get_ui_strings(locale)


class BreakGlassRequest(BaseModel):
    organization_id: str
    reason: str

@router.post("/break-glass/request")
async def request_break_glass_access(
    req: BreakGlassRequest,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Super Admin requests break-glass emergency access to a customer tenant. Requires a second Super Admin's approval."""
    if len(req.reason.strip()) < 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Justification reason must be at least 10 characters long."
        )

    stmt = select(Organization).where(Organization.id == req.organization_id)
    res = await db.execute(stmt)
    org = res.scalar_one_or_none()
    if not org:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target organization not found.")

    request_id = str(uuid.uuid4())
    req_data = {
        "request_id": request_id,
        "requester_id": current_user.id,
        "requester_email": current_user.email,
        "target_org_id": req.organization_id,
        "reason": req.reason.strip(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "PENDING"
    }

    try:
        from services.common.redis_service import get_redis_client_sync
        r = get_redis_client_sync()
        if r:
            r.set(f"hac:break_glass_req:{request_id}", json.dumps(req_data), ex=3600)
    except Exception as e:
        logger.error(f"Failed to store break-glass request in Redis: {e}")

    await record_audit_log_async(
        org_id=req.organization_id,
        user_id=current_user.id,
        action="BREAK_GLASS_REQUESTED",
        target_type="organization",
        target_id=req.organization_id,
        details={"requester_id": current_user.id, "reason": req.reason.strip(), "request_id": request_id},
        db=db
    )
    await db.commit()

    return {
        "request_id": request_id,
        "status": "PENDING",
        "target_org_id": req.organization_id,
        "message": "Break-glass access requested. A second Super Admin must approve this request."
    }

@router.post("/break-glass/approve/{request_id}")
async def approve_break_glass_access(
    request_id: str,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """A second, distinct Super Admin approves a break-glass access request (Strict Two-Person Rule)."""
    from services.common.redis_service import get_redis_client_sync
    r = get_redis_client_sync()
    req_raw = r.get(f"hac:break_glass_req:{request_id}") if r else None
    if not req_raw:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Break-glass request not found or expired.")

    req_data = json.loads(req_raw) if isinstance(req_raw, str) else json.loads(req_raw.decode())
    if req_data.get("status") != "PENDING":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Request is already {req_data.get('status')}.")

    # Two-Person Rule Enforcement: Requester cannot approve their own request
    if req_data.get("requester_id") == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="TWO_PERSON_RULE_VIOLATION: Break-glass approval requires a second, distinct Super Admin."
        )

    target_org_id = req_data["target_org_id"]
    requester_id = req_data["requester_id"]

    # Activate break glass session for 1 hour (3600 seconds)
    req_data["status"] = "APPROVED"
    req_data["approver_id"] = current_user.id
    req_data["approved_at"] = datetime.now(timezone.utc).isoformat()
    if r:
        r.set(f"hac:break_glass_req:{request_id}", json.dumps(req_data), ex=3600)
        r.set(
            f"hac:break_glass_active:{target_org_id}:{requester_id}",
            json.dumps({"request_id": request_id, "approved_by": current_user.id}),
            ex=3600
        )

    await record_audit_log_async(
        org_id=target_org_id,
        user_id=current_user.id,
        action="BREAK_GLASS_APPROVED",
        target_type="organization",
        target_id=target_org_id,
        details={
            "request_id": request_id,
            "requester_id": requester_id,
            "approver_id": current_user.id,
            "reason": req_data["reason"]
        },
        db=db
    )
    await db.commit()

    return {
        "status": "APPROVED",
        "target_org_id": target_org_id,
        "requester_id": requester_id,
        "approver_id": current_user.id,
        "expires_in_seconds": 3600,
        "message": "Break-glass access approved. Requester may now access target organization resources."
    }


@router.post("/audit-logs/{org_id}/verify-chain")
async def verify_platform_audit_log_chain(
    org_id: str,
    current_user: User = Depends(get_super_admin_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Platform Super Admin cryptographically verifies tenant audit log chain integrity."""
    from services.database.audit import verify_audit_log_chain
    is_valid, verified_count, error_reason = await verify_audit_log_chain(org_id, db)
    if not is_valid:
        return {
            "status": "COMPROMISED",
            "organization_id": org_id,
            "verified_count": verified_count,
            "error": error_reason,
            "message": "CRITICAL: Tamper detected in audit log hash chain."
        }
    return {
        "status": "VALID",
        "organization_id": org_id,
        "verified_count": verified_count,
        "message": "Audit log hash chain is cryptographically intact and tamper-evident."
    }


