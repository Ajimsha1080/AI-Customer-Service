import json
import html
import uuid
import re
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime, date
from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from services.database.session import AsyncSessionLocal, set_tenant_context
from services.database.models import (
    Property, Room, Facility, LiveUpdate, Reservation, Restaurant, Activity, Conversation, DataAccessPolicy, SupportTicket, Resident, RatePlan
)
from services.common.redis_service import acquire_distributed_lock, inventory_lock_key
from services.security.email_service import EmailDeliveryService

logger = logging.getLogger("hospitality_agent_cloud.agent_runtime.tools")

def redact_sensitive_values(data: Any) -> Any:
    """Redacts credit card numbers, passwords, API keys, and bearer tokens from tool arguments/results for safe logging."""
    if isinstance(data, str):
        # 13-16 digit card numbers
        res = re.sub(r'\b(?:\d[ -]*?){13,16}\b', '[REDACTED_CARD]', data)
        # Bearer / JWT tokens
        res = re.sub(r'Bearer\s+[A-Za-z0-9\-_.]+', 'Bearer [REDACTED_TOKEN]', res, flags=re.IGNORECASE)
        # Passwords / secrets
        res = re.sub(r'(?i)(password|secret|token|api_key)\s*[:=]\s*["\']?[^"\'\s]+["\']?', r'\1=[REDACTED]', res)
        return res
    elif isinstance(data, dict):
        redacted = {}
        for k, v in data.items():
            if any(term in k.lower() for term in ("password", "secret", "token", "key", "card", "cvv", "auth")):
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_sensitive_values(v)
        return redacted
    elif isinstance(data, list):
        return [redact_sensitive_values(x) for x in data]
    return data

CATEGORY_ALIASES = {
    "resident_profile": "resident_room_info",
    "room_information": "resident_room_info",
    "food_menu": "food_menu_timings",
    "facilities": "facilities_availability",
    "payments_fees": "payment_info",
    "attendance": "attendance_records",
    "staff_information": "staff_personal_info",
    "bookings": "reservations"
}

TOOL_CATEGORY_MAP = {
    "get_resident_info": "resident_room_info",
    "getResidentInfo": "resident_room_info",
    "get_room_details": "resident_room_info",
    "getRoomInfo": "resident_room_info",
    "get_room_info": "resident_room_info",
    "get_current_room_price": "resident_room_info",
    "get_food_menu": "food_menu_timings",
    "getFoodMenu": "food_menu_timings",
    "get_meal_timing": "food_menu_timings",
    "getMealTiming": "food_menu_timings",
    "get_restaurant_status": "food_menu_timings",
    "get_restaurant_menu": "food_menu_timings",
    "get_notices": "notices",
    "getNotices": "notices",
    "get_current_notices": "notices",
    "getCurrentNotices": "notices",
    "get_current_property_updates": "notices",
    "get_facility_status": "facilities_availability",
    "get_today_activities": "facilities_availability",
    "get_maintenance_status": "maintenance_requests",
    "getMaintenanceStatus": "maintenance_requests",
    "create_maintenance_request": "maintenance_requests",
    "createMaintenanceRequest": "maintenance_requests",
    "create_service_request": "maintenance_requests",
    "create_support_ticket": "maintenance_requests",
    "get_request_status": "maintenance_requests",
    "getRequestStatus": "maintenance_requests",
    "get_payment_info": "payment_info",
    "get_attendance_records": "attendance_records",
    "get_staff_info": "staff_personal_info",
    "check_room_availability": "reservations",
    "create_booking": "reservations",
    "modify_booking": "reservations",
    "cancel_booking": "reservations",
    "get_reservations": "reservations",
    "get_reservation_status": "reservations",
    "getReservationStatus": "reservations"
}

DEFAULT_POLICIES = {
    "resident_room_info": {
        "enabled": True,
        "user_scope": "own_data",
        "field_permissions": {"name": True, "room_number": True, "phone_number": False, "email": False, "address": False, "id_information": False}
    },
    "resident_profile": {
        "enabled": True,
        "user_scope": "own_data",
        "field_permissions": {"name": True, "room_number": True, "phone_number": False, "email": False, "address": False, "id_information": False}
    },
    "room_information": {"enabled": True, "user_scope": "own_data", "field_permissions": {}},
    "food_menu_timings": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "food_menu": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "facilities_availability": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "facilities": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "notices": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "maintenance_requests": {"enabled": True, "user_scope": "own_data", "field_permissions": {}},
    "reservations": {"enabled": True, "user_scope": "all_residents", "field_permissions": {}},
    "payment_info": {"enabled": False, "user_scope": "nobody", "field_permissions": {}},
    "payments_fees": {"enabled": False, "user_scope": "nobody", "field_permissions": {}},
    "attendance_records": {"enabled": False, "user_scope": "nobody", "field_permissions": {}},
    "attendance": {"enabled": False, "user_scope": "nobody", "field_permissions": {}},
    "staff_personal_info": {"enabled": False, "user_scope": "nobody", "field_permissions": {}},
    "staff_information": {"enabled": False, "user_scope": "nobody", "field_permissions": {}}
}

from contextlib import asynccontextmanager

_STAFF_ROLES = {"staff", "admin", "owner", "manager", "super_admin"}


def _booking_ownership_error(args: Dict[str, Any], reservation: Any) -> Optional[str]:
    """Guests may only change a booking when they also give the email it was made with.
    Staff and admins (role set server-side by execute_tool) are trusted."""
    if str(args.get("_actor_role") or "guest").lower() in _STAFF_ROLES:
        return None
    given = str(args.get("customer_email") or "").strip().lower()
    stored = str(getattr(reservation, "customer_email", "") or "").strip().lower()
    if not given:
        return "To change a booking, please give the email address the booking was made with."
    if not stored or given != stored:
        # Same message as "not found" so booking references cannot be probed.
        return f"Reservation '{args.get('booking_id')}' not found for that email address."
    return None


