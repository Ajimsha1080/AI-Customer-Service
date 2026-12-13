"""Regressions for real defects found while clearing the mypy backlog."""
import uuid

import pytest
from httpx import AsyncClient, ASGITransport

from apps.api.auth import create_access_token, create_user_session, is_ip_allowed
from apps.api.main import app
from services.database.models import Organization, Property, User, UserRole
from services.database.session import set_tenant_context
from services.tasks.worker import async_deliver_webhook


def test_ip_allowlist_accepts_string_and_list_forms():
    # The settings API stores a comma-separated string, the column default is a JSON list;
    # a list used to crash on .strip().
    assert is_ip_allowed("203.0.113.7", "198.51.100.5, 203.0.113.0/24")
    assert is_ip_allowed("203.0.113.7", ["198.51.100.5", "203.0.113.0/24"])
    assert not is_ip_allowed("192.0.2.1", ["198.51.100.5", "203.0.113.0/24"])
    assert is_ip_allowed("192.0.2.1", [])  # empty allowlist = no restriction
    assert is_ip_allowed("192.0.2.1", None)
    assert not is_ip_allowed(None, ["198.51.100.5"])


@pytest.mark.asyncio
async def test_webhook_job_without_org_or_event_fails_instead_of_delivering_none():
    with pytest.raises(ValueError):
        await async_deliver_webhook({"event_type": "conversation.created", "payload_data": {}})
    with pytest.raises(ValueError):
        await async_deliver_webhook({"organization_id": "org_x", "payload_data": {}})


@pytest.mark.asyncio
async def test_invalid_agent_status_is_rejected_with_400(db_session):
    org_id, prop_id = str(uuid.uuid4()), str(uuid.uuid4())
    await set_tenant_context(db_session, org_id)
    user = User(id=str(uuid.uuid4()), organization_id=org_id, email=f"adm_{uuid.uuid4().hex[:6]}@example.com",
                hashed_password="pwd", full_name="Admin", role=UserRole.ADMIN, is_active=True)
    db_session.add(Organization(id=org_id, name="Status Org", slug=f"slug-{uuid.uuid4().hex[:6]}", status="active"))
    db_session.add(Property(id=prop_id, organization_id=org_id, name="Status Hotel"))
    db_session.add(user)
    await db_session.commit()
    await set_tenant_context(db_session, org_id)
    token = create_access_token({"sub": user.id, "org_id": org_id, "role": "ADMIN", "is_login": True})
    await create_user_session(db=db_session, user_id=user.id, org_id=org_id, access_token=token)
    await db_session.commit()
    headers = {"Authorization": f"Bearer {token}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        created = await ac.post("/api/v1/agents", json={
            "organization_id": org_id, "property_id": prop_id, "name": "Status Agent", "agent_type": "CONCIERGE"
        }, headers=headers)
        assert created.status_code == 200, created.text
        agent_id = created.json()["id"]

        bad = await ac.put(f"/api/v1/agents/{agent_id}", json={"status": "SOMETIMES"}, headers=headers)
        assert bad.status_code == 400, bad.text
        assert "Invalid agent status" in bad.text

        ok = await ac.put(f"/api/v1/agents/{agent_id}", json={"status": "paused"}, headers=headers)
        assert ok.status_code == 200, ok.text
