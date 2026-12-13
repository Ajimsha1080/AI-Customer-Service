import hashlib
import secrets
import time
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional
import pyotp
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from jose import jwt, JWTError

from apps.api.config import settings
from services.database.session import get_db, set_tenant_context
from services.database.rls_bootstrap import lookup_user_by_id
from services.database.models import User, UserRole
from services.database.audit import record_audit_log_async
from services.security.encryption import encrypt_value, decrypt_value
from services.common.redis_service import get_redis_client_sync
from apps.api.auth import (
    get_current_user, create_access_token, create_refresh_token,
    verify_password, hash_password, create_user_session, extract_client_ip
)
from apps.api.routers.auth import set_auth_cookies

logger = logging.getLogger("hospitality_agent_cloud.routers.mfa")

router = APIRouter(prefix="/api/v1/auth/mfa", tags=["MFA"])

class MFASetupResponse(BaseModel):
    secret: str
    otpauth_url: str

class MFAEnableRequest(BaseModel):
    code: str
    password: Optional[str] = None
    secret: Optional[str] = None  # Deprecated client-sent secret; server-side pending secret is preferred

class MFAEnableResponse(BaseModel):
    message: str
    recovery_codes: List[str]

class MFAVerifyRequest(BaseModel):
    mfa_ticket: str
    code: str

class MFADisableRequest(BaseModel):
    password: str
    code: str

class MFAEnrollSetupRequest(BaseModel):
    mfa_ticket: str

class MFAEnrollCompleteRequest(BaseModel):
    mfa_ticket: str
    code: str

# A sign-in ticket either asks for a code from an enrolled authenticator ("verify"), or lets a
# user who must use MFA but has not set it up enroll before getting a session ("enroll").
MFA_TICKET_VERIFY = "verify"
MFA_TICKET_ENROLL = "enroll"
_TICKET_MINUTES = {MFA_TICKET_VERIFY: 5, MFA_TICKET_ENROLL: 15}
_PENDING_TTL_SECONDS = 900
MAX_MFA_ATTEMPTS = 5

# Local development without Redis: pending enrollment secrets kept in this process only.
_pending_fallback: dict = {}

def _redis():
    try:
        return get_redis_client_sync()
    except Exception:
        return None

def generate_mfa_ticket(user_id: str, purpose: str = MFA_TICKET_VERIFY) -> str:
    """Generates a short-lived signed sign-in ticket (5 minutes to verify, 15 to enroll) with jti."""
    if purpose not in _TICKET_MINUTES:
        raise ValueError(f"Unknown MFA ticket purpose: {purpose}")
    now = datetime.now(timezone.utc)
    jti = f"mfajti_{uuid.uuid4().hex}"
    payload = {
        "sub": user_id,
        "jti": jti,
        "token_type": "mfa_challenge",
        "purpose": purpose,
        "exp": now + timedelta(minutes=_TICKET_MINUTES[purpose]),
        "iat": now
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

def decode_mfa_ticket_payload(ticket: str) -> dict:
    """Validates MFA challenge ticket and returns full payload."""
    try:
        payload = jwt.decode(ticket, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("token_type") != "mfa_challenge":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid challenge token type."
            )
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ticket subject.")
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="MFA challenge ticket expired or invalid. Please log in again."
        )

def decode_mfa_ticket(ticket: str) -> str:
    """Validates MFA challenge ticket and returns user_id."""
    return decode_mfa_ticket_payload(ticket)["sub"]

def _require_ticket_purpose(payload: dict, purpose: str) -> None:
    # Tickets issued before purposes existed were always verification tickets.
    if payload.get("purpose", MFA_TICKET_VERIFY) != purpose:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This sign-in ticket cannot be used for this step. Please log in again."
        )

