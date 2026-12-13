"""Regression tests for the launch-readiness fixes: booking ownership, output filtering,
document extraction, retrieval follow-ups, public chat payload and TTS behaviour."""
import base64
import io
import uuid
import wave
from datetime import date, timedelta

import pytest
from httpx import AsyncClient, ASGITransport

from apps.api.main import app
from apps.api.auth import create_guest_session_token
from apps.api.routers.integrations import DocumentExtractionError, extract_text_from_file_bytes
import apps.api.routers.voice as voice_router
from services.agent_runtime import engine as engine_mod
from services.agent_runtime.tools import HospitalityToolRegistry
from services.database.models import Organization, Property, Room, Reservation
from services.database.session import set_tenant_context


# ---------- booking ownership & availability ----------

async def _seed_booking(db_session):
    org_id = f"org_bk_{uuid.uuid4().hex[:6]}"
    prop_id = f"prop_bk_{uuid.uuid4().hex[:6]}"
    await set_tenant_context(db_session, org_id)
    db_session.add(Organization(id=org_id, name="Bk Org", slug=f"slug-{org_id}"))
    db_session.add(Property(id=prop_id, organization_id=org_id, name="Bk Hotel", currency="INR"))
    await db_session.flush()
    room = Room(id=f"room_{uuid.uuid4().hex[:6]}", organization_id=org_id, property_id=prop_id,
                room_number="101", room_type="Deluxe", price_per_night=5000.0, max_occupancy=2)
    db_session.add(room)
    await db_session.flush()
    d1 = date.today() + timedelta(days=10)
    mine = Reservation(id=f"RES-{uuid.uuid4().hex[:6].upper()}", organization_id=org_id, property_id=prop_id,
                       room_id=room.id, customer_name="Asha", customer_email="asha@example.com",
                       check_in=d1.isoformat(), check_out=(d1 + timedelta(days=2)).isoformat(),
                       total_amount=10000.0, status="CONFIRMED")
    other = Reservation(id=f"RES-{uuid.uuid4().hex[:6].upper()}", organization_id=org_id, property_id=prop_id,
                        room_id=room.id, customer_name="Ravi", customer_email="ravi@example.com",
                        check_in=(d1 + timedelta(days=5)).isoformat(), check_out=(d1 + timedelta(days=7)).isoformat(),
                        total_amount=10000.0, status="CONFIRMED")
    db_session.add_all([mine, other])
    await db_session.commit()
    return org_id, prop_id, mine, other, d1


@pytest.mark.asyncio
async def test_guest_cannot_cancel_booking_without_matching_email(db_session):
    org_id, prop_id, mine, _, _ = await _seed_booking(db_session)
    reg = HospitalityToolRegistry(db_session=db_session)
    guest = {"user_role": "guest"}
    tools = ["cancel_booking"]

    no_email = await reg.execute_tool("cancel_booking", {"booking_id": mine.id}, org_id, prop_id, tools, user_context=guest)
    assert no_email.get("success") is False
    wrong = await reg.execute_tool("cancel_booking", {"booking_id": mine.id, "customer_email": "attacker@example.com"},
                                   org_id, prop_id, tools, user_context=guest)
    assert wrong.get("success") is False
    # A model/client cannot claim staff rights through arguments.
    spoofed = await reg.execute_tool("cancel_booking", {"booking_id": mine.id, "_actor_role": "admin"},
                                     org_id, prop_id, tools, user_context=guest)
    assert spoofed.get("success") is False

    ok = await reg.execute_tool("cancel_booking", {"booking_id": mine.id, "customer_email": "ASHA@example.com"},
                                org_id, prop_id, tools, user_context=guest)
    assert (ok.get("result") or ok).get("status") == "CANCELLED"


@pytest.mark.asyncio
async def test_modify_booking_rejects_overlapping_dates(db_session):
    org_id, prop_id, mine, other, d1 = await _seed_booking(db_session)
    reg = HospitalityToolRegistry(db_session=db_session)
    res = await reg.execute_tool(
        "modify_booking",
        {"booking_id": mine.id, "customer_email": "asha@example.com",
         "check_in": (d1 + timedelta(days=4)).isoformat(), "check_out": (d1 + timedelta(days=6)).isoformat()},
        org_id, prop_id, ["modify_booking"], user_context={"user_role": "guest"},
    )
    payload = res.get("result") or res
    assert payload.get("success") is False and payload.get("status") == "NO_VACANCY"


def test_booking_tool_schemas_ask_for_email():
    schemas = {s["function"]["name"]: s["function"] for s in HospitalityToolRegistry.get_tool_schemas()}
    assert "customer_email" in schemas["create_booking"]["parameters"]["required"]
    for name in ("modify_booking", "cancel_booking"):
        assert {"booking_id", "customer_email"} <= set(schemas[name]["parameters"]["required"])


