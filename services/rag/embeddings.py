import os
import math
import asyncio
import logging
import threading
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

logger = logging.getLogger("hospitality_agent_cloud.rag.embeddings")

# Must match the document_chunks.embedding column (Vector(384) in models.py and the migrations).
# Every provider MUST emit vectors of exactly this size, otherwise inserts fail on Postgres.
# Changing it requires a migration of the column and a full re-index.
EMBEDDING_DIMENSION = 384


def _is_production() -> bool:
    return os.getenv("ENVIRONMENT", "").lower() in ("production", "prod")


class BaseEmbeddingProvider(ABC):
    """Abstract Base Class for swappable vector embedding providers."""
    model_name: str = "unknown"
    dimension: int = EMBEDDING_DIMENSION

    @abstractmethod
    def embed_text(self, text: str) -> List[float]:
        """Embeds a single text string into a float vector."""

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embeds a batch of text strings into float vectors."""
        return [self.embed_text(t) for t in texts]

    async def embed_text_async(self, text: str) -> List[float]:
        """Asynchronously embeds text without blocking the event loop."""
        return await asyncio.to_thread(self.embed_text, text)

    async def embed_documents_async(self, texts: List[str]) -> List[List[float]]:
        """Asynchronously embeds documents without blocking the event loop."""
        if not texts:
            return []
        return await asyncio.to_thread(self.embed_documents, texts)


class LocalHashedEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic stem/ngram vector generator for offline and test environments only."""
    def __init__(self, dimension: int = EMBEDDING_DIMENSION):
        if _is_production():
            raise RuntimeError("Local hashed embeddings cannot be used in production. A real embedding provider (OpenAI or SentenceTransformers) is required.")
        self.dimension = dimension
        self.model_name = f"local-hashed-embedding-{dimension}"

    def embed_text(self, text: str) -> List[float]:
        if _is_production():
            raise RuntimeError("In production, deterministic hashed provider is strictly prohibited.")
        clean_text = (text or "").lower()
        for char in [".", "?", ",", "!", ":", ";", "(", ")", "-", "_"]:
            clean_text = clean_text.replace(char, " ")
        words = [w for w in clean_text.split() if len(w) > 1] or [clean_text]

        vector = [0.0] * self.dimension
        for word in words:
            # 4-character stem gives basic overlap (e.g. swim / swimming)
            stem = word[:4]
            hash_val = sum(ord(c) * (idx + 1) for idx, c in enumerate(stem))
            for i in range(self.dimension):
                vector[i] += math.sin(hash_val * (i + 1))

        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]


class SentenceTransformersEmbeddingProvider(BaseEmbeddingProvider):
    """Local dense embeddings with sentence-transformers (all-MiniLM-L6-v2, 384-dim).
    The model is loaded once per process and shared (see get_embedding_provider)."""
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model_name = model_name
        self.dimension = 384
        self._model = None
        self._fallback: Optional[LocalHashedEmbeddingProvider] = None
        self._lock = threading.Lock()

    def _load_model(self):
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            try:
                from sentence_transformers import SentenceTransformer
                self._model = SentenceTransformer(self.model_name)
                logger.info("[Embeddings] Loaded sentence-transformers model '%s'", self.model_name)
            except Exception as e:
                if _is_production():
                    raise RuntimeError(f"Failed to load SentenceTransformers model in production: {e}")
                logger.warning("[Embeddings] Could not load sentence-transformers model (%s). Using LocalHashedEmbeddings (dev only).", e)
                self._model = False
                self._fallback = LocalHashedEmbeddingProvider(dimension=self.dimension)

    def embed_text(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        self._load_model()
        if self._model:
            return [v.tolist() for v in self._model.encode(list(texts), convert_to_numpy=True)]
        if _is_production():
            raise RuntimeError("In production, sentence-transformers model is required. Fallback provider is forbidden.")
        return [self._fallback.embed_text(t) for t in texts]


class OpenAIEmbeddingProvider(BaseEmbeddingProvider):
    """OpenAI text-embedding-3 provider. Requests vectors truncated to EMBEDDING_DIMENSION
    (text-embedding-3 supports the `dimensions` parameter) so they fit the pgvector column."""
    def __init__(self, model: str = "text-embedding-3-small", api_key: Optional[str] = None, dimension: int = EMBEDDING_DIMENSION):
        self.model = model
        self.model_name = f"{model}@{dimension}"
        self.dimension = dimension
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self._client = None
        self._fallback: Optional[LocalHashedEmbeddingProvider] = None

    def _has_real_key(self) -> bool:
        return bool(self.api_key) and not self.api_key.startswith(("sk-placeholder", "sk-dummy"))

    def _get_client(self):
        if self._client is None:
            import openai
            self._client = openai.OpenAI(api_key=self.api_key)
        return self._client

    def _dev_fallback(self, texts: List[str]) -> List[List[float]]:
        if self._fallback is None:
            self._fallback = LocalHashedEmbeddingProvider(dimension=self.dimension)
        return [self._fallback.embed_text(t) for t in texts]

    def embed_text(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not self._has_real_key():
            if _is_production():
                raise RuntimeError("In production, valid OPENAI_API_KEY is required. Dummy fallback is forbidden.")
            return self._dev_fallback(texts)
        try:
            response = self._get_client().embeddings.create(
                input=[t or " " for t in texts], model=self.model, dimensions=self.dimension
            )
            return [d.embedding for d in sorted(response.data, key=lambda d: d.index)]
        except Exception as e:
            if _is_production():
                raise RuntimeError(f"OpenAI embedding API call failed in production: {e}")
            logger.warning("[Embeddings] OpenAI API call failed (%s). Using LocalHashedEmbeddings (dev only).", e)
            return self._dev_fallback(texts)


_PROVIDER_CACHE: Dict[str, BaseEmbeddingProvider] = {}
_PROVIDER_CACHE_LOCK = threading.Lock()


def get_embedding_provider(provider_name: Optional[str] = None) -> BaseEmbeddingProvider:
    """Returns the process-wide shared embedding provider (models are loaded once, not per request).
    In production a real provider (OpenAI or SentenceTransformers) is mandatory."""
    is_prod = _is_production()
    selected = (provider_name or os.getenv("EMBEDDING_PROVIDER", "sentence_transformers" if is_prod else "local_hashed")).lower()

    if selected in ("openai", "openai_embeddings"):
        key = "openai"
    elif selected in ("sentence_transformers", "sentence-transformers"):
        key = "sentence_transformers"
    else:
        if is_prod:
            raise RuntimeError("In production, a real embedding provider (OpenAI or SentenceTransformers) is required. Fallback embeddings are prohibited.")
        key = "local_hashed"

    cache_key = f"{key}:{is_prod}"
    provider = _PROVIDER_CACHE.get(cache_key)
    if provider is not None:
        return provider
    with _PROVIDER_CACHE_LOCK:
        provider = _PROVIDER_CACHE.get(cache_key)
        if provider is None:
            if key == "openai":
                provider = OpenAIEmbeddingProvider()
            elif key == "sentence_transformers":
                provider = SentenceTransformersEmbeddingProvider()
            else:
                provider = LocalHashedEmbeddingProvider()
            _PROVIDER_CACHE[cache_key] = provider
    return provider
