import hashlib
import json
import time
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Callable, Awaitable
from apps.api.config import settings
from services.resilience.circuit_breaker import get_circuit_breaker

logger = logging.getLogger("hospitality_agent_cloud.ai.resilience_router")

_SPEND_KEY_TTL_SECONDS = 40 * 24 * 3600  # monthly spend buckets expire after ~40 days


class SpendCapExceededError(Exception):
    pass


def _redis():
    """Shared Redis client (real Redis; FakeRedis in dev/test). None if unavailable."""
    try:
        from services.common.redis_service import get_redis_client_sync
        return get_redis_client_sync()
    except Exception as e:
        logger.error("[LLMRouter] Redis unavailable for spend/cache state: %s", e)
        return None


class LLMResilienceRouter:
    """
    Enterprise LLM Resilience Router:
    1. Primary -> Secondary provider failover with circuit breakers.
    2. Per-tenant monthly spend caps, stored in Redis so they hold across workers and restarts.
    3. Prompt/response caching in Redis (tenant-scoped keys, TTL-bounded).
    4. Deterministic degraded mode that never invents facts or writes data.
    """
    def __init__(self):
        llm_call_timeout = float(getattr(settings, "LLM_TIMEOUT_SECONDS", 15.0)) + 5.0
        self.primary_breaker = get_circuit_breaker("llm_primary", failure_threshold=3, recovery_timeout=30.0, call_timeout=llm_call_timeout)
        self.secondary_breaker = get_circuit_breaker("llm_secondary", failure_threshold=3, recovery_timeout=30.0, call_timeout=llm_call_timeout)
        # Process-local fallbacks used only if Redis is unreachable (dev/test).
        self._cache: Dict[str, tuple] = {}
        self._tenant_spend: Dict[str, float] = {}
        self._tenant_spend_caps: Dict[str, float] = {}

    # ---- keys -------------------------------------------------------------
    @staticmethod
    def _period() -> str:
        return datetime.now(timezone.utc).strftime("%Y%m")

    def _spend_key(self, org_id: str) -> str:
        return f"hac:llm_spend:{org_id}:{self._period()}"

    @staticmethod
    def _cap_key(org_id: str) -> str:
        return f"hac:llm_spend_cap:{org_id}"

    # ---- spend caps --------------------------------------------------------
    def set_spend_cap(self, org_id: str, cap_usd: float):
        self._tenant_spend_caps[org_id] = cap_usd
        r = _redis()
        if r is not None:
            try:
                r.set(self._cap_key(org_id), str(cap_usd))
            except Exception as e:
                logger.error("[LLMRouter] Failed to persist spend cap for %s: %s", org_id, e)

    def get_spend_cap(self, org_id: str) -> float:
        r = _redis()
        if r is not None:
            try:
                val = r.get(self._cap_key(org_id))
                if val is not None:
                    return float(val)
            except Exception as e:
                logger.error("[LLMRouter] Failed to read spend cap for %s: %s", org_id, e)
        return self._tenant_spend_caps.get(org_id, float("inf"))

    def record_spend(self, org_id: str, amount_usd: float):
        if not org_id or amount_usd <= 0:
            return
        r = _redis()
        if r is not None:
            try:
                key = self._spend_key(org_id)
                r.incrbyfloat(key, float(amount_usd))
                r.expire(key, _SPEND_KEY_TTL_SECONDS)
                return
            except Exception as e:
                logger.error("[LLMRouter] Failed to record spend in Redis for %s: %s", org_id, e)
        self._tenant_spend[org_id] = self._tenant_spend.get(org_id, 0.0) + amount_usd

    def get_spend(self, org_id: str) -> float:
        r = _redis()
        if r is not None:
            try:
                val = r.get(self._spend_key(org_id))
                return float(val) if val is not None else 0.0
            except Exception as e:
                logger.error("[LLMRouter] Failed to read spend for %s: %s", org_id, e)
        return self._tenant_spend.get(org_id, 0.0)

    def is_over_cap(self, org_id: str, additional_usd: float = 0.0) -> bool:
        cap = self.get_spend_cap(org_id)
        if cap == float("inf"):
            return False
        current = self.get_spend(org_id)
        return current + additional_usd > cap if additional_usd > 0 else current >= cap

    # ---- cache ------------------------------------------------------------
    def _get_cache_key(self, org_id: str, prompt: str) -> str:
        h = hashlib.sha256(f"{org_id}:{prompt.strip()}".encode("utf-8")).hexdigest()
        return f"hac:llm_cache:{h}"

    def check_cache(self, org_id: str, prompt: str) -> Optional[str]:
        key = self._get_cache_key(org_id, prompt)
        r = _redis()
        if r is not None:
            try:
                val = r.get(key)
                if val is not None:
                    logger.info("[LLMRouter] Prompt cache HIT for tenant '%s'", org_id)
                    return json.loads(val)["response"]
                return None
            except Exception as e:
                logger.error("[LLMRouter] Cache read failed: %s", e)
        entry = self._cache.get(key)
        if entry:
            resp, exp = entry
            if time.time() < exp:
                return resp
            self._cache.pop(key, None)
        return None

    def store_cache(self, org_id: str, prompt: str, response: str, ttl_seconds: float = 300.0):
        key = self._get_cache_key(org_id, prompt)
        r = _redis()
        if r is not None:
            try:
                r.set(key, json.dumps({"response": response}), ex=int(ttl_seconds))
                return
            except Exception as e:
                logger.error("[LLMRouter] Cache write failed: %s", e)
        if len(self._cache) > 1000:
            self._cache.clear()
        self._cache[key] = (response, time.time() + ttl_seconds)

    # ---- degraded mode ----------------------------------------------------
    def get_degraded_response(self, prompt: str, reason: str = "HIGH_SYSTEM_LOAD") -> Dict[str, Any]:
        """
        Deterministic degraded fallback.
        Strict invariant: NEVER invents availability, prices, or room numbers.
        NEVER takes mutating action.
        """
        logger.warning("[LLMRouter] Falling back to deterministic degraded mode. Reason: %s", reason)
        return {
            "content": (
                "Our AI concierge is currently operating in low-capacity maintenance mode. "
                "For immediate booking questions, room amenities, or urgent assistance, "
                "please contact our front desk team directly."
            ),
            "provider": "deterministic_degraded_fallback",
            "is_degraded": True,
            "degraded_reason": reason,
            "tool_calls": []
        }

    async def generate_response(
        self,
        org_id: str,
        prompt: str,
        primary_callable: Optional[Callable[[], Awaitable[str]]] = None,
        secondary_callable: Optional[Callable[[], Awaitable[str]]] = None,
        estimated_cost_usd: float = 0.002
    ) -> Dict[str, Any]:
        # 1. Enforce per-tenant spend caps
        if self.is_over_cap(org_id, estimated_cost_usd):
            logger.warning("[LLMRouter] Spend cap exceeded for tenant '%s'", org_id)
            return self.get_degraded_response(prompt, reason="TENANT_SPEND_CAP_EXCEEDED")

        # 2. Check prompt cache
        cached = self.check_cache(org_id, prompt)
        if cached:
            return {"content": cached, "provider": "cache", "is_cached": True, "is_degraded": False}

        # 3. Primary provider, then 4. secondary provider
        for name, fn, breaker in (
            ("primary", primary_callable, self.primary_breaker),
            ("secondary", secondary_callable, self.secondary_breaker),
        ):
            if not fn:
                continue
            try:
                res = await breaker.call(fn)
                self.record_spend(org_id, estimated_cost_usd)
                self.store_cache(org_id, prompt, res)
                return {"content": res, "provider": name, "is_cached": False, "is_degraded": False}
            except Exception as e:
                logger.warning("[LLMRouter] %s provider failed: %s", name.capitalize(), e)

        # 5. Outage across both providers: Degraded Mode
        return self.get_degraded_response(prompt, reason="ALL_PROVIDERS_DOWN")


llm_router = LLMResilienceRouter()
