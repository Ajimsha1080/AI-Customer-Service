import pytest
from httpx import AsyncClient, ASGITransport
from apps.api.main import app
from services.rag.storage import get_storage_provider, LocalStorageProvider
from services.tasks.worker import async_ingest_and_embed_document

from apps.api.config import settings

@pytest.mark.asyncio
async def test_whatsapp_webhook_verification(monkeypatch):
    monkeypatch.setattr(settings, "WHATSAPP_VERIFY_TOKEN", "hospitality_whatsapp_verify_token")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        res = await client.get("/api/v1/integrations/whatsapp/webhook?hub.mode=subscribe&hub.challenge=123456&hub.verify_token=hospitality_whatsapp_verify_token")
        assert res.status_code == 200
        assert res.json() == 123456

@pytest.mark.asyncio
async def test_storage_provider_resolution():
    provider = get_storage_provider()
    assert provider is not None
    res = provider.save_file("test_doc.pdf", b"pdf content", "application/pdf")
    assert res["file_key"] == "test_doc.pdf"
    assert provider.delete_file("test_doc.pdf") is True

@pytest.mark.asyncio
async def test_background_worker_task():
    res = await async_ingest_and_embed_document({}, "doc_task_01", "Test Doc", "Sample text", {"organization_id": "org_azure_group", "property_id": "prop_azure_palm_resort"})
    assert res["status"] == "SUCCESS"
    assert res["doc_id"] == "doc_task_01"


@pytest.mark.asyncio
async def test_background_ingest_is_idempotent_on_retry():
    """A retried ingestion job must replace the document's chunks, not duplicate them."""
    from sqlalchemy import select, func
    from services.database.session import AsyncSessionLocal, set_tenant_context
    from services.database.models import DocumentChunk
    meta = {"organization_id": "org_azure_group", "property_id": "prop_azure_palm_resort"}
    for _ in range(3):
        await async_ingest_and_embed_document({}, "doc_idem_retry", "Retry Doc", "Checkout is at 11 AM.", meta)
    async with AsyncSessionLocal() as db:
        await set_tenant_context(db, "org_azure_group")
        n = (await db.execute(select(func.count()).select_from(DocumentChunk).where(DocumentChunk.document_id == "doc_idem_retry"))).scalar()
    assert n == 1
