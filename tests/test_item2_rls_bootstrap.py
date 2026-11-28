import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.main import app


@pytest.mark.asyncio
async def test_item2_login_me_and_guest_chat_under_rls_app_user():
    """Verify login, /auth/me, public agent lookup, and guest chat all succeed under PostgreSQL RLS as app_user."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Login (reads users + sso_configs + inserts user_sessions via RLS bootstrap)
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@azurehostel.com", "password": "admin123"},
        )
        assert login_res.status_code == 200, f"Login failed under RLS: {login_res.text}"
        token = login_res.json()["access_token"]

        # 2. Call /auth/me (get_current_user reads user_sessions + users via RLS bootstrap)
        me_res = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me_res.status_code == 200, f"/auth/me failed under RLS: {me_res.text}"
        me_data = me_res.json()
        assert me_data["email"] == "admin@azurehostel.com"
        assert me_data["organization_id"] == "org_azure_group"

        # 3. Public agent lookup (reads agents + agent_configs via RLS bootstrap)
        pub_res = await client.get("/api/v1/public/agents/agt_hostel_01")
        assert pub_res.status_code == 200, f"Public agent lookup failed under RLS: {pub_res.text}"
        assert pub_res.json()["id"] == "agt_hostel_01"

        # 4. Guest chat (reads agents + creates conversation & messages via RLS bootstrap)
        chat_res = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={"message": "What time is breakfast?", "channel": "web_widget"},
        )
        assert chat_res.status_code == 200, f"Guest chat failed under RLS: {chat_res.text}"
        chat_data = chat_res.json()
        assert "conversation_id" in chat_data
        assert "guest_token" in chat_data
