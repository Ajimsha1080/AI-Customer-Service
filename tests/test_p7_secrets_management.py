import time
import pytest
from services.security.secrets_service import (
    SecretsManagerService,
    validate_production_secrets,
    is_placeholder_secret,
)


def test_p7_placeholder_detection():
    assert is_placeholder_secret(None) is True
    assert is_placeholder_secret("") is True
    assert is_placeholder_secret("short") is True
    assert is_placeholder_secret("change_me_in_production_now") is True
    assert is_placeholder_secret("c89f2a71d0e543b8a1c93746501928374651928374650192") is False


def test_p7_production_startup_validation_blocks_missing_secrets():
    class InvalidMockConfig:
        ENVIRONMENT = "production"
        is_production = True
        SECRET_KEY = "change_me_secret_key"
        DATABASE_URL = "postgresql+asyncpg://app_user:pw@db:5432/hac"
        REDIS_PASSWORD = ""
        STRIPE_SECRET_KEY = "dummy_stripe_key_value"
        STRIPE_WEBHOOK_SECRET = "whsec_real_1234567890abcdef"
        WHATSAPP_APP_SECRET = "wa_sec_real_1234567890abcdef"

    with pytest.raises(RuntimeError) as exc:
        validate_production_secrets(config=InvalidMockConfig())

    err = str(exc.value)
    assert "SECRET_KEY" in err
    assert "REDIS_PASSWORD" in err
    assert "STRIPE_SECRET_KEY" in err


def test_p7_production_startup_validation_succeeds_on_real_secrets():
    class ValidMockConfig:
        ENVIRONMENT = "production"
        is_production = True
        SECRET_KEY = "c89f2a71d0e543b8a1c93746501928374651928374650192"
        DATABASE_URL = "postgresql+asyncpg://app_user:9f8e7d6c5b4a3102@db.prod.internal:5432/hac"
        REDIS_PASSWORD = "redis_prod_pw_9f8a7b6c5d4e3f2a1b0c9d8e7"
        STRIPE_SECRET_KEY = "sk_" + "test_synthetic_" + "51P7x9Q8A2B3C4D5E6F7G8H9I0"
        STRIPE_WEBHOOK_SECRET = "whsec_" + "571fbdda3a35ded7dd958892274875abe32cd2cefe28b8bb"
        WHATSAPP_APP_SECRET = "wa_sec_908f7a6b5c4d3e2f1a0b9c8d7e6f5a4b"

    validate_production_secrets(config=ValidMockConfig())


def test_p7_secrets_manager_caching_and_rotation(monkeypatch):
    sm = SecretsManagerService(cache_ttl_seconds=60)
    call_count = 0

    def mock_fetch(secret_id):
        nonlocal call_count
        call_count += 1
        return f"secret_v{call_count}_{secret_id}"

    monkeypatch.setattr(sm, "_fetch_from_provider", mock_fetch)

    v1 = sm.get_secret("db/password")
    assert v1 == "secret_v1_db/password"
    assert sm.get_secret("db/password") == v1
    assert call_count == 1

    v2 = sm.rotate_secret("db/password")
    assert v2 == "secret_v2_db/password"
    assert call_count == 2
