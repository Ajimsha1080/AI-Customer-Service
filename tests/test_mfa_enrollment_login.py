"""MFA at sign-in: users who must use MFA but never enrolled can enroll during login (no lockout),
tickets are scoped to their step, and Google sign-in applies the same MFA policy as passwords."""
import uuid

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from apps.api.main import app
from apps.api.config import settings
from apps.api.auth import hash_password
from apps.api.routers import auth as auth_router
from services.database.models import Organization, User, UserRole
from services.database.session import set_tenant_context

client = TestClient(app, base_url="http://testserver")
PASSWORD = "StrongPassword_Enroll_2026!"


def _register(prefix: str) -> dict:
    res = client.post("/api/v1/auth/register", json={
        "email": f"{prefix}_{uuid.uuid4().hex[:8]}@enterprise.test",
        "password": PASSWORD,
        "full_name": "Enroll Test",
    })
    assert res.status_code == 200, res.text
    return res.json()["user"]


async def _enforce_org_mfa(db_session, org_id: str) -> None:
    await set_tenant_context(db_session, org_id)
    await db_session.execute(update(Organization).where(Organization.id == org_id).values(mfa_enforced=True))
    await db_session.commit()


def _login(email: str) -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return res.json()


@pytest.mark.asyncio
async def test_org_enforced_mfa_user_enrolls_during_login(db_session):
    user = _register("enforce")
    await _enforce_org_mfa(db_session, user["organization_id"])

    challenge = _login(user["email"])
    assert challenge["mfa_required"] is True
    assert challenge["mfa_enrollment_required"] is True
    assert "access_token" not in challenge
    ticket = challenge["mfa_ticket"]

    # An enrollment ticket cannot be spent on the verify step.
    assert client.post("/api/v1/auth/mfa/verify", json={"mfa_ticket": ticket, "code": "123456"}).status_code == 401

    setup = client.post("/api/v1/auth/mfa/enroll/setup", json={"mfa_ticket": ticket})
    assert setup.status_code == 200, setup.text
    # A repeated setup call (double render, retry, reload) must show the same key, not replace it.
    repeat = client.post("/api/v1/auth/mfa/enroll/setup", json={"mfa_ticket": ticket})
    assert repeat.json()["secret"] == setup.json()["secret"]
    totp = pyotp.TOTP(setup.json()["secret"])
    assert setup.json()["otpauth_url"].startswith("otpauth://totp/")

    bad = client.post("/api/v1/auth/mfa/enroll/complete", json={"mfa_ticket": ticket, "code": "000000"})
    assert bad.status_code == 400

    done = client.post("/api/v1/auth/mfa/enroll/complete", json={"mfa_ticket": ticket, "code": totp.now()})
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["access_token"]
    assert len(body["recovery_codes"]) == 10
    assert body["user"]["email"] == user["email"]
    assert done.cookies.get("access_token") or "access_token" in done.headers.get("set-cookie", "")

    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["mfa_enabled"] is True

    # The ticket cannot be replayed to swap in a different authenticator.
    assert client.post("/api/v1/auth/mfa/enroll/setup", json={"mfa_ticket": ticket}).status_code == 409

    # Next sign-in asks for a code from the enrolled authenticator; a recovery code works.
    again = _login(user["email"])
    assert again["mfa_required"] is True and again["mfa_enrollment_required"] is False
    verify = client.post("/api/v1/auth/mfa/verify", json={"mfa_ticket": again["mfa_ticket"], "code": body["recovery_codes"][0]})
    assert verify.status_code == 200, verify.text


@pytest.mark.asyncio
async def test_verify_ticket_cannot_enroll(db_session):
    user = _register("verifyonly")
    token = client.post("/api/v1/auth/login", json={"email": user["email"], "password": PASSWORD}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    secret = client.post("/api/v1/auth/mfa/setup", headers=headers).json()["secret"]
    assert client.post("/api/v1/auth/mfa/enable", headers=headers, json={"secret": secret, "code": pyotp.TOTP(secret).now()}).status_code == 200

    challenge = _login(user["email"])
    assert challenge["mfa_enrollment_required"] is False
    res = client.post("/api/v1/auth/mfa/enroll/setup", json={"mfa_ticket": challenge["mfa_ticket"]})
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_super_admin_without_mfa_is_offered_enrollment_not_locked_out(db_session):
    email = f"root_{uuid.uuid4().hex[:8]}@platform.test"
    org_id = f"org_root_{uuid.uuid4().hex[:6]}"
    await set_tenant_context(db_session, org_id)
    db_session.add(Organization(id=org_id, name="Platform", slug=f"slug-{org_id}", status="active"))
    await db_session.flush()
    db_session.add(User(
        id=str(uuid.uuid4()), organization_id=org_id, email=email, hashed_password=hash_password(PASSWORD),
        full_name="Root", role=UserRole.SUPER_ADMIN, is_active=True, email_verified=True,
    ))
    await db_session.commit()

    challenge = _login(email)
    assert challenge["mfa_required"] is True
    assert challenge["mfa_enrollment_required"] is True
    setup = client.post("/api/v1/auth/mfa/enroll/setup", json={"mfa_ticket": challenge["mfa_ticket"]})
    assert setup.status_code == 200, setup.text


class _FakeGoogleResponse:
    def __init__(self, status_code, data):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


def _fake_google_client(email: str):
    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, *args, **kwargs):
            return _FakeGoogleResponse(200, {"access_token": "g-access", "id_token": "g-id"})

        async def get(self, *args, **kwargs):
            return _FakeGoogleResponse(200, {"email": email, "verified_email": True, "name": "G User"})

    return _Client


def _google_callback(monkeypatch, email: str):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id")
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setattr(auth_router.httpx, "AsyncClient", _fake_google_client(email))
    return client.post("/api/v1/auth/google/callback", json={
        "code": "auth-code", "state": auth_router.generate_oauth_state(),
    })


@pytest.mark.asyncio
async def test_google_sign_in_sets_session_cookie(db_session, monkeypatch):
    user = _register("google")
    res = _google_callback(monkeypatch, user["email"])
    assert res.status_code == 200, res.text
    assert res.json()["access_token"]
    assert "access_token" in res.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_google_sign_in_cannot_bypass_enforced_mfa(db_session, monkeypatch):
    user = _register("googlemfa")
    await _enforce_org_mfa(db_session, user["organization_id"])
    res = _google_callback(monkeypatch, user["email"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["mfa_required"] is True
    assert "access_token" not in body
    assert "access_token" not in res.headers.get("set-cookie", "")


@pytest.mark.asyncio
async def test_login_mfa_challenge_works_with_postgres_bootstrap_row(db_session, monkeypatch):
    """On Postgres, login gets the user from the RLS bootstrap function, which omits mfa_secret.
    The MFA challenge must not depend on that field (this crashed login with a 500 on Postgres)."""
    from types import SimpleNamespace

    user = _register("bootstrap")
    await _enforce_org_mfa(db_session, user["organization_id"])
    real_lookup = auth_router.lookup_user_by_email

    async def bootstrap_like_lookup(db, email):
        u = await real_lookup(db, email)
        if u is None:
            return None
        fields = ("id", "organization_id", "email", "hashed_password", "full_name", "role",
                  "custom_role_id", "is_active", "mfa_enabled", "email_verified", "created_at")
        return SimpleNamespace(**{f: getattr(u, f) for f in fields})

    monkeypatch.setattr(auth_router, "lookup_user_by_email", bootstrap_like_lookup)
    challenge = _login(user["email"])
    assert challenge["mfa_required"] is True
    assert challenge["mfa_enrollment_required"] is True