async def _property_currency(session: AsyncSession, organization_id: str, property_id: str) -> str:
    """The property's configured currency (falls back to USD)."""
    try:
        res = await session.execute(
            select(Property.currency).where(Property.id == property_id, Property.organization_id == organization_id)
        )
        return (res.scalar_one_or_none() or "USD").upper()
    except Exception:
        return "USD"


class HospitalityToolRegistry:
    def __init__(self, db_session: Optional[AsyncSession] = None, rag_pipeline=None):
        self.db_session = db_session
        self.rag_pipeline = rag_pipeline

    @staticmethod
    def get_tool_schemas() -> List[Dict[str, Any]]:
        """Returns JSON schema function definitions for OpenAI / LiteLLM function calling."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "check_room_availability",
                    "description": "Check available rooms, rates, and vacancies for check-in and check-out dates.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "check_in": {"type": "string", "description": "Check-in date (YYYY-MM-DD)"},
                            "check_out": {"type": "string", "description": "Check-out date (YYYY-MM-DD)"},
                            "query": {"type": "string", "description": "Optional search inquiry"}
                        },
                        "required": []
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_facility_status",
                    "description": "Check operating hours and status of property facilities (pool, spa, gym, laundry).",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "facility_name": {"type": "string", "description": "Name of the facility"}
                        },
                        "required": ["facility_name"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "create_booking",
                    "description": "Create a room reservation or booking for a guest.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "customer_name": {"type": "string", "description": "Full name of the guest"},
                            "customer_email": {"type": "string", "description": "Guest email address for the confirmation (ask the guest for it)"},
                            "check_in": {"type": "string", "description": "Check-in date, YYYY-MM-DD"},
                            "check_out": {"type": "string", "description": "Check-out date, YYYY-MM-DD"},
                            "room_type": {"type": "string", "description": "Desired room type"},
                            "guest_count": {"type": "integer", "description": "Number of guests"}
                        },
                        "required": ["customer_name", "customer_email", "check_in", "check_out"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_today_activities",
                    "description": "Get today's resort/hostel activities and entertainment schedule.",
                    "parameters": {"type": "object", "properties": {}}
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_restaurant_status",
                    "description": "Get dining options, restaurants, cuisines, and operating hours.",
                    "parameters": {"type": "object", "properties": {}}
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_current_property_updates",
                    "description": "Get live property announcements, notices, and updates.",
                    "parameters": {"type": "object", "properties": {}}
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "handoff_to_human",
                    "description": "Escalate conversation to human staff / receptionist / concierge.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "reason": {"type": "string", "description": "Reason for handoff"}
                        },
                        "required": ["reason"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "get_resident_info",
                    "description": "Fetch resident details, room number, fee status, and hostel info.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "resident_id": {"type": "string", "description": "ID of the resident"}
                        }
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "create_maintenance_request",
                    "description": "Create a maintenance request or support ticket for room repairs.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string", "description": "Issue category"},
                            "description": {"type": "string", "description": "Detailed description"},
                            "room_number": {"type": "string", "description": "Room number"}
                        },
                        "required": ["description"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "search_knowledge",
                    "description": "Search the property RAG knowledge base for rules, policies, guides, or FAQs.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Knowledge search query"}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "modify_booking",
                    "description": "Change the dates of an existing reservation. The guest must give the booking reference and the email used for the booking.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "booking_id": {"type": "string", "description": "Booking reference, e.g. RES-1A2B3C"},
                            "customer_email": {"type": "string", "description": "Email address the booking was made with"},
                            "check_in": {"type": "string", "description": "New check-in date, YYYY-MM-DD"},
                            "check_out": {"type": "string", "description": "New check-out date, YYYY-MM-DD"}
                        },
                        "required": ["booking_id", "customer_email", "check_in", "check_out"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "cancel_booking",
                    "description": "Cancel an existing reservation. The guest must give the booking reference and the email used for the booking.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "booking_id": {"type": "string", "description": "Booking reference, e.g. RES-1A2B3C"},
                            "customer_email": {"type": "string", "description": "Email address the booking was made with"}
                        },
                        "required": ["booking_id", "customer_email"]
                    }
                }
            }
        ]

    @asynccontextmanager
    async def _session_scope(self, organization_id: Optional[str] = None):
        if self.db_session:
            if organization_id:
                await set_tenant_context(self.db_session, organization_id)
            yield self.db_session
        else:
            async with AsyncSessionLocal() as session:
                try:
                    if organization_id:
                        await set_tenant_context(session, organization_id)
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise


    async def get_category_policy(self, organization_id: str, property_id: str, category_key: str) -> Dict[str, Any]:
        """Fetch saved DataAccessPolicy from DB or return safe default."""
        try:
            canonical_key = CATEGORY_ALIASES.get(category_key, category_key)
            keys_to_check = list(set([canonical_key, category_key]))
            async with self._session_scope(organization_id) as session:
                stmt = select(DataAccessPolicy).where(
                    DataAccessPolicy.organization_id == organization_id,
                    DataAccessPolicy.category_key.in_(keys_to_check)
                )
                if property_id:
                    stmt = stmt.where(DataAccessPolicy.property_id == property_id)
                res = await session.execute(stmt)
                pol = res.scalars().first()
                if pol:
                    return {
                        "category_key": pol.category_key,
                        "category_name": pol.category_name,
                        "enabled": pol.enabled,
                        "user_scope": pol.user_scope,
                        "field_permissions": pol.field_permissions or {}
                    }
        except Exception as e:
            print("Policy lookup warning:", str(e))
            pass
        return DEFAULT_POLICIES.get(category_key, DEFAULT_POLICIES.get(CATEGORY_ALIASES.get(category_key, ""), {"enabled": False, "user_scope": "nobody", "field_permissions": {}}))

    async def execute_tool(
        self,
        tool_name: str,
        tool_args: Dict[str, Any],
        organization_id: str,
        property_id: str,
        enabled_tools: List[str],
        user_context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Authorization wrapper & dispatcher for dynamic hostel & hospitality tools with ERP Access Control."""
        user_context = user_context or {}
        user_role = user_context.get("user_role", "guest")
        requesting_user_id = user_context.get("user_id") or user_context.get("resident_id")

        # Convert camelCase tool names to snake_case if needed
        normalized_name = tool_name
        name_map = {
            "searchKnowledge": "search_knowledge",
            "getLiveHostelData": "get_live_hostel_data",
            "getResidentInfo": "get_resident_info",
            "createMaintenanceRequest": "create_maintenance_request",
            "getRequestStatus": "get_request_status",
            "getNotices": "get_notices",
            "getFoodMenu": "get_food_menu",
            "escalateToStaff": "escalate_to_staff",
            "get_hostel_info": "get_hostel_info",
            "getHostelInfo": "get_hostel_info",
            "get_room_info": "get_room_details",
            "getRoomInfo": "get_room_details",
            "get_meal_timing": "get_food_menu",
            "getMealTiming": "get_food_menu",
            "get_current_notices": "get_notices",
            "getCurrentNotices": "get_notices",
            "get_maintenance_status": "get_request_status",
            "getMaintenanceStatus": "get_request_status",
            "get_reservation_status": "get_resident_info",
            "getReservationStatus": "get_resident_info"
        }
        if tool_name in name_map:
            normalized_name = name_map[tool_name]

        # Check authorization: tool MUST belong to agent's configured enabled_tools
        if not enabled_tools or (tool_name not in enabled_tools and normalized_name not in enabled_tools):
            logger.warning(f"Tool execution rejected: '{tool_name}' is not among configured enabled_tools: {enabled_tools}")
            return {
                "success": False,
                "tool": tool_name,
                "error": f"Tool '{tool_name}' is not enabled for this agent."
            }

        # Parameter validation: tool_args must be a dictionary
        if not isinstance(tool_args, dict):
            return {
                "success": False,
                "tool": tool_name,
                "error": "Invalid tool parameters: arguments must be a key-value object."
            }

        # Safe logging with sensitive data redaction
        safe_args = redact_sensitive_values(tool_args)
        logger.info(f"Executing tool '{normalized_name}' [org={organization_id}, prop={property_id}] args={safe_args}")

        # --- ERP / LIVE DATA ACCESS CONTROL ENFORCEMENT ---
        category_key = TOOL_CATEGORY_MAP.get(normalized_name) or TOOL_CATEGORY_MAP.get(tool_name)
        policy = None
        if category_key:
            policy = await self.get_category_policy(organization_id, property_id, category_key)
            if not policy.get("enabled", False) or policy.get("user_scope") == "nobody":
                return {
                    "success": False,
                    "tool": tool_name,
                    "error": "I don't have access to that information."
                }

            user_scope = policy.get("user_scope", "all_residents")
            arg_user_id = tool_args.get("resident_id") or tool_args.get("target_user_id") or tool_args.get("user_id")

            if user_scope == "admin" and user_role != "admin":
                return {
                    "success": False,
                    "tool": tool_name,
                    "error": "I don't have access to that information. Hostel administrator privileges required."
                }
            elif user_scope == "staff" and user_role not in ["staff", "admin"]:
                return {
                    "success": False,
                    "tool": tool_name,
                    "error": "I don't have access to that information. Hostel staff permission required."
                }
            elif user_scope == "own_data" and user_role not in ["staff", "admin"]:
                if not requesting_user_id:
                    return {
                        "success": False,
                        "tool": tool_name,
                        "error": "I don't have access to that information. Only verified residents can access resident records."
                    }
                if arg_user_id and arg_user_id != requesting_user_id:
                    return {
                        "success": False,
                        "tool": tool_name,
                        "error": "I don't have access to that information. You may only view your own resident record."
                    }
                tool_args["resident_id"] = requesting_user_id

        # The caller's role is set here, never taken from model- or client-supplied arguments.
        tool_args = {k: v for k, v in tool_args.items() if not str(k).startswith("_")}
        tool_args["_actor_role"] = user_role

        handler = getattr(self, f"tool_{normalized_name}", None) or getattr(self, f"tool_{tool_name}", None)
        if not handler:
            return {"success": False, "error": f"Tool implementation '{tool_name}' not found."}

        try:
            result = await handler(tool_args, organization_id, property_id)
            
            # Apply field-level permissions if applicable
            if category_key == "resident_profile" and isinstance(result, dict) and policy:
                field_perms = policy.get("field_permissions", {})
                if field_perms:
                    if not field_perms.get("phone_number", False):
                        result.pop("phone_number", None)
                        result.pop("emergency_contact", None)
                    if not field_perms.get("email", False):
                        result.pop("email", None)
                        result.pop("customer_email", None)
                    if not field_perms.get("address", False):
                        result.pop("address", None)
            if isinstance(result, dict) and result.get("success") is False:
                return {"success": False, "tool": tool_name, "error": result.get("error", "Tool execution failed"), "status": result.get("status")}

            safe_result = redact_sensitive_values(result)
            logger.info(f"Tool '{normalized_name}' completed: {safe_result}")
            return {"success": True, "tool": tool_name, "result": result}
        except Exception as e:
            logger.error(f"Internal error executing tool '{tool_name}' for org={organization_id} prop={property_id}: {e}", exc_info=True)
            # Never leak SQL/database errors, table names, or internal exceptions to guests
            return {
                "success": False,
                "tool": tool_name,
                "error": "I apologize, but I encountered an error retrieving that information. Please try again or ask our staff for assistance."
            }


    # --- EXPLICIT HOSTEL AI AGENT TOOL IMPLEMENTATIONS ---

    async def tool_get_hostel_info(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_property_details(args, organization_id, property_id)

    async def tool_search_knowledge(self, args: Dict[str, Any], organization_id: str, property_id: str) -> str:
        query = args.get("query", "")
        if self.rag_pipeline:
            context = await self.rag_pipeline.retrieve_context(query, organization_id, property_id)
            return context
        return f"Hostel knowledge base search for '{query}': Rules, policies, FAQs, and hostel guide retrieved."

    async def tool_searchKnowledge(self, args: Dict[str, Any], organization_id: str, property_id: str) -> str:
        return await self.tool_search_knowledge(args, organization_id, property_id)

    async def tool_get_live_hostel_data(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        data_type = args.get("data_type", "timings")
        async with self._session_scope(organization_id) as session:
            stmt = select(LiveUpdate).where(
                LiveUpdate.organization_id == organization_id,
                LiveUpdate.property_id == property_id,
                LiveUpdate.is_active == True
            )
            res = await session.execute(stmt)
            updates = res.scalars().all()
            return {
                "property_id": property_id,
                "data_type": data_type,
                "live_updates": [{"title": u.title, "content": u.content, "type": getattr(u, "type", "ANNOUNCEMENT")} for u in updates]
            }

    async def tool_getLiveHostelData(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_live_hostel_data(args, organization_id, property_id)

    async def tool_get_resident_info(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        resident_id = args.get("resident_id")
        async with self._session_scope(organization_id) as session:
            stmt = select(Resident).where(
                Resident.organization_id == organization_id,
                Resident.property_id == property_id
            )
            if resident_id:
                stmt = stmt.where(
                    (Resident.id == resident_id) |
                    (Resident.room_number == resident_id) |
                    (Resident.name.ilike(f"%{resident_id}%"))
                )
            res = await session.execute(stmt)
            resident = res.scalars().first()
            if resident:
                # Security control C8: Redact PII (phone, emergency_contact, fee_status) for anonymous guest queries
                return {
                    "resident_id": resident.id,
                    "name": resident.name,
                    "room_number": resident.room_number,
                    "hostel_block": resident.block,
                    "check_in_date": resident.check_in_date
                }
            return {
                "status": "RESIDENT_NOT_FOUND",
                "message": f"No resident record found for '{resident_id or 'unknown'}'. Please check with hostel front desk."
            }

    async def tool_getResidentInfo(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_resident_info(args, organization_id, property_id)

    async def tool_create_maintenance_request(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        ticket_id = f"MNT-{uuid.uuid4().hex[:6].upper()}"
        room_number = args.get("room_number")
        category = args.get("category", "General Maintenance")
        desc = args.get("issue_description") or args.get("description") or "Issue reported by resident"
        summary = desc
        async with self._session_scope(organization_id) as session:
            ticket = SupportTicket(
                id=ticket_id,
                organization_id=organization_id,
                property_id=property_id,
                category=category,
                room_number=room_number,
                issue_summary=summary,
                status="OPEN",
                priority="HIGH"
            )
            session.add(ticket)
            await session.commit()
            return {
                "ticket_id": ticket_id,
                "category": category,
                "description": desc,
                "room_number": room_number or "Unspecified",
                "status": "DISPATCHED",
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

    async def tool_createMaintenanceRequest(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_create_maintenance_request(args, organization_id, property_id)

    async def tool_get_request_status(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        ticket_id = args.get("ticket_id")
        if not ticket_id:
            return {"status": "ERROR", "message": "ticket_id is required"}
        async with self._session_scope(organization_id) as session:
            stmt = select(SupportTicket).where(
                SupportTicket.id == ticket_id,
                SupportTicket.organization_id == organization_id,
                SupportTicket.property_id == property_id
            )
            res = await session.execute(stmt)
            tkt = res.scalar_one_or_none()
            if tkt:
                return {
                    "ticket_id": tkt.id,
                    "status": tkt.status,
                    "issue_summary": tkt.issue_summary,
                    "category": getattr(tkt, "category", "Maintenance"),
                    "created_at": str(tkt.created_at)
                }
            return {
                "ticket_id": ticket_id,
                "status": "TICKET_NOT_FOUND",
                "message": f"Support ticket '{ticket_id}' not found."
            }

    async def tool_getRequestStatus(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_request_status(args, organization_id, property_id)

    async def tool_get_notices(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(LiveUpdate).where(
                LiveUpdate.organization_id == organization_id,
                LiveUpdate.property_id == property_id,
                LiveUpdate.is_active == True
            )
            res = await session.execute(stmt)
            notices = res.scalars().all()
            active_notices = [
                {
                    "id": n.id,
                    "title": n.title,
                    "content": n.content,
                    "priority": getattr(n, "priority", "NORMAL"),
                    "status": "ACTIVE",
                    "updated_at": str(n.created_at)
                }
                for n in notices
            ]
            return {"notices": active_notices, "active_notices": active_notices, "total_active": len(active_notices)}

    async def tool_getNotices(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_notices(args, organization_id, property_id)

    async def tool_get_food_menu(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(Restaurant).where(
                Restaurant.organization_id == organization_id,
                Restaurant.property_id == property_id
            )
            res = await session.execute(stmt)
            rests = res.scalars().all()
            menu_info: Dict[str, Any] = {}
            for r in rests:
                menu_info[r.name] = {
                    "cuisine": getattr(r, "cuisine", "Multicuisine"),
                    "operating_hours": getattr(r, "operating_hours", "07:00 AM - 11:00 PM"),
                    "menu": r.menu_json or []
                }
                if isinstance(r.menu_json, dict):
                    for k, v in r.menu_json.items():
                        menu_info[k.lower()] = v
            return {
                "day": args.get("day", "Today"),
                "meal_type": args.get("meal_type", "All Meals"),
                "menu": menu_info or {"message": "No restaurant menu configured for property."}
            }

    async def tool_getFoodMenu(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_get_food_menu(args, organization_id, property_id)

    async def tool_escalate_to_staff(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        urgency = args.get("urgency", "HIGH")
        message = args.get("message", "Resident requested staff assistance.")
        ticket_id = f"ESC-{uuid.uuid4().hex[:6].upper()}"
        async with self._session_scope(organization_id) as session:
            ticket = SupportTicket(
                id=ticket_id,
                organization_id=organization_id,
                property_id=property_id,
                category="Staff Escalation",
                issue_summary=f"Escalation ({urgency}): {message}",
                status="OPEN",
                priority=urgency
            )
            session.add(ticket)
            await session.commit()
            return {
                "ticket_id": ticket_id,
                "status": "ESCALATED_TO_STAFF",
                "urgency": urgency,
                "message": message,
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

    async def tool_escalateToStaff(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return await self.tool_escalate_to_staff(args, organization_id, property_id)

    # --- INDIVIDUAL REAL-TIME TOOL IMPLEMENTATIONS ---

    async def tool_search_property_information(self, args: Dict[str, Any], organization_id: str, property_id: str) -> str:
        query = args.get("query", "")
        if self.rag_pipeline:
            context = await self.rag_pipeline.retrieve_context(query, organization_id, property_id)
            return context
        return f"Property knowledge for '{query}': Direct guest inquiries handled via active RAG index."

    async def tool_get_property_details(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(Property).where(
                Property.id == property_id,
                Property.organization_id == organization_id
            )
            res = await session.execute(stmt)
            prop = res.scalar_one_or_none()
            if prop:
                return {
                    "property_id": prop.id,
                    "property_name": prop.name,
                    "type": prop.property_type,
                    "timezone": prop.timezone,
                    "currency": prop.currency,
                    "address": prop.address or "Coastal Beach Road",
                    "contact_email": prop.contact_email or "concierge@property.com"
                }
            return {
                "property_id": property_id,
                "status": "PROPERTY_NOT_FOUND"
            }

    async def tool_get_room_details(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        room_type = args.get("room_type", "")
        async with self._session_scope(organization_id) as session:
            stmt = select(Room).where(
                Room.organization_id == organization_id,
                Room.property_id == property_id
            )
            if room_type:
                stmt = stmt.where(Room.room_type.ilike(f"%{room_type}%"))
            res = await session.execute(stmt)
            rooms = res.scalars().all()
            if rooms:
                r = rooms[0]
                return {
                    "room_id": r.id,
                    "room_number": r.room_number,
                    "room_type": r.room_type,
                    "price_per_night": r.price_per_night,
                    "max_occupancy": r.max_occupancy,
                    "description": r.description
                }
            return {"status": "ROOM_TYPE_NOT_FOUND", "query": room_type}

    async def tool_check_room_availability(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        check_in_str = args.get("check_in")
        check_out_str = args.get("check_out")
        room_type = args.get("room_type")

        today = date.today()
        if not check_in_str:
            check_in_str = today.isoformat()
        if not check_out_str:
            from datetime import timedelta
            check_out_str = (today + timedelta(days=1)).isoformat()

        async with self._session_scope(organization_id) as session:
            stmt = select(Room).where(
                Room.organization_id == organization_id,
                Room.property_id == property_id,
                Room.is_available == True
            )
            if room_type:
                stmt = stmt.where(Room.room_type.ilike(f"%{room_type}%"))
            res = await session.execute(stmt)
            all_rooms = res.scalars().all()

            stmt_res = select(Reservation).where(
                Reservation.organization_id == organization_id,
                Reservation.property_id == property_id,
                Reservation.status.in_(["CONFIRMED", "MODIFIED"])
            )
            res_reservations = await session.execute(stmt_res)
            active_res = res_reservations.scalars().all()

            occupied_room_ids = set()
            for r in active_res:
                if not (r.check_out <= check_in_str or r.check_in >= check_out_str):
                    if r.room_id:
                        occupied_room_ids.add(r.room_id)

            available_rooms = [rm for rm in all_rooms if rm.id not in occupied_room_ids]
            available_list = [
                {
                    "room_id": r.id,
                    "room_number": r.room_number,
                    "room_type": r.room_type,
                    "rate_per_night": r.price_per_night,
                    "max_occupancy": r.max_occupancy
                }
                for r in available_rooms
            ]
            return {
                "check_in": check_in_str,
                "check_out": check_out_str,
                "currency": await _property_currency(session, organization_id, property_id),
                "available_rooms": available_list,
                "total_available": len(available_list),
                "status": "AVAILABLE" if available_list else "NO_VACANCY"
            }

    async def tool_get_current_room_price(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        room_type = args.get("room_type", "")
        async with self._session_scope(organization_id) as session:
            stmt = select(Room).where(
                Room.organization_id == organization_id,
                Room.property_id == property_id
            )
            if room_type:
                stmt = stmt.where(Room.room_type.ilike(f"%{room_type}%"))
            res = await session.execute(stmt)
            rooms = res.scalars().all()
            if rooms:
                r = rooms[0]
                return {
                    "room_type": r.room_type,
                    "price_per_night": r.price_per_night,
                    "currency": await _property_currency(session, organization_id, property_id)
                }
            return {"status": "NOT_FOUND"}

    async def tool_create_booking(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        customer_name = args.get("customer_name")
        customer_email = args.get("customer_email")
        check_in_str = args.get("check_in")
        check_out_str = args.get("check_out")
        room_type = args.get("room_type", "Standard Room")
        guest_count = int(args.get("guest_count", 1))

        if not customer_name or not customer_email or not check_in_str or not check_out_str:
            return {"success": False, "error": "customer_name, customer_email, check_in, and check_out are required"}

        try:
            d_in = date.fromisoformat(check_in_str)
            d_out = date.fromisoformat(check_out_str)
            if d_out <= d_in:
                return {"success": False, "error": "check_out date must be strictly after check_in date"}
            if d_in < date.today():
                return {"success": False, "error": "check_in date cannot be in the past"}
        except ValueError:
            return {"success": False, "error": "Invalid date format. Use YYYY-MM-DD"}

        num_nights = (d_out - d_in).days
        lock_key = inventory_lock_key(property_id)

        try:
            async with acquire_distributed_lock(lock_key, ttl_seconds=10, acquire_timeout=2.0):
                async with self._session_scope(organization_id) as session:
                    stmt_rooms = select(Room).where(
                        Room.organization_id == organization_id,
                        Room.property_id == property_id,
                        Room.is_available == True
                    )
                    if room_type:
                        stmt_rooms = stmt_rooms.where(Room.room_type.ilike(f"%{room_type}%"))
                    res_rooms = await session.execute(stmt_rooms)
                    candidate_rooms = res_rooms.scalars().all()

                    if not candidate_rooms:
                        return {"success": False, "status": "NO_VACANCY", "error": f"No rooms of type '{room_type}' available"}

                    stmt_conflicts = select(Reservation).where(
                        Reservation.organization_id == organization_id,
                        Reservation.property_id == property_id,
                        Reservation.status.in_(["CONFIRMED", "MODIFIED"])
                    )
                    res_conf = await session.execute(stmt_conflicts)
                    active_conf = res_conf.scalars().all()

                    # Idempotency: a repeated confirmation (double-submit, LLM retry,
                    # webhook redelivery) returns the existing booking instead of
                    # creating a second one for the same guest, dates and room type.
                    candidate_by_id = {rm.id: rm for rm in candidate_rooms}
                    email_norm = customer_email.strip().lower()
                    for r in active_conf:
                        if (
                            (r.customer_email or "").strip().lower() == email_norm
                            and r.check_in == check_in_str
                            and r.check_out == check_out_str
                            and r.room_id in candidate_by_id
                        ):
                            existing_room = candidate_by_id[r.room_id]
                            return {
                                "booking_id": r.id,
                                "customer_name": r.customer_name,
                                "customer_email": r.customer_email,
                                "room_id": existing_room.id,
                                "room_number": existing_room.room_number,
                                "room_type": existing_room.room_type,
                                "nights": num_nights,
                                "total_amount": r.total_amount,
                                "total_price": r.total_amount,
                                "check_in": r.check_in,
                                "check_out": r.check_out,
                                "status": r.status,
                                "duplicate": True,
                            }

                    occupied_ids = set()
                    for r in active_conf:
                        if not (r.check_out <= check_in_str or r.check_in >= check_out_str):
                            if r.room_id:
                                occupied_ids.add(r.room_id)

                    assigned_room = next((rm for rm in candidate_rooms if rm.id not in occupied_ids), None)
                    if not assigned_room:
                        return {"success": False, "status": "NO_VACANCY", "error": "No rooms available for requested dates"}

                    if assigned_room.max_occupancy and guest_count > assigned_room.max_occupancy:
                        return {
                            "success": False,
                            "error": f"Guest count {guest_count} exceeds maximum room capacity of {assigned_room.max_occupancy}"
                        }

                    stmt_rate = select(RatePlan).where(
                        RatePlan.organization_id == organization_id,
                        RatePlan.property_id == property_id,
                        RatePlan.room_type.ilike(f"%{assigned_room.room_type}%"),
                        RatePlan.is_active == True
                    )
                    res_rate = await session.execute(stmt_rate)
                    rate_plan = res_rate.scalars().first()
                    price_per_night = rate_plan.price_per_night if rate_plan else assigned_room.price_per_night
                    total_amount = round(price_per_night * num_nights, 2)

                    booking_id = f"RES-{uuid.uuid4().hex[:6].upper()}"
                    res = Reservation(
                        id=booking_id,
                        organization_id=organization_id,
                        property_id=property_id,
                        room_id=assigned_room.id,
                        rate_plan_id=rate_plan.id if rate_plan else None,
                        customer_name=customer_name,
                        customer_email=customer_email,
                        check_in=check_in_str,
                        check_out=check_out_str,
                        total_amount=total_amount,
                        status="CONFIRMED"
                    )
                    session.add(res)
                    await session.commit()

                    currency = await _property_currency(session, organization_id, property_id)
                    try:
                        email_service = EmailDeliveryService()
                        await email_service.send_transactional_email(
                            to_email=customer_email,
                            subject=f"Booking Confirmation - {booking_id}",
                            html_content=(
                                f"<h2>Booking Confirmed</h2><p>Dear {html.escape(str(customer_name))}, your booking {html.escape(booking_id)} "
                                f"for room {html.escape(str(assigned_room.room_number))} ({html.escape(str(assigned_room.room_type))}) "
                                f"from {html.escape(check_in_str)} to {html.escape(check_out_str)} is confirmed.</p>"
                                f"<p>Total: {html.escape(currency)} {total_amount:,.2f}</p>"
                            )
                        )
                    except Exception as e:
                        logger.warning(f"Failed to dispatch booking confirmation email: {e}")

                    return {
                        "booking_id": booking_id,
                        "customer_name": res.customer_name,
                        "customer_email": res.customer_email,
                        "room_id": assigned_room.id,
                        "room_number": assigned_room.room_number,
                        "room_type": assigned_room.room_type,
                        "nights": num_nights,
                        "price_per_night": price_per_night,
                        "total_amount": total_amount,
                        "total_price": total_amount,
                        "currency": currency,
                        "check_in": res.check_in,
                        "check_out": res.check_out,
                        "status": "CONFIRMED"
                    }
        except RuntimeError as e:
            if "LockAcquisitionTimeout" in str(e):
                return {"success": False, "status": "LOCKED", "error": "Room inventory is locked by a concurrent booking transaction"}
            raise

    async def tool_modify_booking(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        booking_id = args.get("booking_id")
        if not booking_id:
            return {"success": False, "error": "booking_id is required"}
        async with self._session_scope(organization_id) as session:
            stmt = select(Reservation).where(
                Reservation.id == booking_id,
                Reservation.organization_id == organization_id,
                Reservation.property_id == property_id
            )
            res = await session.execute(stmt)
            res_item = res.scalar_one_or_none()
            if not res_item:
                return {"success": False, "error": f"Reservation '{booking_id}' not found"}
            ownership_error = _booking_ownership_error(args, res_item)
            if ownership_error:
                return {"success": False, "error": ownership_error}
            if res_item.status == "CANCELLED":
                return {"success": False, "error": f"Reservation '{booking_id}' has already been cancelled"}

            new_check_in = args.get("check_in", res_item.check_in)
            new_check_out = args.get("check_out", res_item.check_out)

            try:
                d_in = date.fromisoformat(new_check_in)
                d_out = date.fromisoformat(new_check_out)
                if d_out <= d_in:
                    return {"success": False, "error": "check_out must be strictly after check_in"}
            except ValueError:
                return {"success": False, "error": "Invalid date format"}

            if d_in < date.today():
                return {"success": False, "error": "check_in date cannot be in the past"}
            new_check_in, new_check_out = d_in.isoformat(), d_out.isoformat()

            # The room must be free for the new dates (ignoring this reservation itself).
            if res_item.room_id:
                clash_stmt = select(Reservation.id).where(
                    Reservation.organization_id == organization_id,
                    Reservation.property_id == property_id,
                    Reservation.room_id == res_item.room_id,
                    Reservation.id != res_item.id,
                    Reservation.status.in_(["CONFIRMED", "MODIFIED"]),
                    Reservation.check_in < new_check_out,
                    Reservation.check_out > new_check_in,
                )
                if (await session.execute(clash_stmt)).first() is not None:
                    return {"success": False, "status": "NO_VACANCY", "error": "The room is not available for the new dates. Please choose different dates."}

            num_nights = (d_out - d_in).days
            room_stmt = select(Room).where(
                Room.id == res_item.room_id,
                Room.organization_id == organization_id,
                Room.property_id == property_id
            )
            room_res = await session.execute(room_stmt)
            assigned_room = room_res.scalar_one_or_none()
            rate = assigned_room.price_per_night if assigned_room else 100.0

            res_item.check_in = new_check_in
            res_item.check_out = new_check_out
            res_item.total_amount = round(rate * num_nights, 2)
            res_item.status = "MODIFIED"
            await session.commit()
            return {
                "booking_id": booking_id,
                "status": "MODIFIED",
                "check_in": res_item.check_in,
                "check_out": res_item.check_out,
                "total_amount": res_item.total_amount,
                "message": f"Reservation {booking_id} modified successfully."
            }

    async def tool_cancel_booking(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        booking_id = args.get("booking_id")
        if not booking_id:
            return {"success": False, "error": "booking_id is required"}
        async with self._session_scope(organization_id) as session:
            stmt = select(Reservation).where(
                Reservation.id == booking_id,
                Reservation.organization_id == organization_id,
                Reservation.property_id == property_id
            )
            res = await session.execute(stmt)
            res_item = res.scalar_one_or_none()
            if not res_item:
                return {"success": False, "error": f"Reservation '{booking_id}' not found"}
            ownership_error = _booking_ownership_error(args, res_item)
            if ownership_error:
                return {"success": False, "error": ownership_error}
            if res_item.status == "CANCELLED":
                return {"success": False, "error": f"Reservation '{booking_id}' is already cancelled"}

            res_item.status = "CANCELLED"
            await session.commit()
            return {
                "booking_id": booking_id,
                "status": "CANCELLED",
                "message": f"Reservation {booking_id} cancelled and updated in database."
            }

    async def tool_get_facility_status(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        facility_name = args.get("facility_name", "")
        async with self._session_scope(organization_id) as session:
            stmt = select(Facility).where(
                Facility.organization_id == organization_id,
                Facility.property_id == property_id
            )
            if facility_name:
                stmt = stmt.where(Facility.name.ilike(f"%{facility_name}%"))
            res = await session.execute(stmt)
            facilities = res.scalars().all()
            if facilities:
                f = facilities[0]
                return {
                    "facility_name": f.name,
                    "status": f.status,
                    "operating_hours": f"{f.opening_time} - {f.closing_time}",
                    "current_notes": f.description or ""
                }
            return {"facility_name": facility_name or "Facility", "status": "UNKNOWN", "operating_hours": "N/A"}

    async def tool_get_today_activities(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(Activity).where(
                Activity.organization_id == organization_id,
                Activity.property_id == property_id
            )
            res = await session.execute(stmt)
            acts = res.scalars().all()
            act_list = [
                {
                    "title": getattr(a, "name", None) or getattr(a, "title", "Activity"),
                    "location": getattr(a, "location", None) or getattr(a, "time_slot", "Resort Grounds"),
                    "price": f"${a.price}"
                }
                for a in acts
            ]
            return {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "activities": act_list
            }

    async def tool_get_restaurant_status(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(Restaurant).where(
                Restaurant.organization_id == organization_id,
                Restaurant.property_id == property_id
            )
            res = await session.execute(stmt)
            rests = res.scalars().all()
            return {
                "restaurants": [
                    {
                        "name": r.name,
                        "cuisine": getattr(r, "cuisine_type", None) or getattr(r, "cuisine", "Multicuisine"),
                        "hours": f"{getattr(r, 'opening_time', '07:00 AM')} - {getattr(r, 'closing_time', '11:00 PM')}"
                    }
                    for r in rests
                ]
            }

    async def tool_get_restaurant_menu(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        return {
            "restaurant_name": args.get("restaurant_name", "Property Dining"),
            "menu": "Menu items available at property front desk or live guest portal."
        }

    async def tool_get_current_property_updates(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        async with self._session_scope(organization_id) as session:
            stmt = select(LiveUpdate).where(
                LiveUpdate.organization_id == organization_id,
                LiveUpdate.property_id == property_id,
                LiveUpdate.is_active == True
            )
            res = await session.execute(stmt)
            upds = res.scalars().all()
            updates_list = [
                {
                    "title": u.title,
                    "content": u.content,
                    "type": getattr(u, "type", "ANNOUNCEMENT"),
                    "priority": getattr(u, "priority", "NORMAL"),
                    "timestamp": str(u.created_at)
                }
                for u in upds
            ]
            return {"live_updates": updates_list}

    async def tool_get_weather(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        import httpx
        async with self._session_scope(organization_id) as session:
            stmt = select(Property).where(
                Property.id == property_id,
                Property.organization_id == organization_id
            )
            res = await session.execute(stmt)
            prop = res.scalar_one_or_none()
            loc = prop.address if prop and prop.address else None
            if not loc:
                return {
                    "available": False,
                    "message": "Property address not configured for live weather forecast."
                }
            try:
                async with httpx.AsyncClient(timeout=4.0) as client:
                    geo_res = await client.get(
                        "https://geocoding-api.open-meteo.com/v1/search",
                        params={"name": loc, "count": 1}
                    )
                    if geo_res.status_code == 200:
                        geo_data = geo_res.json()
                        results = geo_data.get("results")
                        if results:
                            lat = results[0]["latitude"]
                            lon = results[0]["longitude"]
                            w_res = await client.get(
                                "https://api.open-meteo.com/v1/forecast",
                                params={
                                    "latitude": lat,
                                    "longitude": lon,
                                    "current": "temperature_2m,relative_humidity_2m,weather_code"
                                }
                            )
                            if w_res.status_code == 200:
                                current = w_res.json().get("current", {})
                                temp_c = current.get("temperature_2m")
                                hum = current.get("relative_humidity_2m")
                                return {
                                    "available": True,
                                    "location": loc,
                                    "temperature": f"{temp_c}°C",
                                    "humidity": f"{hum}%" if hum is not None else "N/A"
                                }
            except Exception:
                pass
            return {
                "available": False,
                "location": loc,
                "message": f"Live weather forecast temporarily unavailable for {loc}."
            }

    async def tool_create_service_request(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        ticket_id = f"SR-{uuid.uuid4().hex[:5].upper()}"
        room_num = args.get("room_number", "Unspecified")
        desc = args.get("request_description") or args.get("description", "Guest service request")
        async with self._session_scope(organization_id) as session:
            ticket = SupportTicket(
                id=ticket_id,
                organization_id=organization_id,
                property_id=property_id,
                category="Service Request",
                room_number=room_num,
                issue_summary=f"Room {room_num}: {desc}",
                status="DISPATCHED",
                priority="NORMAL"
            )
            session.add(ticket)
            await session.commit()
            return {
                "ticket_id": ticket_id,
                "room_number": room_num,
                "request_description": desc,
                "status": "DISPATCHED"
            }

    async def tool_create_support_ticket(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        ticket_id = f"TKT-{uuid.uuid4().hex[:5].upper()}"
        summary = args.get("issue_summary") or "Guest reported issue"
        async with self._session_scope(organization_id) as session:
            ticket = SupportTicket(
                id=ticket_id,
                organization_id=organization_id,
                property_id=property_id,
                category="Support",
                issue_summary=summary,
                status="OPEN",
                priority="HIGH"
            )
            session.add(ticket)
            await session.commit()
            return {
                "ticket_id": ticket_id,
                "issue_summary": summary,
                "status": "OPEN"
            }

    async def tool_handoff_to_human(self, args: Dict[str, Any], organization_id: str, property_id: str) -> Dict[str, Any]:
        reason = args.get("reason", "Guest requested human assistance")
        ticket_id = f"HDF-{uuid.uuid4().hex[:5].upper()}"
        async with self._session_scope(organization_id) as session:
            ticket = SupportTicket(
                id=ticket_id,
                organization_id=organization_id,
                property_id=property_id,
                category="Human Handoff",
                issue_summary=f"Human handoff requested: {reason}",
                status="OPEN",
                priority="URGENT"
            )
            session.add(ticket)
            await session.commit()
            return {
                "status": "HUMAN_HANDOFF_INITIATED",
                "ticket_id": ticket_id,
                "reason": reason,
                "assigned_desk": "Front Desk Concierge"
            }