# ---------- AI engine ----------

def test_output_filter_keeps_prices_and_references():
    text = "Booking RES-4F2A91 confirmed. Total INR 1250000. Call the front desk on +91 98470 12345."
    assert engine_mod._strip_secrets_for_output(text) == text
    assert "4111" not in engine_mod._strip_secrets_for_output("card 4111 1111 1111 1111")


def test_follow_up_retrieval_query_keeps_topic():
    history = [{"role": "user", "content": "What time does the spa open?"}, {"role": "assistant", "content": "9 am."}]
    q = engine_mod._build_retrieval_query("and on Sunday?", history)
    assert "spa" in q and "Sunday" in q
    long_q = "Can you tell me about the airport transfer options and their prices please"
    assert engine_mod._build_retrieval_query(long_q, history) == long_q


def test_translation_skipped_when_already_in_target_script():
    assert engine_mod._mostly_in_script("स्पा सुबह 9 बजे खुलता है", "Hindi")
    assert not engine_mod._mostly_in_script("The spa opens at 9 am", "Hindi")


def test_sarvam_models_route_to_sarvam_endpoint():
    resolved = engine_mod._resolve_model("sarvam-2b")
    kwargs = engine_mod._provider_kwargs(resolved)
    assert kwargs["api_base"].startswith("https://api.sarvam.ai")
    assert kwargs["model"] == "openai/sarvam-m"


def test_sources_extracted_from_context():
    ctx = ('[Citation 1: Spa Guide]\n<retrieved_document index="1">x</retrieved_document>\n\n'
           '[Citation 2: Policies (https://x.test/p)]\n<retrieved_document index="2">y</retrieved_document>')
    assert engine_mod._sources_from_context(ctx) == ["Spa Guide", "Policies"]


# ---------- document extraction ----------

def test_binary_or_scanned_files_are_rejected_not_indexed():
    with pytest.raises(DocumentExtractionError):
        extract_text_from_file_bytes("scan.pdf", b"%PDF-1.7\n\x00\x01\x02 not a real pdf")
    with pytest.raises(DocumentExtractionError):
        extract_text_from_file_bytes("old.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")


def test_csv_rows_keep_headers():
    text = extract_text_from_file_bytes("rates.csv", b"Room,Price\nDeluxe,5000\nSuite,9000\n")
    assert "Room: Deluxe; Price: 5000." in text


def test_docx_tables_are_extracted():
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph("Rate card")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Room", "Price"
    t.cell(1, 0).text, t.cell(1, 1).text = "Deluxe", "5000"
    buf = io.BytesIO()
    d.save(buf)
    text = extract_text_from_file_bytes("rates.docx", buf.getvalue())
    assert "Deluxe | 5000" in text


# ---------- TTS ----------

def _wav_b64(frames: int) -> str:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x00\x00" * frames)
    return base64.b64encode(buf.getvalue()).decode()


def test_tts_text_split_and_wav_merge():
    text = ("This is a sentence that goes on for a while. " * 30).strip()
    parts = voice_router._split_for_tts(text)
    assert len(parts) > 1 and all(len(p) <= voice_router.SARVAM_TTS_CHUNK_CHARS for p in parts)
    assert " ".join(parts).split() == text.split()
    merged = voice_router._merge_wavs([_wav_b64(100), _wav_b64(50)])
    with wave.open(io.BytesIO(base64.b64decode(merged)), "rb") as r:
        assert r.getnframes() == 150


@pytest.mark.asyncio
async def test_tts_failure_returns_503_and_is_not_cached(db_session, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "")
    monkeypatch.setattr(voice_router.settings, "SARVAM_API_KEY", "", raising=False)

    def broken(text, lang):
        raise RuntimeError("provider down")
    monkeypatch.setattr(voice_router, "_gtts_sync", broken)

    org_id = f"org_tts_{uuid.uuid4().hex[:6]}"
    token = create_guest_session_token(conversation_id=str(uuid.uuid4()), organization_id=org_id)
    body = {"text": f"Hello {uuid.uuid4().hex}", "language": "Klingon"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.post("/api/v1/voice/tts", headers={"x-guest-token": token}, json=body)
        assert res.status_code == 503

        # Provider recovers: the same text is synthesised (no cached failure / beep).
        monkeypatch.setattr(voice_router, "_gtts_sync", lambda text, lang: "b2s=")
        res2 = await ac.post("/api/v1/voice/tts", headers={"x-guest-token": token}, json=body)
        assert res2.status_code == 200
        assert res2.json()["format"] == "audio/mp3"
