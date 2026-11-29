import inspect
import pytest
from apps.api.config import settings
from services.billing import metering as metering_mod
from services.tasks.worker import TASK_REGISTRY
from services.integrations.webhooks import enqueue_org_webhook_event


def test_item7_f2_metering_no_for_update_and_logger_defined():
    assert hasattr(metering_mod, "logger")
    src = inspect.getsource(metering_mod.UsageMeteringService.check_billing_quota)
    assert "with_for_update" not in src


def test_item7_f3_exact_tool_matching_and_model_registry():
    from services.agent_runtime import engine as engine_mod
    src = inspect.getsource(engine_mod)
    assert "MODEL_REGISTRY" in src
    assert 'any(t in s["function"]["name"]' not in src


def test_item7_f5_no_example_com_fake_success():
    from apps.api.routers import integrations as int_mod
    src = inspect.getsource(int_mod)
    assert 'if "example.com"' not in src


def test_item7_f6_worker_registry_includes_ingestion_webhook_retention():
    assert "ingest_document" in TASK_REGISTRY
    assert "deliver_webhook" in TASK_REGISTRY
    assert "purge_retention" in TASK_REGISTRY
    assert callable(enqueue_org_webhook_event)


def test_item7_p1_no_localhost_defaults_in_prod(monkeypatch):
    with open("apps/web/public/widget.js", "r", encoding="utf-8") as f:
        widget_src = f.read()
    assert "http://localhost:8000" not in widget_src

    from apps.api.routers import auth as auth_mod
    auth_src = inspect.getsource(auth_mod.forgot_password)
    assert "http://localhost" not in auth_src

    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+asyncpg://app_user:pw@db.prod:5432/hac")
    monkeypatch.setattr(settings, "REDIS_URL", "rediss://:pw@redis.prod:6379/0")
    monkeypatch.setattr(settings, "EMAIL_SERVICE_PROVIDER", "ses")
    monkeypatch.setattr(settings, "WHATSAPP_APP_SECRET", "prod_wa_app_secret_value_123")
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "prod_wa_verify_token_123")
    monkeypatch.setattr(settings, "WHATSAPP_API_KEY", "prod_wa_api_key_value_123")
    monkeypatch.setattr(settings, "CORS_ORIGINS", ["https://app.hospitality.com"])
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "http://localhost:3000")

    with pytest.raises(ValueError) as exc:
        settings.validate_production_secrets()
    assert "FRONTEND_BASE_URL" in str(exc.value)
