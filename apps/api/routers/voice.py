import os
import io
import re
import json
import wave
import base64
import asyncio
import logging
import uuid
import hashlib
from collections import OrderedDict
from typing import List, Optional
from fastapi import APIRouter, Request, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from jose import jwt, JWTError
import httpx

from apps.api.config import settings
from services.security.limiter import limiter
from services.operations.feature_flags import feature_flags
from services.resilience.tenant_limiter import enforce_tenant_fair_use_quota, tenant_limiter
from services.integrations.voice_pipeline import voice_pipeline
from services.database.session import get_db, set_tenant_context
from services.database.rls_bootstrap import lookup_api_key_by_hash, lookup_agent_public
from services.database.models import VoiceSession, Agent, AgentStatus, ApiKey, Conversation

router = APIRouter(prefix="/api/v1/voice", tags=["Data Plane - Voice Gateway"])

logger = logging.getLogger("hospitality_agent_cloud.voice")

TTS_AUDIO_CACHE: "OrderedDict[str, dict]" = OrderedDict()
TTS_CACHE_TTL_SECONDS = 3600
TTS_LOCAL_CACHE_MAX = 100

# Longest text spoken in one request (the chat reply). Longer text is spoken up to the last
# full sentence within the limit instead of being cut mid-word.
TTS_MAX_CHARS = 2500
# Sarvam bulbul accepts up to 500 characters per input.
SARVAM_TTS_CHUNK_CHARS = 450

SARVAM_SPEAKERS = {"anushka", "manisha", "vidya", "arya", "abhilash", "karun", "hitesh"}
DEFAULT_SARVAM_SPEAKER = "anushka"

TTS_LANGUAGES = {
    # language: (Sarvam code, gTTS code)
    "English": ("en-IN", "en"),
    "Hindi": ("hi-IN", "hi"),
    "Malayalam": ("ml-IN", "ml"),
    "Tamil": ("ta-IN", "ta"),
    "Telugu": ("te-IN", "te"),
    "Kannada": ("kn-IN", "kn"),
}


class TTSUnavailableError(RuntimeError):
    pass


def _tts_cache_key(org_id: str, language: str, speaker: str, text: str) -> str:
    # Hashed and tenant-scoped: no guest text (names, booking details) in Redis key names.
    digest = hashlib.sha256(f"{org_id}\x1f{language}\x1f{speaker}\x1f{text}".encode("utf-8")).hexdigest()
    return f"hac:tts:v2:{digest}"


def _split_for_tts(text: str, limit: int = SARVAM_TTS_CHUNK_CHARS) -> List[str]:
    """Splits at sentence boundaries (then words) into pieces of at most `limit` characters."""
    parts: List[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?।\n])\s+", text.strip()):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if current and len(current) + 1 + len(sentence) > limit:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return [p for p in parts if p]


def _limit_text(text: str, limit: int = TTS_MAX_CHARS) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = max(text.rfind(p, 0, limit) for p in (". ", "! ", "? ", "। "))
    return text[: cut + 1] if cut > limit // 2 else text[:limit].rsplit(" ", 1)[0]


def _merge_wavs(wav_b64_list: List[str]) -> str:
    """Concatenates WAV clips that share the same format into one WAV."""
    if len(wav_b64_list) == 1:
        return wav_b64_list[0]
    out = io.BytesIO()
    params = None
    with wave.open(out, "wb") as writer:
        for b64 in wav_b64_list:
            with wave.open(io.BytesIO(base64.b64decode(b64)), "rb") as reader:
                p = reader.getparams()
                if params is None:
                    params = p
                    writer.setnchannels(p.nchannels)
                    writer.setsampwidth(p.sampwidth)
                    writer.setframerate(p.framerate)
                elif (p.nchannels, p.sampwidth, p.framerate) != (params.nchannels, params.sampwidth, params.framerate):
                    raise ValueError("WAV clips differ in format")
                writer.writeframes(reader.readframes(reader.getnframes()))
    return base64.b64encode(out.getvalue()).decode("ascii")


async def _sarvam_tts(text: str, language_code: str, speaker: str, api_key: str) -> str:
    clips: List[str] = []
    async with httpx.AsyncClient(timeout=20.0) as client:
        for piece in _split_for_tts(text):
            res = await client.post(
                "https://api.sarvam.ai/text-to-speech",
                json={"inputs": [piece], "target_language_code": language_code, "speaker": speaker, "model": "bulbul:v2"},
                headers={"api-subscription-key": api_key, "Content-Type": "application/json"},
            )
            if res.status_code != 200:
                raise TTSUnavailableError(f"Sarvam TTS HTTP {res.status_code}")
            audios = res.json().get("audios") or []
            if not audios or not audios[0]:
                raise TTSUnavailableError("Sarvam TTS returned no audio")
            clips.append(audios[0])
    return _merge_wavs(clips)


