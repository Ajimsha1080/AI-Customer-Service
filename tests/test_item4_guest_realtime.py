import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.main import app
from services.realtime.broadcaster import realtime_hub


@pytest.mark.asyncio
async def test_item4_guest_receives_takeover_and_staff_reply_on_conv_channel():
    """Verify staff takeover and staff reply publish guest-visible events to conv:<conversation_id>."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Start a guest conversation
        chat_res = await client.post(
            "/api/v1/agents/agt_hostel_01/chat",
            json={"message": "Hello, I need help with check-in.", "channel": "web_widget"},
        )
        assert chat_res.status_code == 200
        conv_id = chat_res.json()["conversation_id"]

        # 2. Subscribe to conv:<conversation_id> as the guest channel
        queue, _ = await realtime_hub.subscribe([f"conv:{conv_id}"])
        try:
            # 3. Log in as staff/owner
            login_res = await client.post(
                "/api/v1/auth/login",
                json={"email": "admin@azurehostel.com", "password": "admin123"},
            )
            assert login_res.status_code == 200
            token = login_res.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            # 4. Trigger human takeover
            takeover_res = await client.post(
                f"/api/v1/conversations/{conv_id}/takeover",
                json={"reason": "Guest requested human agent"},
                headers=headers,
            )
            assert takeover_res.status_code == 200

            evt1 = queue.get_nowait()
            assert evt1["type"] == "HUMAN_TAKEOVER"
            assert evt1["data"]["conversation_id"] == conv_id

            # 5. Send staff reply
            reply_res = await client.post(
                f"/api/v1/conversations/{conv_id}/messages",
                json={"content": "Hi! I am taking over to assist you personally."},
                headers=headers,
            )
            assert reply_res.status_code == 200

            evt2 = queue.get_nowait()
            assert evt2["type"] == "STAFF_REPLY"
            assert evt2["data"]["conversation_id"] == conv_id
            assert "taking over" in evt2["data"]["content"]
        finally:
            realtime_hub.unsubscribe(queue)
