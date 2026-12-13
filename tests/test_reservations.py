from datetime import date, timedelta
import pytest
import asyncio
from sqlalchemy import select
from services.agent_runtime.tools import HospitalityToolRegistry
from services.database.session import AsyncSessionLocal, set_tenant_context
from services.database.models import Reservation, Room, Property

@pytest.mark.asyncio
async def test_reservation_lifecycle_and_db_persistence():
    registry = HospitalityToolRegistry()
    org_id = "org_azure_group"
    prop_id = "prop_azure_palm_resort"
    enabled_tools = ["create_booking", "modify_booking", "cancel_booking", "check_room_availability"]

    d1 = (date.today() + timedelta(days=5)).isoformat()
    d2 = (date.today() + timedelta(days=9)).isoformat()
    d3 = (date.today() + timedelta(days=6)).isoformat()
    d4 = (date.today() + timedelta(days=10)).isoformat()

    # Seed room so real inventory exists
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        prop = await session.get(Property, prop_id)
        if not prop:
            prop = Property(id=prop_id, organization_id=org_id, name="Azure Palm Resort")
            session.add(prop)
        room_stmt = select(Room).where(Room.property_id == prop_id, Room.room_number == "101")
        res_r = await session.execute(room_stmt)
        if not res_r.scalar_one_or_none():
            room = Room(
                id="room_101",
                organization_id=org_id,
                property_id=prop_id,
                room_number="101",
                room_type="Single Bed Room",
                price_per_night=120.0,
                is_available=True
            )
            session.add(room)
        await session.commit()

    # 1. Create booking
    book_res = await registry.execute_tool(
        tool_name="create_booking",
        tool_args={
            "customer_name": "Test Guest Resident",
            "customer_email": "testguest@residence.com",
            "check_in": d1,
            "check_out": d2,
            "room_type": "Single Bed Room"
        },
        organization_id=org_id,
        property_id=prop_id,
        enabled_tools=enabled_tools
    )

    assert book_res["success"] is True
    booking_id = book_res["result"]["booking_id"]
    assert booking_id.startswith("RES-")
    assert book_res["result"]["status"] == "CONFIRMED"

    # Verify DB record created
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        stmt = select(Reservation).where(Reservation.id == booking_id)
        res = await session.execute(stmt)
        db_res = res.scalar_one_or_none()
        assert db_res is not None
        assert db_res.customer_name == "Test Guest Resident"
        assert db_res.status == "CONFIRMED"

    # 2. Modify booking: guests must prove ownership with the booking email
    no_email = await registry.execute_tool(
        tool_name="modify_booking",
        tool_args={"booking_id": booking_id, "check_in": d3, "check_out": d4},
        organization_id=org_id,
        property_id=prop_id,
        enabled_tools=enabled_tools
    )
    assert no_email["success"] is False

    mod_res = await registry.execute_tool(
        tool_name="modify_booking",
        tool_args={
            "booking_id": booking_id,
            "customer_email": "testguest@residence.com",
            "check_in": d3,
            "check_out": d4
        },
        organization_id=org_id,
        property_id=prop_id,
        enabled_tools=enabled_tools
    )

    assert mod_res["success"] is True
    assert mod_res["result"]["status"] == "MODIFIED"

    # Verify DB record updated
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        stmt = select(Reservation).where(Reservation.id == booking_id)
        res = await session.execute(stmt)
        db_res = res.scalar_one_or_none()
        assert db_res is not None
        assert db_res.status == "MODIFIED"
        assert db_res.check_in == d3

    # 3. Cancel booking
    cancel_res = await registry.execute_tool(
        tool_name="cancel_booking",
        tool_args={"booking_id": booking_id, "customer_email": "testguest@residence.com"},
        organization_id=org_id,
        property_id=prop_id,
        enabled_tools=enabled_tools
    )

    assert cancel_res["success"] is True
    assert cancel_res["result"]["status"] == "CANCELLED"

    # Verify DB record updated to CANCELLED
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        stmt = select(Reservation).where(Reservation.id == booking_id)
        res = await session.execute(stmt)
        db_res = res.scalar_one_or_none()
        assert db_res is not None
        assert db_res.status == "CANCELLED"