async def build_mfa_challenge(db: AsyncSession, user) -> dict:
    """Login response for a user who must pass MFA: verify an enrolled authenticator, or enroll first.
    On Postgres, login holds a bootstrap row from the RLS lookup function that deliberately omits
    mfa_secret, so enrollment is read from the users table (tenant context is already set)."""
    res = await db.execute(select(User.mfa_secret).where(User.id == user.id))
    enrolled = bool(res.scalar_one_or_none())
    purpose = MFA_TICKET_VERIFY if enrolled else MFA_TICKET_ENROLL
    return {
        "mfa_required": True,
        "mfa_enrollment_required": not enrolled,
        "mfa_ticket": generate_mfa_ticket(user.id, purpose),
        "user_id": user.id,
        "message": (
            "Multi-factor authentication required. Please verify with your authenticator code or recovery code."
            if enrolled else
            "Multi-factor authentication is required for your account. Set up an authenticator app to continue."
        ),
    }

async def is_mfa_required(db: AsyncSession, user: User) -> bool:
    """MFA applies when the user enabled it, is a Super Admin, or their organization enforces it."""
    if user.mfa_enabled:
        return True
    role_val = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_val == UserRole.SUPER_ADMIN.value:
        return True
    if user.organization_id:
        from services.database.models import Organization
        res = await db.execute(select(Organization).where(Organization.id == user.organization_id))
        org = res.scalar_one_or_none()
        if org and org.mfa_enforced:
            return True
    return False

def _store_pending_secret(user_id: str, secret: str) -> None:
    r = _redis()
    if r:
        try:
            r.setex(f"hac:mfa_pending:{user_id}", _PENDING_TTL_SECONDS, secret)
            return
        except Exception as e:
            if settings.is_production:
                raise RuntimeError(f"Failed to store pending MFA secret in Redis: {e}")
    elif settings.is_production:
        raise RuntimeError("Redis is required to store pending MFA secrets in production.")
    _pending_fallback[user_id] = (secret, time.time() + _PENDING_TTL_SECONDS)

def _load_pending_secret(user_id: str) -> Optional[str]:
    r = _redis()
    if r:
        try:
            val = r.get(f"hac:mfa_pending:{user_id}")
            if val:
                return val.decode("utf-8") if isinstance(val, bytes) else val
        except Exception:
            pass
    if settings.is_production:
        return None
    entry = _pending_fallback.get(user_id)
    if entry and entry[1] > time.time():
        return entry[0]
    _pending_fallback.pop(user_id, None)
    return None

def _get_or_create_pending_secret(user_id: str) -> str:
    """Returns the user's pending enrollment secret, creating one only if none is pending, so a
    repeated or concurrent setup request shows the same key instead of silently replacing it."""
    candidate = pyotp.random_base32()
    r = _redis()
    if r:
        try:
            key = f"hac:mfa_pending:{user_id}"
            r.set(key, candidate, nx=True, ex=_PENDING_TTL_SECONDS)
            val = r.get(key)
            if val:
                return val.decode("utf-8") if isinstance(val, bytes) else val
        except Exception as e:
            if settings.is_production:
                raise RuntimeError(f"Failed to store pending MFA secret in Redis: {e}")
    elif settings.is_production:
        raise RuntimeError("Redis is required to store pending MFA secrets in production.")
    existing = _load_pending_secret(user_id)
    if existing:
        return existing
    _pending_fallback[user_id] = (candidate, time.time() + _PENDING_TTL_SECONDS)
    return candidate

def _clear_pending_secret(user_id: str) -> None:
    _pending_fallback.pop(user_id, None)
    r = _redis()
    if r:
        try:
            r.delete(f"hac:mfa_pending:{user_id}")
        except Exception:
            pass

def _ensure_not_locked(r, ticket_jti: str, user_id: str) -> None:
    if not r:
        return
    try:
        ticket_attempts = int(r.get(f"hac:mfa_ticket_attempts:{ticket_jti}") or 0)
        account_attempts = int(r.get(f"hac:mfa_account_attempts:{user_id}") or 0)
    except Exception:
        return
    if ticket_attempts >= MAX_MFA_ATTEMPTS or account_attempts >= MAX_MFA_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="MFA challenge locked: maximum 5 failed attempts exceeded. Please log in again."
        )

