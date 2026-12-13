import os
import json
import uuid
import time
import random
import hashlib
import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Dict, Any, Optional

from apps.api.config import settings
from services.common.redis_service import get_redis_client

logger = logging.getLogger("hospitality_agent_cloud.worker")
QUEUE_KEY = "hac:task_queue"
DLQ_KEY = "hac:task_queue:dlq"
PROCESSED_SET_KEY = "hac:processed_jobs"
DEDUP_PREFIX = "hac:task_dedup:"

SOFT_TASK_TIMEOUT_SECONDS = 60.0
HARD_TASK_TIMEOUT_SECONDS = 120.0
DEFAULT_MAX_RETRIES = 5

def calculate_backoff_with_jitter(attempt: int, base: float = 0.5, max_backoff: float = 60.0) -> float:
    """Calculates exponential backoff with random full jitter to prevent thundering herd."""
    exp = min(max_backoff, base * (2 ** (attempt - 1)))
    jitter = random.uniform(0, 0.5 * exp)
    return min(max_backoff, exp + jitter)

def compute_task_content_hash(task_name: str, payload: Dict[str, Any]) -> str:
    """Computes deterministic SHA-256 hash of task name and payload for content-based deduplication."""
    serialized = json.dumps({"task_name": task_name, "payload": payload}, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

# --- ASYNC WORKER TASK DEFINITIONS ---

async def async_ingest_and_embed_document(*args, **kwargs) -> Dict[str, Any]:
    """Background task: chunks, embeds with SentenceTransformers, and indexes RAG document."""
    if len(args) >= 4:
        # (ctx, doc_id, title, content, metadata)
        doc_id = args[1]
        title = args[2]
        content = args[3]
        metadata = args[4] if len(args) > 4 else kwargs.get("metadata", {})
        org_id = metadata.get("organization_id", "")
        prop_id = metadata.get("property_id", "")
    elif len(args) == 1 and isinstance(args[0], dict):
        payload = args[0]
        doc_id = payload.get("doc_id")
        title = payload.get("title", "Untitled")
        content = payload.get("content", "")
        metadata = payload.get("metadata", {})
        org_id = payload.get("organization_id", metadata.get("organization_id", ""))
        prop_id = payload.get("property_id", metadata.get("property_id", ""))
    else:
        payload = kwargs.get("payload", kwargs)
        doc_id = payload.get("doc_id")
        title = payload.get("title", "Untitled")
        content = payload.get("content", "")
        metadata = payload.get("metadata", {})
        org_id = payload.get("organization_id", metadata.get("organization_id", ""))
        prop_id = payload.get("property_id", metadata.get("property_id", ""))

    logger.info(f"[TaskWorker] Ingesting document '{title}' (doc_id={doc_id}) for org={org_id}")
    import uuid as _uuid
    from services.rag.vector_store import RAGVectorService
    doc_id = doc_id or str(_uuid.uuid4())
    vector_store = RAGVectorService()
    added_ids = await vector_store.add_document_async(
        doc_id, title, content,
        {**metadata, "organization_id": org_id, "property_id": prop_id}
    )
    return {"status": "SUCCESS", "doc_id": doc_id, "chunk_ids": added_ids}


async def async_sync_integration(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Background task: pulls data from external REST integration with retries and audit logging."""
    source_id = payload.get("source_id")
    org_id = payload.get("organization_id")
    logger.info(f"[TaskWorker] Running integration sync for source_id={source_id} org={org_id}")

    from services.database.session import AsyncSessionLocal, set_tenant_context
    from services.database.models import IntegrationSource
    from sqlalchemy import select
    import httpx

    async with AsyncSessionLocal() as session:
        if org_id:
            await set_tenant_context(session, org_id)
        stmt = select(IntegrationSource).where(IntegrationSource.id == source_id)
        res = await session.execute(stmt)
        source = res.scalar_one_or_none()
        if not source:
            return {"status": "NOT_FOUND", "source_id": source_id}

        source.status = "SYNCING"
        await session.commit()

        # Execute pull request with 3 retries
        success = False
        error_msg = None
        for attempt in range(1, 4):
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.get(source.source_url)
                    if resp.status_code < 400:
                        success = True
                        break
                    error_msg = f"HTTP {resp.status_code}"
            except Exception as e:
                error_msg = str(e)
                await asyncio.sleep(1.0 * attempt)

        source.status = "CONNECTED" if success else "FAILED"
        source.last_synced_at = datetime.now(timezone.utc)
        source.sync_status = "SUCCESS" if success else f"ERROR: {error_msg}"
        await session.commit()

    return {"status": "SUCCESS" if success else "FAILED", "source_id": source_id}


async def async_send_notification(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Background task: dispatches email, sms, or webhook notification."""
    recipient = payload.get("recipient")
    channel = payload.get("channel", "email")
    message = payload.get("message")
    title = payload.get("title", "Notification")
    logger.info(f"[TaskWorker] Dispatching {channel} notification to '{recipient}': {title}")
    # Simulates dispatch or external provider call
    await asyncio.sleep(0.05)
    return {"status": "DISPATCHED", "recipient": recipient, "channel": channel}


async def async_rollup_usage_events(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Background task: computes periodic usage and cost rollups across organizations."""
    org_id = payload.get("organization_id")
    logger.info(f"[TaskWorker] Aggregating usage rollup for organization={org_id}")

    from services.database.session import AsyncSessionLocal, set_tenant_context
    from services.database.models import UsageEvent
    from sqlalchemy import select, func

    async with AsyncSessionLocal() as session:
        if org_id:
            await set_tenant_context(session, org_id)
        query = select(
            func.count(UsageEvent.id),
            func.sum(UsageEvent.quantity),
            func.sum(UsageEvent.estimated_cost)
        )
        if org_id:
            query = query.where(UsageEvent.organization_id == org_id)
        res = await session.execute(query)
        # An aggregate query always returns one row; the fallback only satisfies the type checker.
        cnt, total_qty, total_cost = res.first() or (0, None, None)

    return {
        "status": "COMPLETED",
        "organization_id": org_id,
        "total_events": cnt or 0,
        "total_quantity": total_qty or 0,
        "total_cost": round(total_cost or 0.0, 4)
    }


async def async_purge_retention_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Background task: purges expired conversations, messages, and voice sessions exceeding retention period."""
    days = payload.get("days", 90)
    org_id = payload.get("organization_id")
    legal_hold = payload.get("legal_hold", False)
    logger.info(f"[TaskWorker] Purging retention data older than {days} days for org={org_id} (legal_hold={legal_hold})")

    from services.database.session import AsyncSessionLocal, set_tenant_context
    from services.compliance.retention_purger import retention_purger

    async with AsyncSessionLocal() as session:
        if org_id:
            await set_tenant_context(session, org_id)
            purge_result = await retention_purger.execute_retention_purge(
                db=session,
                org_id=org_id,
                retention_days=days,
                legal_hold=legal_hold
            )
            await session.commit()
            return purge_result
        else:
            from services.database.models import Organization
            from sqlalchemy import select
            res = await session.execute(select(Organization))
            orgs = res.scalars().all()
            total_convs = 0
            total_msgs = 0
            for org in orgs:
                r = await retention_purger.execute_retention_purge(
                    db=session,
                    org_id=org.id,
                    retention_days=days,
                    legal_hold=legal_hold
                )
                total_convs += r.get("purged_conversations", 0)
                total_msgs += r.get("purged_messages", 0)
            await session.commit()
            return {"status": "completed", "total_purged_conversations": total_convs, "total_purged_messages": total_msgs}


async def async_deliver_webhook(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Background task: delivers outbound webhook event for an organization via worker."""
    org_id = payload.get("organization_id")
    event_type = payload.get("event_type")
    data = payload.get("payload_data", {})
    from services.database.session import AsyncSessionLocal, set_tenant_context
    from services.integrations.webhooks import deliver_org_webhook_event

    if not org_id or not event_type:
        # A webhook without an owner or an event type cannot be delivered; fail the job instead
        # of passing None into the delivery code.
        raise ValueError(f"webhook job is missing org_id or event_type (org_id={org_id!r}, event_type={event_type!r})")

    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        logs = await deliver_org_webhook_event(session, org_id, event_type, data)
    return {"status": "COMPLETED", "delivered_count": len(logs)}


TASK_REGISTRY = {
    "ingest_document": async_ingest_and_embed_document,
    "sync_integration": async_sync_integration,
    "send_notification": async_send_notification,
    "rollup_usage": async_rollup_usage_events,
    "purge_retention": async_purge_retention_data,
    "deliver_webhook": async_deliver_webhook,
}


QUEUE_KEY = "hac:task_queue"
DLQ_KEY = "hac:task_queue:dlq"

# In-memory DLQ store for testing / local fallback: job_id -> envelope
# Local fallback dict only used in testing when Redis is mocked out or unavailable
LOCAL_DLQ: Dict[str, Dict[str, Any]] = {}
PROCESSED_JOB_KEYS: set = set()

async def push_to_dlq(envelope: Dict[str, Any], error_reason: str):
    """Pushes a permanently failed job to the Dead-Letter Queue in Redis and fires alerts."""
    envelope["failed_at"] = datetime.now(timezone.utc).isoformat()
    envelope["error"] = error_reason
    envelope["status"] = "DEAD_LETTER"

    job_id = envelope.get("id")

    try:
        client = await get_redis_client()
        await client.lpush(DLQ_KEY, json.dumps(envelope))
        logger.error(f"[TaskWorker] Job '{job_id}' ({envelope.get('task_name')}) moved to Redis DLQ: {error_reason}")
    except Exception as e:
        if settings.is_production:
            logger.critical(f"[TaskWorker] FATAL: Failed to write to Redis DLQ in production: {e}")
            raise RuntimeError(f"DLQ storage failure in production: {e}")
        LOCAL_DLQ[str(job_id)] = envelope
        logger.error(f"[TaskWorker] Job '{job_id}' ({envelope.get('task_name')}) moved to Local DLQ fallback: {error_reason}")

    # Alerting via webhook if configured
    if settings.ALERT_WEBHOOK_URL:
        try:
            import httpx
            async with httpx.AsyncClient(timeout=2.0) as http_client:
                await http_client.post(
                    settings.ALERT_WEBHOOK_URL,
                    json={
                        "text": f"🚨 [DLQ Alert] Job '{job_id}' ({envelope.get('task_name')}) permanently failed: {error_reason}",
                        "job_id": job_id,
                        "task_name": envelope.get("task_name"),
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    }
                )
        except Exception:
            pass

async def list_dlq_jobs(limit: int = 50) -> list[Dict[str, Any]]:
    """Inspects pending dead-letter jobs from Redis."""
    try:
        client = await get_redis_client()
        raw_items = await client.lrange(DLQ_KEY, 0, limit - 1)
        if raw_items:
            return [json.loads(item) for item in raw_items]
    except Exception as e:
        if settings.is_production:
            raise RuntimeError(f"Failed to query DLQ in production: {e}")
    return list(LOCAL_DLQ.values())[:limit]

async def replay_dlq_job(job_id: str) -> Optional[Dict[str, Any]]:
    """Replays a job from the DLQ by re-enqueueing it into the primary queue."""
    target_envelope = None

    try:
        client = await get_redis_client()
        raw_items = await client.lrange(DLQ_KEY, 0, -1)
        for raw in raw_items:
            parsed = json.loads(raw)
            if parsed.get("id") == job_id:
                target_envelope = parsed
                await client.lrem(DLQ_KEY, 1, raw)
                break
    except Exception as e:
        if settings.is_production:
            raise RuntimeError(f"Failed to access DLQ in production: {e}")

    if not target_envelope and job_id in LOCAL_DLQ:
        target_envelope = LOCAL_DLQ.pop(job_id)

    if not target_envelope:
        return None

    # Reset retries and re-enqueue
    task_name = target_envelope.get("task_name")
    payload = target_envelope.get("payload", {})
    new_task_id = await enqueue_task(task_name=task_name, payload=payload, max_retries=DEFAULT_MAX_RETRIES)
    logger.info(f"[TaskWorker] Replayed dead letter job '{job_id}' as new task '{new_task_id}'.")
    return {"replayed_job_id": job_id, "new_task_id": new_task_id, "task_name": task_name}

# --- TASK ENQUEUEING ENGINE ---

async def execute_task_with_timeout(
    fn,
    payload: Dict[str, Any],
    soft_timeout: float = SOFT_TASK_TIMEOUT_SECONDS,
    hard_timeout: float = HARD_TASK_TIMEOUT_SECONDS
) -> Any:
    """Executes a worker task with soft (warning) and hard (cancellation) timeouts."""
    start_time = asyncio.get_running_loop().time()

    async def _monitor_soft():
        await asyncio.sleep(soft_timeout)
        elapsed = asyncio.get_running_loop().time() - start_time
        logger.warning(f"[TaskWorker] Task exceeded soft timeout of {soft_timeout}s (elapsed: {elapsed:.1f}s)")

    monitor_task = asyncio.create_task(_monitor_soft())
    try:
        res = await asyncio.wait_for(fn(payload), timeout=hard_timeout)
        return res
    except asyncio.TimeoutError:
        logger.error(f"[TaskWorker] Task exceeded hard timeout of {hard_timeout}s and was cancelled.")
        raise TimeoutError(f"Task exceeded hard timeout of {hard_timeout}s")
    finally:
        monitor_task.cancel()

async def enqueue_task(
    task_name: str,
    payload: Dict[str, Any],
    max_retries: int = DEFAULT_MAX_RETRIES,
    idempotency_key: Optional[str] = None
) -> str:
    """Enqueues a task with content hash / ID deduplication in Redis and exponential backoff retry configuration."""
    content_hash = compute_task_content_hash(task_name, payload)
    task_id = idempotency_key or f"task_{uuid.uuid4().hex[:12]}"
    dedup_key = f"{DEDUP_PREFIX}{idempotency_key or content_hash}"

    client = None
    try:
        client = await get_redis_client()
        existing_id = await client.get(dedup_key)
        if existing_id:
            logger.info(f"[TaskQueue] Duplicate task detected for key '{dedup_key}', returning existing task ID '{existing_id}'.")
            return existing_id

        if await client.sismember(PROCESSED_SET_KEY, task_id):
            logger.info(f"[TaskQueue] Job with ID '{task_id}' already processed, skipping.")
            return task_id

        await client.set(dedup_key, task_id, ex=86400)
    except Exception as e:
        if settings.is_production:
            raise RuntimeError(f"Failed to access Redis queue in production: {e}")
        if task_id in PROCESSED_JOB_KEYS:
            logger.info(f"[TaskQueue] Job with idempotency key '{task_id}' already processed, skipping.")
            return task_id

    task_envelope = {
        "id": task_id,
        "task_name": task_name,
        "payload": payload,
        "retries_left": max_retries,
        "max_retries": max_retries,
        "enqueued_at": datetime.now(timezone.utc).isoformat()
    }

    enqueued = False
    if client:
        try:
            await client.lpush(QUEUE_KEY, json.dumps(task_envelope))
            enqueued = True
            logger.info(f"[TaskQueue] Enqueued '{task_name}' (task_id={task_id}) into Redis queue.")
        except Exception as e:
            if settings.is_production:
                raise RuntimeError(f"Redis enqueue failed in production: {e}")

    if not enqueued:
        if settings.is_production:
            raise RuntimeError("Cannot execute background tasks in-process in production.")
        fn = TASK_REGISTRY.get(task_name)
        if fn:
            asyncio.create_task(_execute_with_retries(fn, task_name, task_envelope, max_retries))

    return task_id

async def _execute_with_retries(fn, task_name: str, envelope: Dict[str, Any], retries: int):
    payload = envelope.get("payload", {})
    job_id = envelope.get("id")
    for attempt in range(1, retries + 1):
        try:
            res = await execute_task_with_timeout(fn, payload)
            PROCESSED_JOB_KEYS.add(job_id)
            client = await get_redis_client()
            await client.sadd(PROCESSED_SET_KEY, job_id)
            return res
        except Exception as e:
            logger.warning(f"[TaskWorker] Task '{task_name}' attempt {attempt}/{retries} failed: {e}")
            if attempt < retries:
                delay = calculate_backoff_with_jitter(attempt)
                await asyncio.sleep(delay)
            else:
                await push_to_dlq(envelope, str(e))
                logger.error(f"[TaskWorker] Task '{task_name}' failed permanently after {retries} retries. Moved to DLQ.")
                logger.error(f"[TaskWorker] Task '{task_name}' failed permanently. Moved to DLQ.")


# --- STANDALONE WORKER PROCESS ---

async def run_worker():
    """Main loop for the standalone worker process."""
    logger.info("Initializing Hospitality Agent Cloud Background Task Worker...")
    import redis.asyncio as aioredis

    while True:
        try:
            client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            logger.info(f"Worker connected to Redis at {settings.REDIS_URL}. Waiting for tasks...")
            while True:
                # Blocking pop with 5s timeout
                item = await client.brpop(QUEUE_KEY, timeout=5)
                if not item:
                    continue
                _, raw_data = item
                try:
                    envelope = json.loads(raw_data)
                    job_id = envelope.get("id")
                    if job_id in PROCESSED_JOB_KEYS:
                        logger.info(f"[TaskWorker] Skipping duplicate job '{job_id}'.")
                        continue

                    task_name = envelope.get("task_name")
                    payload = envelope.get("payload", {})
                    retries_left = envelope.get("retries_left", 3)

                    fn = TASK_REGISTRY.get(task_name)
                    if not fn:
                        logger.error(f"Unknown task name '{task_name}', discarding.")
                        continue

                    try:
                        await fn(payload)
                        PROCESSED_JOB_KEYS.add(job_id)
                    except Exception as exec_err:
                        logger.warning(f"Error executing task '{task_name}': {exec_err}")
                        if retries_left > 1:
                            envelope["retries_left"] = retries_left - 1
                            await client.lpush(QUEUE_KEY, json.dumps(envelope))
                            logger.info(f"Re-enqueued '{task_name}' with {retries_left - 1} retries left.")
                        else:
                            await push_to_dlq(envelope, str(exec_err))
                except Exception as parse_err:
                    logger.error(f"Failed to process worker queue item: {parse_err}")
        except Exception as conn_err:
            logger.warning(f"Worker Redis connection lost: {conn_err}. Reconnecting in 3s...")
            await asyncio.sleep(3.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_worker())