def _gtts_sync(text: str, lang: str) -> str:
    from gtts import gTTS
    buf = io.BytesIO()
    gTTS(text=text, lang=lang).write_to_fp(buf)
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def _safe_redis():
    try:
        from services.common.redis_service import get_redis_client
        return await get_redis_client()
    except Exception as e:
        logger.warning("[TTS] Redis unavailable (%s); using the in-process cache only.", e)
        return None


async def _cache_get(redis, key: str) -> Optional[dict]:
    if redis is not None:
        try:
            raw = await redis.get(key)
            if raw:
                return json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
        except Exception:
            pass
    hit = TTS_AUDIO_CACHE.get(key)
    if hit is not None:
        TTS_AUDIO_CACHE.move_to_end(key)
    return hit


async def _cache_set(redis, key: str, value: dict) -> None:
    if redis is not None:
        try:
            await redis.set(key, json.dumps(value), ex=TTS_CACHE_TTL_SECONDS)
        except Exception:
            pass
    TTS_AUDIO_CACHE[key] = value
    TTS_AUDIO_CACHE.move_to_end(key)
    while len(TTS_AUDIO_CACHE) > TTS_LOCAL_CACHE_MAX:
        TTS_AUDIO_CACHE.popitem(last=False)


async def _meter_tts(redis, org_id: str, chars: int) -> None:
    if redis is None:
        return
    try:
        await redis.incrby(f"hac:tts_usage:{org_id}:chars", chars)
        await redis.incr(f"hac:tts_usage:{org_id}:requests")
    except Exception as e:
        logger.warning("[TTS] Usage metering failed for org=%s: %s", org_id, e)


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10000)
    language: Optional[str] = "English"
    voice_id: Optional[str] = None


class VoiceSessionIngestRequest(BaseModel):
    conversation_id: str
    agent_id: str
    duration_seconds: int = Field(..., ge=0, le=4 * 3600)
    raw_transcript: str = Field("", max_length=200000)
    organization_id: Optional[str] = None
    property_id: Optional[str] = None
    consent_acknowledged: bool = True


def _decode_bearer_or_guest(request: Request) -> Optional[dict]:
    """Returns the verified claims of a guest-session or access token sent as
    `Authorization: Bearer`, `x-guest-token` or the access_token cookie; None if absent."""
    auth_header = request.headers.get("Authorization") or request.headers.get("authorization")
    raw_token = None
    if auth_header and auth_header.startswith("Bearer "):
        raw_token = auth_header[7:].strip()
    elif request.headers.get("x-guest-token"):
        raw_token = request.headers.get("x-guest-token").strip()
    elif request.cookies.get("access_token"):
        raw_token = request.cookies.get("access_token")
    if not raw_token:
        return None
    try:
        payload = jwt.decode(raw_token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM], options={"verify_aud": False})
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Invalid authentication token: {e}")
    if payload.get("token_type") not in ("guest_session", "access"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type for this endpoint. Must be guest_session or access token."
        )
    if not payload.get("org_id"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing organization context.")
    return payload


async def get_tts_principal_and_org(
    request: Request,
    db: AsyncSession = Depends(get_db, scope="function")
) -> str:
    """Authenticates the TTS caller via API key, guest session token (Bearer or x-guest-token)
    or access token. Rejects anonymous calls and never trusts client X-Tenant-ID headers."""
    api_key_header = request.headers.get("x-api-key") or request.headers.get("X-API-Key")
    if api_key_header:
        key_hash = hashlib.sha256(api_key_header.strip().encode("utf-8")).hexdigest()
        api_key_row = await lookup_api_key_by_hash(db, key_hash)
        if not api_key_row or not api_key_row.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
        return api_key_row.organization_id

    payload = _decode_bearer_or_guest(request)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required: guest session token, access token, or API key required."
        )
    return payload["org_id"]