def _record_failed_attempt(r, ticket_jti: str, user_id: str) -> None:
    """Counts a failed code; raises 429 once the ticket or account reaches the limit."""
    if not r:
        return
    try:
        t_att = r.incr(f"hac:mfa_ticket_attempts:{ticket_jti}")
        r.expire(f"hac:mfa_ticket_attempts:{ticket_jti}", 300)
        a_att = r.incr(f"hac:mfa_account_attempts:{user_id}")
        r.expire(f"hac:mfa_account_attempts:{user_id}", 300)
    except Exception:
        return
    if t_att >= MAX_MFA_ATTEMPTS or a_att >= MAX_MFA_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="MFA challenge locked: maximum 5 failed attempts exceeded. Please log in again."
        )

def _clear_attempts(r, ticket_jti: str, user_id: str) -> None:
    if r:
        try:
            r.delete(f"hac:mfa_ticket_attempts:{ticket_jti}")
            r.delete(f"hac:mfa_account_attempts:{user_id}")
        except Exception:
            pass

def _totp_code_used(r, user_id: str, code: str) -> bool:
    if not r:
        return False
    try:
        return bool(r.exists(f"hac:totp_used:{user_id}:{code}"))
    except Exception:
        return False

def _mark_totp_code_used(r, user_id: str, code: str) -> None:
    if r:
        try:
            r.setex(f"hac:totp_used:{user_id}:{code}", 90, "1")
        except Exception:
            pass

def _new_recovery_codes() -> tuple:
    """10 single-use recovery codes of 80 bits each (5 blocks of 4 hex chars); returns (raw, hashed)."""
    raw_codes, hashed = [], []
    for _ in range(10):
        token_hex = secrets.token_hex(10).upper()
        code = "-".join(token_hex[i:i + 4] for i in range(0, 20, 4))
        raw_codes.append(code)
        hashed.append(hash_password(code))
    return raw_codes, hashed

def _user_summary(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value if hasattr(user.role, "value") else str(user.role),
        "organization_id": user.organization_id,
    }

async def _load_ticket_user(db: AsyncSession, user_id: str) -> User:
    u_boot = await lookup_user_by_id(db, user_id)
    if u_boot and u_boot.organization_id:
        await set_tenant_context(db, u_boot.organization_id)
    res = await db.execute(select(User).where(User.id == user_id))
    user = res.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account invalid or deactivated."
        )
    return user

async def issue_login_session(db: AsyncSession, request: Request, response: Response, user: User, login_type: str, details: Optional[dict] = None) -> dict:
    """Issues access/refresh tokens, records the session and audit entry, and sets the auth cookies."""
    access_token = create_access_token({
        "sub": user.id,
        "org_id": user.organization_id,
        "role": user.role.value if hasattr(user.role, "value") else str(user.role)
    })
    refresh_token = create_refresh_token({"sub": user.id})
    await create_user_session(
        db=db,
        user_id=user.id,
        org_id=user.organization_id,
        access_token=access_token,
        ip_address=extract_client_ip(request),
        user_agent=request.headers.get("User-Agent")
    )
    set_auth_cookies(response, access_token, refresh_token)
    await record_audit_log_async(
        org_id=user.organization_id,
        user_id=user.id,
        action="USER_LOGGED_IN",
        target_type="user",
        target_id=user.id,
        details={"login_type": login_type, **(details or {})},
        db=db
    )
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": _user_summary(user),
    }

@router.post("/setup", response_model=MFASetupResponse)
async def setup_mfa(
    current_user: User = Depends(get_current_user)
):
    """Initiates TOTP multi-factor enrollment by issuing and storing a server-side pending secret."""
    secret = pyotp.random_base32()
    _store_pending_secret(current_user.id, secret)

    totp = pyotp.TOTP(secret)
    otpauth_url = totp.provisioning_uri(
        name=current_user.email,
        issuer_name="Enterprise AI Concierge"
    )
    return {"secret": secret, "otpauth_url": otpauth_url}

