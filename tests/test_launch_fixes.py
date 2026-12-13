"""Regression tests: booking idempotency and audit-log handling of platform (org-less) actions."""
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from services.agent_runtime.tools import HospitalityToolRegistry
from services.database.audit import PLATFORM_AUDIT_ORG_ID, record_audit_log_async, verify_entry_hash
from services.database.models import AuditLog, Organization, Property, Reservation, Room
from services.database.session import AsyncSessionLocal, set_tenant_context


async def _seed(org_id: str, prop_id: str, room_ids):
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        if not await session.get(Organization, org_id):
            session.add(Organization(id=org_id, name=org_id, slug=org_id, status="ACTIVE"))
            await session.flush()
        if not await session.get(Property, prop_id):
            session.add(Property(id=prop_id, organization_id=org_id, name="Idem Hotel"))
            await session.flush()
        for i, rid in enumerate(room_ids):
            if not await session.get(Room, rid):
                session.add(Room(id=rid, organization_id=org_id, property_id=prop_id, room_number=str(100 + i),
                                 room_type="Ocean Suite", price_per_night=200.0, max_occupancy=2, is_available=True))
        await session.commit()


@pytest.mark.asyncio
async def test_repeated_booking_confirmation_is_idempotent():
    suffix = uuid.uuid4().hex[:6]
    org_id, prop_id = f"org_idem_{suffix}", f"prop_idem_{suffix}"
    await _seed(org_id, prop_id, [f"room_idem_a_{suffix}", f"room_idem_b_{suffix}"])

    check_in = (date.today() + timedelta(days=10)).isoformat()
    check_out = (date.today() + timedelta(days=12)).isoformat()
    args = {"customer_name": "Asha", "customer_email": "Asha@Example.com", "check_in": check_in,
            "check_out": check_out, "room_type": "Ocean Suite", "guest_count": 2}

    registry = HospitalityToolRegistry()
    first = await registry.tool_create_booking(dict(args), org_id, prop_id)
    second = await registry.tool_create_booking({**args, "customer_email": "asha@example.com "}, org_id, prop_id)

    assert first["booking_id"] == second["booking_id"]
    assert second["duplicate"] is True
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        rows = (await session.execute(select(Reservation).where(Reservation.property_id == prop_id))).scalars().all()
    assert len(rows) == 1

    # Different dates are a genuinely new booking.
    third = await registry.tool_create_booking(
        {**args, "check_out": (date.today() + timedelta(days=13)).isoformat()}, org_id, prop_id)
    assert third["booking_id"] != first["booking_id"]
    assert not third.get("duplicate")


@pytest.mark.asyncio
async def test_audit_log_without_org_goes_to_platform_chain_and_keeps_session_usable():
    marker = f"PLATFORM_TEST_{uuid.uuid4().hex[:6]}"
    async with AsyncSessionLocal() as session:
        entry = await record_audit_log_async(None, marker, "platform", "settings", user_id="usr_superadmin", db=session)
        assert entry.organization_id == PLATFORM_AUDIT_ORG_ID
        # The caller's session must still be usable after the audit write.
        await session.execute(select(1))
        await session.commit()

    async with AsyncSessionLocal() as session:
        # Row-level security only shows rows of the session's tenant; platform entries live
        # under the platform tenant, so read them as that tenant.
        await set_tenant_context(session, PLATFORM_AUDIT_ORG_ID)
        rows = (await session.execute(select(AuditLog).where(AuditLog.action == marker))).scalars().all()
        assert len(rows) == 1 and rows[0].organization_id == PLATFORM_AUDIT_ORG_ID
        row = rows[0]
        assert verify_entry_hash(
            stored_hash=row.hash, prev_hash=row.prev_hash, org_id=row.organization_id, user_id=row.user_id,
            action=row.action, target_type=row.target_type, target_id=row.target_id, details=row.details_json or {},
        )


# ---------------- tenant context survives commits ----------------

class _FakeConn:
    def __init__(self, dialect_name):
        self.dialect = type("D", (), {"name": dialect_name})()
        self.calls = []

    def execute(self, stmt, params=None):
        self.calls.append((str(stmt), params))


def test_tenant_is_reapplied_at_start_of_every_transaction():
    from services.database.session import _reapply_tenant_on_begin

    session = type("S", (), {"info": {"app.current_tenant_id": "org_a"}})()
    pg = _FakeConn("postgresql")
    _reapply_tenant_on_begin(session, None, pg)
    assert pg.calls and "set_config('app.current_tenant_id'" in pg.calls[0][0]
    assert pg.calls[0][1] == {"tenant_id": "org_a"}

    lite = _FakeConn("sqlite")
    _reapply_tenant_on_begin(session, None, lite)
    assert lite.calls == []

    no_tenant = _FakeConn("postgresql")
    _reapply_tenant_on_begin(type("S", (), {"info": {}})(), None, no_tenant)
    assert no_tenant.calls == []


@pytest.mark.asyncio
async def test_tenant_scope_restores_callers_tenant():
    from services.database.session import set_tenant_context, tenant_scope

    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, "org_caller")
        async with tenant_scope(session, "org_other"):
            assert session.info["app.current_tenant_id"] == "org_other"
        assert session.info["app.current_tenant_id"] == "org_caller"

    async with AsyncSessionLocal() as session:
        async with tenant_scope(session, "org_other"):
            pass
        assert "app.current_tenant_id" not in session.info


# ---------------- keyword search ----------------

def test_fts_query_is_safe_and_keeps_indic_words():
    from services.rag.vector_store import build_fts_or_query

    q = build_fts_or_query("What's the pool time? & | ! ( ) :* ' \\ पूल कब")
    for bad in ("&", "!", "(", ")", ":", "*", "'", "\\"):
        assert bad not in q
    assert "pool" in q.split(" | ")
    assert "पूल" in q.split(" | ")  # Devanagari word kept whole
    assert build_fts_or_query("!!! ??") == ""


@pytest.mark.asyncio
async def test_retrieval_eval_set_meets_quality_bar():
    from services.rag.embeddings import LocalHashedEmbeddingProvider
    from services.rag.evaluation import evaluate_retrieval, ingest_dataset, load_dataset
    from services.rag.vector_store import RAGVectorService

    suffix = uuid.uuid4().hex[:6]
    org_id, prop_id = f"org_eval_{suffix}", f"prop_eval_{suffix}"
    await _seed(org_id, prop_id, [])
    service = RAGVectorService(embedder=LocalHashedEmbeddingProvider())
    dataset = load_dataset()
    # Hashed embeddings only match shared words, so they cannot retrieve English documents for
    # Hindi/Tamil/... questions. The cross-lingual cases are gated with the real multilingual
    # model by scripts/eval_retrieval.py in CI; this unit test covers the English set.
    dataset = {**dataset, "cases": [c for c in dataset["cases"] if c.get("language", "English") == "English"]}
    await ingest_dataset(service, dataset, org_id, prop_id)
    report = await evaluate_retrieval(service, dataset, org_id, prop_id, k=3)
    assert report.hit_rate >= 0.85, report.misses
    assert report.mrr >= 0.7, report.summary()