@router.post("/tts")
@limiter.limit("20/minute")
async def text_to_speech_gateway(
    request: Request,
    req: TTSRequest,
    org_id: str = Depends(get_tts_principal_and_org),
    db: AsyncSession = Depends(get_db, scope="function")
):
    if feature_flags.is_kill_switch_active("kill_switch_voice") or not feature_flags.is_enabled("voice", org_id=org_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="FEATURE_DISABLED: Voice subsystem is disabled or kill switch engaged."
        )

    rate_ok, rem_tokens, retry_sec = await tenant_limiter.consume(org_id=org_id, cost=1)
    if not rate_ok:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for tenant. Burst limit: {tenant_limiter.default_burst_capacity}.",
            headers={"Retry-After": str(retry_sec)}
        )

    language = req.language if req.language in TTS_LANGUAGES else "English"
    sarvam_code, gtts_code = TTS_LANGUAGES[language]
    speaker = (req.voice_id or "").strip().lower()
    speaker = speaker if speaker in SARVAM_SPEAKERS else DEFAULT_SARVAM_SPEAKER
    text = _limit_text(req.text)
    if not text:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to speak.")

    redis = await _safe_redis()
    cache_key = _tts_cache_key(org_id, language, speaker, text)
    cached = await _cache_get(redis, cache_key)
    if cached:
        return {**cached, "source": "INDIC_VOICE_TTS_CACHED"}

    # Only text that is actually synthesised is metered.
    await _meter_tts(redis, org_id, len(text))

    sarvam_key = os.getenv("SARVAM_API_KEY") or settings.SARVAM_API_KEY or ""
    if sarvam_key and not sarvam_key.startswith(("placeholder", "dummy")):
        try:
            audio = await _sarvam_tts(text, sarvam_code, speaker, sarvam_key)
            result = {"audio_base64": audio, "format": "audio/wav"}
            await _cache_set(redis, cache_key, result)
            return {**result, "source": "REAL_SARVAM_AI_TTS"}
        except Exception as e:
            logger.warning("[TTS] Sarvam TTS failed for org=%s lang=%s: %s", org_id, language, e)

    # gTTS uses an unofficial Google Translate endpoint: development only.
    if not settings.is_production:
        try:
            audio = await asyncio.to_thread(_gtts_sync, text, gtts_code)
            result = {"audio_base64": audio, "format": "audio/mp3"}
            await _cache_set(redis, cache_key, result)
            return {**result, "source": "REAL_GTTS_INDIC_VOICE"}
        except Exception as e:
            logger.warning("[TTS] gTTS failed (dev fallback) lang=%s: %s", language, e)

    # No audio rather than a placeholder tone: the client then uses the browser's own voice.
    # Failures are not cached, so speech works again as soon as the provider recovers.
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="TTS_UNAVAILABLE: Speech synthesis is temporarily unavailable."
    )


@router.post("/sessions", dependencies=[Depends(enforce_tenant_fair_use_quota)])
async def record_voice_session(
    request: Request,
    req: VoiceSessionIngestRequest,
    db: AsyncSession = Depends(get_db, scope="function")
):
    # Security Control (C8): Lookup agent and derive tenant/property server-side
    agent = await lookup_agent_public(db, req.agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{req.agent_id}' not found."
        )
    status_val = agent.status.value if hasattr(agent.status, "value") else str(agent.status)
    if status_val != AgentStatus.ACTIVE.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Agent '{req.agent_id}' is not active (status: {status_val})."
        )

    effective_org_id = agent.organization_id
    effective_prop_id = agent.property_id

    # Billable data: the caller must hold this conversation's guest token, or be staff / an API
    # key of the agent's organization. Public agent ids alone are not enough.
    caller_org = None
    api_key_header = request.headers.get("x-api-key") or request.headers.get("X-API-Key")
    if api_key_header:
        key_hash = hashlib.sha256(api_key_header.strip().encode("utf-8")).hexdigest()
        api_key_row = await lookup_api_key_by_hash(db, key_hash)
        if not api_key_row or not api_key_row.is_active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
        caller_org = api_key_row.organization_id
    else:
        claims = _decode_bearer_or_guest(request)
        if claims is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required: guest session token, access token, or API key required.")
        caller_org = claims.get("org_id")
        if claims.get("token_type") == "guest_session":
            token_conv = claims.get("conversation_id") or claims.get("conv_id")
            if token_conv != req.conversation_id:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Guest token does not match this conversation.")
    if caller_org != effective_org_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to record sessions for this agent.")

    await set_tenant_context(db, effective_org_id)

    conv_res = await db.execute(select(Conversation.agent_id).where(Conversation.id == req.conversation_id))
    conv_agent_id = conv_res.scalar_one_or_none()
    if conv_agent_id is None or conv_agent_id != agent.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found for this agent.")

    if feature_flags.is_kill_switch_active("kill_switch_voice") or not feature_flags.is_enabled("voice", org_id=effective_org_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="FEATURE_DISABLED: Voice subsystem is disabled or kill switch engaged."
        )

    # 1. Enforce recording consent chime
    if not voice_pipeline.verify_recording_consent(req.consent_acknowledged):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CONSENT_REQUIRED: Guest did not acknowledge recording consent chime."
        )

    # 2. Redact PCI DSS data from transcript
    clean_transcript = voice_pipeline.redact_pci_data_from_transcript(req.raw_transcript)

    # 3. Calculate telephony cost and billable minutes
    cost_usd, billable_mins = voice_pipeline.calculate_voice_session_cost(req.duration_seconds)

    # 4. Save VoiceSession to DB strictly bounded by derived tenant & property
    session_id = str(uuid.uuid4())
    v_session = VoiceSession(
        id=session_id,
        conversation_id=req.conversation_id,
        organization_id=effective_org_id,
        property_id=effective_prop_id,
        agent_id=agent.id,
        duration_seconds=req.duration_seconds,
        cost=cost_usd,
        status="COMPLETED"
    )
    db.add(v_session)
    await db.commit()

    return {
        "session_id": session_id,
        "clean_transcript": clean_transcript,
        "billable_minutes": billable_mins,
        "cost_usd": cost_usd,
        "status": "COMPLETED"
    }