@router.post("/enable", response_model=MFAEnableResponse)
async def enable_mfa(
    req: MFAEnableRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Re-authenticates user password, validates server-side pending TOTP, blocks code reuse,
    and returns 10 single-use >=80-bit Argon2-hashed recovery codes."""
    # 1. Re-authentication check
    if req.password:
        if not verify_password(req.password, current_user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect password for MFA enrollment re-authentication."
            )
    elif settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Password re-authentication is required to enable MFA in production."
        )

    # 2. Retrieve server-side pending secret (do not trust client-sent secret)
    r = _redis()
    secret_to_use = _load_pending_secret(current_user.id)
    if not secret_to_use:
        # In non-production tests that mock setup, allow fallback to req.secret if provided
        if not settings.is_production and req.secret:
            secret_to_use = req.secret
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA enrollment not initiated or expired. Please call /setup first."
            )

    # 3. Block TOTP code reuse
    code_clean = req.code.strip()
    if r:
        try:
            if r.exists(f"hac:totp_used:{current_user.id}:{code_clean}"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="TOTP code has already been used. Please wait for the next time window."
                )
        except HTTPException:
            raise
        except Exception:
            pass

    # 4. Verify TOTP code
    totp = pyotp.TOTP(secret_to_use)
    if not totp.verify(code_clean, valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code. Please check your authenticator app and try again."
        )

    _clear_pending_secret(current_user.id)

    # 5. Generate 10 single-use recovery codes with >= 80 bits of entropy, Argon2-hashed
    raw_recovery_codes, hashed_codes = _new_recovery_codes()

    current_user = await db.merge(current_user)
    current_user.mfa_secret = encrypt_value(secret_to_use, org_id=current_user.organization_id)
    current_user.mfa_enabled = True
    current_user.mfa_recovery_codes = hashed_codes
    await db.flush()

    await record_audit_log_async(
        org_id=current_user.organization_id,
        user_id=current_user.id,
        action="MFA_ENABLED",
        target_type="user",
        target_id=current_user.id,
        details={"method": "TOTP"},
        db=db
    )
    await db.commit()

    return {
        "message": "Multi-factor authentication successfully enabled. Store these recovery codes securely.",
        "recovery_codes": raw_recovery_codes
    }

@router.post("/verify")
async def verify_mfa_login(
    req: MFAVerifyRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Completes login authentication with ticket locking after 5 failures, per-account rate limiting,
    TOTP code reuse blocking, and Argon2 recovery code verification."""
    ticket_payload = decode_mfa_ticket_payload(req.mfa_ticket)
    _require_ticket_purpose(ticket_payload, MFA_TICKET_VERIFY)
    user_id = ticket_payload["sub"]
    ticket_jti = ticket_payload.get("jti", user_id)

    r = _redis()
    _ensure_not_locked(r, ticket_jti, user_id)
    user = await _load_ticket_user(db, user_id)

    verified = False
    used_recovery = False
    code_clean = req.code.strip().upper()

    # 1. Check TOTP
    if user.mfa_secret:
        if _totp_code_used(r, user.id, code_clean):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="TOTP code has already been used. Please wait for the next time window."
            )
        raw_secret = decrypt_value(user.mfa_secret, org_id=user.organization_id)
        if pyotp.TOTP(raw_secret).verify(code_clean, valid_window=1):
            verified = True
            _mark_totp_code_used(r, user.id, code_clean)

    # 2. Check Recovery Codes (Argon2-hashed) if TOTP failed
    if not verified and user.mfa_recovery_codes:
        matched_hash = None
        for h in user.mfa_recovery_codes:
            # Check Argon2 match (or legacy SHA256 fallback during transition)
            if verify_password(code_clean, h) or hashlib.sha256(code_clean.encode("utf-8")).hexdigest() == h:
                matched_hash = h
                break
        if matched_hash:
            verified = True
            used_recovery = True
            user.mfa_recovery_codes = [c for c in user.mfa_recovery_codes if c != matched_hash]
            await db.flush()

    if not verified:
        _record_failed_attempt(r, ticket_jti, user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid MFA verification code or recovery code."
        )

    _clear_attempts(r, ticket_jti, user.id)
    return await issue_login_session(
        db, request, response, user, login_type="mfa", details={"used_recovery_code": used_recovery}
    )

