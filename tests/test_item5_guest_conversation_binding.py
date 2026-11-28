import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.main import app


@pytest.mark.asyncio
async def test_item5_guest_chat_requires_valid_guest_token_to_join_conversation():
    """Sending conversation_id without a valid bound guest_token must start a new conversation."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Start original conversation
        res1 = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={"message": "First turn", "channel": "web_widget"},
        )
        assert res1.status_code == 200
        orig_conv_id = res1.json()["conversation_id"]
        orig_token = res1.json()["guest_token"]

        # 2. Sending conversation_id WITHOUT guest_token must create a NEW conversation
        res_no_token = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={"message": "Hijack attempt without token", "conversation_id": orig_conv_id, "channel": "web_widget"},
        )
        assert res_no_token.status_code == 200
        assert res_no_token.json()["conversation_id"] != orig_conv_id

        # 3. Sending conversation_id with a tampered/invalid guest_token must create a NEW conversation
        res_bad_token = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={
                "message": "Hijack attempt bad token",
                "conversation_id": orig_conv_id,
                "guest_token": "forged.jwt.token",
                "channel": "web_widget",
            },
        )
        assert res_bad_token.status_code == 200
        assert res_bad_token.json()["conversation_id"] != orig_conv_id

        # 4. Sending conversation_id WITH the valid bound guest_token joins the existing conversation
        res_valid = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={
                "message": "Legitimate follow-up",
                "conversation_id": orig_conv_id,
                "guest_token": orig_token,
                "channel": "web_widget",
            },
        )
        assert res_valid.status_code == 200
        assert res_valid.json()["conversation_id"] == orig_conv_id