@router.post("/enroll/setup", response_model=MFASetupResponse)
async def enroll_setup_with_ticket(
    req: MFAEnrollSetupRequest,
    db: AsyncSession = Depends(get_db, scope="function")
):
    """First-time enrollment during sign-in, for users who must use MFA but have not set it up.
    Authorised by the enrollment ticket that login issues after the password (or Google) check."""
    payload = decode_mfa_ticket_payload(req.mfa_ticket)
    _require_ticket_purpose(payload, MFA_TICKET_ENROLL)
    user = await _load_ticket_user(db, payload["sub"])
    if user.mfa_secret:
        # Never let a ticket replace an authenticator that is already enrolled.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already set up for this account. Please log in again and enter your code."
        )

    secret = _get_or_create_pending_secret(user.id)
    otpauth_url = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name="Enterprise AI Concierge")
    return {"secret": secret, "otpauth_url": otpauth_url}

@router.post("/enroll/complete")
async def enroll_complete_with_ticket(
    req: MFAEnrollCompleteRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Confirms the first authenticator code, turns MFA on, returns recovery codes and signs the user in."""
    payload = decode_mfa_ticket_payload(req.mfa_ticket)
    _require_ticket_purpose(payload, MFA_TICKET_ENROLL)
    user_id = payload["sub"]
    ticket_jti = payload.get("jti", user_id)

    r = _redis()
    _ensure_not_locked(r, ticket_jti, user_id)
    user = await _load_ticket_user(db, user_id)
    if user.mfa_secret:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already set up for this account. Please log in again and enter your code."
        )

    secret = _load_pending_secret(user.id)
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA setup expired. Please start the setup again."
        )

    code_clean = req.code.strip()
    if _totp_code_used(r, user.id, code_clean) or not pyotp.TOTP(secret).verify(code_clean, valid_window=1):
        _record_failed_attempt(r, ticket_jti, user.id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid verification code. Please check your authenticator app and try again."
        )

    _mark_totp_code_used(r, user.id, code_clean)
    _clear_pending_secret(user.id)
    _clear_attempts(r, ticket_jti, user.id)

    raw_codes, hashed_codes = _new_recovery_codes()
    user.mfa_secret = encrypt_value(secret, org_id=user.organization_id)
    user.mfa_enabled = True
    user.mfa_recovery_codes = hashed_codes
    await db.flush()

    await record_audit_log_async(
        org_id=user.organization_id,
        user_id=user.id,
        action="MFA_ENABLED",
        target_type="user",
        target_id=user.id,
        details={"method": "TOTP", "enrolled_at_login": True},
        db=db
    )
    result = await issue_login_session(db, request, response, user, login_type="mfa_enrollment")
    result["recovery_codes"] = raw_codes
    return result

@router.post("/disable")
async def disable_mfa(
    req: MFADisableRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function")
):
    """Disables MFA after verifying user password and current TOTP code.
    MFA is strictly MANDATORY for SUPER_ADMIN accounts and cannot be disabled."""
    if current_user.role == UserRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="MFA is mandatory for Super Admin accounts and cannot be disabled."
        )

    if not verify_password(req.password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password."
        )

    if not current_user.mfa_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MFA is not enabled on this account."
        )

    raw_secret = decrypt_value(current_user.mfa_secret, org_id=current_user.organization_id)
    totp = pyotp.TOTP(raw_secret)
    if not totp.verify(req.code, valid_window=1):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid TOTP verification code."
        )

    current_user.mfa_enabled = False
    current_user.mfa_secret = None
    current_user.mfa_recovery_codes = []
    await db.flush()

    await record_audit_log_async(
        org_id=current_user.organization_id,
        user_id=current_user.id,
        action="MFA_DISABLED",
        target_type="user",
        target_id=current_user.id,
        details={},
        db=db
    )

    return {"message": "MFA has been successfully disabled."}
