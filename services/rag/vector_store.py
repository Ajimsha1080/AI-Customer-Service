import os
import uuid
import math
import re
import logging
import unicodedata
from collections import Counter
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy import select, delete, or_, func, literal_column
from sqlalchemy.ext.asyncio import AsyncSession
from services.database.session import AsyncSessionLocal, set_tenant_context
from services.database.models import Document, DocumentChunk
from services.rag.embeddings import BaseEmbeddingProvider, get_embedding_provider

logger = logging.getLogger("hospitality_agent_cloud.rag.vector_store")

# Upper bound on chunks loaded into memory for BM25 keyword scoring per query.
BM25_MAX_CANDIDATE_CHUNKS = int(os.getenv("RAG_BM25_MAX_CHUNKS", "5000"))

# ~180 words stays inside the embedding model's input window (longer chunks are silently
# truncated by the model, so their tail would never be searchable).
DEFAULT_CHUNK_SIZE = int(os.getenv("RAG_CHUNK_WORDS", "180"))
DEFAULT_CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP_WORDS", "30"))


def _is_production() -> bool:
    return os.getenv("ENVIRONMENT", "").lower() in ("production", "prod")


def chunk_words(text: str, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_CHUNK_OVERLAP) -> List[str]:
    """Splits text into overlapping word windows. Never emits a trailing chunk that is fully
    contained in the previous one."""
    words = re.sub(r"\s+", " ", text or "").strip().split()
    if not words:
        return []
    step = max(1, chunk_size - overlap)
    chunks = []
    i = 0
    while True:
        chunks.append(" ".join(words[i:i + chunk_size]))
        if i + chunk_size >= len(words):
            break
        i += step
    return chunks


# "english" stems English words (refunds -> refund) and drops English stopwords;
# words in other scripts (Hindi, Arabic, ...) pass through unchanged.
FTS_CONFIG = "english"
# A SQL constant (not a bind parameter) so the planner matches the GIN expression index.
_FTS_REGCONFIG: Any = literal_column(f"'{FTS_CONFIG}'::regconfig")
_FTS_MAX_TERMS = 32


def _fts_tokens(text: str) -> List[str]:
    """Split into word tokens keeping letters, combining marks and digits together,
    so Indic words (e.g. Devanagari vowel signs) are not broken apart."""
    tokens, cur = [], []
    for ch in text:
        if unicodedata.category(ch)[0] in ("L", "M", "N"):
            cur.append(ch)
        elif cur:
            tokens.append("".join(cur))
            cur = []
    if cur:
        tokens.append("".join(cur))
    return tokens


def _light_stem(token: str) -> str:
    """Minimal English plural folding for the in-memory BM25 fallback (mirrors the
    effect of Postgres' english stemmer on the most common case)."""
    if token.isascii() and len(token) > 3:
        if token.endswith("ies") and len(token) > 4:
            return token[:-3] + "y"
        if token.endswith("es") and token[-3:-2] in ("s", "x", "z") or token.endswith(("ches", "shes")):
            return token[:-2]
        if token.endswith("s") and not token.endswith(("ss", "us", "is")):
            return token[:-1]
    return token


def build_fts_or_query(query: str) -> str:
    """Turn a natural-language question into an OR'ed tsquery string.

    plainto_tsquery ANDs every word, which misses most chunks for conversational
    questions; ranking (ts_rank_cd) already favours chunks matching more terms.
    Tokens are reduced to word characters, so the output is always valid tsquery syntax."""
    seen: List[str] = []
    for tok in _fts_tokens((query or "").lower()):
        if len(tok) < 2 or tok in seen:
            continue
        seen.append(tok)
        if len(seen) >= _FTS_MAX_TERMS:
            break
    return " | ".join(seen)


def compute_bm25_scores(query: str, corpus: List[Dict[str, Any]], k1: float = 1.5, b: float = 0.75) -> List[Dict[str, Any]]:
    """Computes BM25 ranking scores over a corpus of document chunks."""
    if not corpus or not query:
        return []

    def tokenize(text: str) -> List[str]:
        return [_light_stem(t) for t in _fts_tokens(text.lower())]

    query_tokens = tokenize(query)
    if not query_tokens:
        return []

    doc_tokens = [tokenize(doc.get("content", "")) for doc in corpus]
    doc_lens = [len(tokens) for tokens in doc_tokens]
    n_docs = len(corpus)
    avgdl = sum(doc_lens) / (n_docs or 1)

    df: Counter[str] = Counter()
    for tokens in doc_tokens:
        unique_tokens = set(tokens)
        for qt in set(query_tokens):
            if qt in unique_tokens:
                df[qt] += 1

    results = []
    for doc, tokens, doc_len in zip(corpus, doc_tokens, doc_lens):
        tf = Counter(tokens)
        score = 0.0
        for qt in query_tokens:
            if qt not in tf:
                continue
            doc_freq = df[qt]
            idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
            term_tf = tf[qt]
            denom = term_tf + k1 * (1.0 - b + b * (doc_len / (avgdl or 1.0)))
            score += idf * (term_tf * (k1 + 1.0) / (denom or 1.0))

        if score > 0:
            doc_res = doc.copy()
            doc_res["bm25_score"] = round(score, 4)
            doc_res["score"] = round(score, 4)
            results.append(doc_res)

    results.sort(key=lambda x: x["score"], reverse=True)
    return results


def reciprocal_rank_fusion(
    vector_results: List[Dict[str, Any]],
    bm25_results: List[Dict[str, Any]],
    k: int = 60
) -> List[Dict[str, Any]]:
    """Fuses dense vector rankings and BM25 keyword rankings using RRF."""
    rrf_scores: Dict[str, float] = {}
    item_map: Dict[str, Dict[str, Any]] = {}

    for rank, item in enumerate(vector_results, start=1):
        doc_id = item["id"]
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank))
        item_map[doc_id] = item

    for rank, item in enumerate(bm25_results, start=1):
        doc_id = item["id"]
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank))
        if doc_id not in item_map:
            item_map[doc_id] = item

    sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    fused = []
    for doc_id in sorted_ids:
        entry = item_map[doc_id].copy()
        entry["rrf_score"] = round(rrf_scores[doc_id], 6)
        entry["score"] = round(rrf_scores[doc_id], 6)
        fused.append(entry)
    return fused


class VectorStoreInterface(ABC):
    @abstractmethod
    async def add_documents(self, documents: List[Dict[str, Any]], organization_id: str, property_id: str, agent_id: Optional[str] = None) -> List[str]:
        pass

    @abstractmethod
    async def delete_document(self, document_id: str, organization_id: str, property_id: str) -> bool:
        pass

    @abstractmethod
    async def similarity_search(self, query: str, organization_id: str, property_id: str, agent_id: Optional[str] = None, top_k: int = 5) -> List[Dict[str, Any]]:
        pass


def cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """Computes cosine similarity score between two float vectors."""
    if not vec1 or not vec2 or len(vec1) != len(vec2):
        return 0.0
    dot_product = sum(a * b for a, b in zip(vec1, vec2))
    norm_a = math.sqrt(sum(a * a for a in vec1)) or 1.0
    norm_b = math.sqrt(sum(b * b for b in vec2)) or 1.0
    return dot_product / (norm_a * norm_b)


def _is_postgres_session(session: AsyncSession) -> bool:
    bind = getattr(session, "bind", None)
    dialect = getattr(bind, "dialect", None)
    return getattr(dialect, "name", "") == "postgresql"


class PostgresPgVectorStore(VectorStoreInterface):
    """Database-backed vector store: documents + chunks with embeddings, scoped by
    organization, property and (optionally) agent."""
    def __init__(self, db_session: Optional[AsyncSession] = None, embedder: Optional[BaseEmbeddingProvider] = None):
        self.db_session = db_session
        self.embedder = embedder or get_embedding_provider()

    @property
    def _model_name(self) -> str:
        return getattr(self.embedder, "model_name", "unknown")

    async def _get_session(self, organization_id: Optional[str] = None) -> Tuple[AsyncSession, bool]:
        if self.db_session:
            if organization_id:
                await set_tenant_context(self.db_session, organization_id)
            return self.db_session, False
        session = AsyncSessionLocal()
        if organization_id:
            await set_tenant_context(session, organization_id)
        return session, True

    def _scope_filters(self, stmt, organization_id: str, property_id: str, agent_id: Optional[str]):
        stmt = stmt.where(
            Document.organization_id == organization_id,
            Document.property_id == property_id,
        )
        if agent_id:
            stmt = stmt.where(or_(Document.agent_id == agent_id, Document.agent_id.is_(None)))
        return stmt

    def _model_filter(self, stmt):
        return stmt.where(or_(DocumentChunk.model == self._model_name, DocumentChunk.model.is_(None)))

    async def _write_chunks(
        self,
        session: AsyncSession,
        documents: List[Dict[str, Any]],
        embeddings: List[List[float]],
        organization_id: str,
        property_id: str,
        agent_id: Optional[str],
    ) -> List[str]:
        """Writes chunk rows (and parent Document rows when missing) inside the caller's transaction."""
        embedder_model = self._model_name
        embedder_dim = getattr(self.embedder, "dimension", 384)
        added_ids: List[str] = []
        # Chunks without an explicit parent in the same call are grouped per title into one new Document.
        call_docs_by_title: Dict[str, Document] = {}

        for doc, embedding in zip(documents, embeddings):
            content = doc.get("content", "")
            chunk_id = doc.get("id") or str(uuid.uuid4())
            metadata = doc.get("metadata", {}) or {}
            title = metadata.get("title") or doc.get("title") or "Untitled Document"
            document_type = metadata.get("document_type", "txt")
            parent_doc_id = doc.get("parent_doc_id") or doc.get("document_id")

            db_doc = None
            if parent_doc_id:
                res = await session.execute(
                    select(Document).where(Document.id == parent_doc_id, Document.organization_id == organization_id)
                )
                db_doc = res.scalar_one_or_none()
                if db_doc is None:
                    # Refuse to attach chunks to a document id owned by another tenant.
                    res_any = await session.execute(select(Document.id).where(Document.id == parent_doc_id))
                    if res_any.scalar_one_or_none() is not None:
                        raise PermissionError(f"Document '{parent_doc_id}' does not belong to organization '{organization_id}'.")
            else:
                db_doc = call_docs_by_title.get(title)

            if db_doc is None:
                db_doc = Document(
                    id=parent_doc_id or str(uuid.uuid4()),
                    organization_id=organization_id,
                    property_id=property_id,
                    agent_id=agent_id,
                    title=title,
                    document_type=document_type,
                    source_url=metadata.get("source_url") or None,
                    content_raw=content,
                    content=content,
                    status="INDEXED"
                )
                session.add(db_doc)
                await session.flush()
                if not parent_doc_id:
                    call_docs_by_title[title] = db_doc
            else:
                db_doc.status = "INDEXED"
                db_doc.error_message = None

            # Replace an existing chunk with the same id, only within this tenant's document.
            res_existing = await session.execute(
                select(DocumentChunk).join(Document, DocumentChunk.document_id == Document.id).where(
                    DocumentChunk.id == chunk_id, Document.organization_id == organization_id
                )
            )
            existing_chunk = res_existing.scalar_one_or_none()
            if existing_chunk:
                await session.delete(existing_chunk)
                await session.flush()

            chunk = DocumentChunk(
                id=chunk_id,
                document_id=db_doc.id,
                content=content,
                embedding_json=embedding,
                model=embedder_model,
                dimension=embedder_dim,
                metadata_json={
                    **metadata,
                    "title": title,
                    "document_type": document_type,
                    "organization_id": organization_id,
                    "property_id": property_id,
                    "agent_id": agent_id,
                }
            )
            if _is_postgres_session(session):
                chunk.embedding = embedding
            session.add(chunk)
            added_ids.append(chunk_id)
        return added_ids

    async def add_documents(self, documents: List[Dict[str, Any]], organization_id: str, property_id: str, agent_id: Optional[str] = None, replace_document_id: Optional[str] = None) -> List[str]:
        if not documents:
            return []
        # Embed everything first (batched) so a provider failure never leaves partial DB state.
        embeddings = await self.embedder.embed_documents_async([d.get("content", "") for d in documents])
        session, is_local_session = await self._get_session(organization_id)
        try:
            if replace_document_id:
                # Re-ingesting a whole document (e.g. a retried worker job) replaces its chunks
                # instead of appending duplicates that would crowd out other documents in search.
                owned = await session.execute(
                    select(Document.id).where(Document.id == replace_document_id, Document.organization_id == organization_id)
                )
                if owned.scalar_one_or_none() is not None:
                    await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == replace_document_id))
                    await session.flush()
            added_ids = await self._write_chunks(session, documents, embeddings, organization_id, property_id, agent_id)
            await session.commit()
            return added_ids
        except Exception:
            await session.rollback()
            raise
        finally:
            if is_local_session:
                await session.close()

    async def delete_document(self, document_id: str, organization_id: str, property_id: str) -> bool:
        """Deletes a document by id. A title is accepted only when it identifies exactly one document."""
        session, is_local_session = await self._get_session(organization_id)
        try:
            base = select(Document).where(
                Document.organization_id == organization_id,
                Document.property_id == property_id,
            )
            res = await session.execute(base.where(Document.id == document_id))
            target_docs = list(res.scalars().all())
            if not target_docs:
                res_title = await session.execute(base.where(Document.title == document_id))
                by_title = list(res_title.scalars().all())
                if len(by_title) > 1:
                    logger.warning("[RAG] Refusing title-based delete: %d documents share the title for org=%s", len(by_title), organization_id)
                    return False
                target_docs = by_title

            if not target_docs:
                return False

            for target in target_docs:
                await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == target.id))
                await session.delete(target)

            await session.commit()
            return True
        except Exception as e:
            logger.error("[RAG] delete_document failed for org=%s: %s", organization_id, e)
            await session.rollback()
            return False
        finally:
            if is_local_session:
                await session.close()

    async def similarity_search(self, query: str, organization_id: str, property_id: str, agent_id: Optional[str] = None, top_k: int = 5) -> List[Dict[str, Any]]:
        if not query or not query.strip() or not organization_id:
            return []
        embed_query = getattr(self.embedder, "embed_query_async", None) or self.embedder.embed_text_async
        query_vec = await embed_query(query)
        session, is_local_session = await self._get_session(organization_id)
        try:
            if _is_postgres_session(session):
                try:
                    distance = DocumentChunk.embedding.cosine_distance(query_vec)
                    stmt_pg = select(DocumentChunk, distance.label("distance")).join(
                        Document, DocumentChunk.document_id == Document.id
                    ).where(DocumentChunk.embedding.isnot(None))
                    stmt_pg = self._model_filter(self._scope_filters(stmt_pg, organization_id, property_id, agent_id))
                    stmt_pg = stmt_pg.order_by(distance).limit(top_k)
                    # Savepoint: a failed pgvector query must not abort the caller's transaction.
                    async with session.begin_nested():
                        rows = (await session.execute(stmt_pg)).all()
                    return [
                        {
                            "id": c.id,
                            "content": c.content,
                            "score": round(1.0 - float(dist), 4),
                            "metadata": c.metadata_json or {}
                        }
                        for c, dist in rows
                    ]
                except Exception as e:
                    if _is_production():
                        raise RuntimeError(f"CRITICAL: pgvector cosine search failed in production: {e}. Python-cosine fallback is forbidden in production.")
                    logger.warning("[RAG] pgvector search failed (%s); using Python cosine fallback (dev only).", e)

            # Python cosine fallback over stored embedding_json (SQLite / dev only)
            stmt = select(DocumentChunk).join(Document, DocumentChunk.document_id == Document.id)
            stmt = self._model_filter(self._scope_filters(stmt, organization_id, property_id, agent_id))
            chunks = (await session.execute(stmt)).scalars().all()

            results = []
            for chunk in chunks:
                vec = chunk.embedding_json
                if not vec or len(vec) != len(query_vec):
                    continue
                results.append({
                    "id": chunk.id,
                    "content": chunk.content,
                    "score": round(cosine_similarity(query_vec, vec), 4),
                    "metadata": chunk.metadata_json or {}
                })

            results.sort(key=lambda x: x["score"], reverse=True)
            return results[:top_k]
        finally:
            if is_local_session:
                await session.close()


class RAGVectorService(PostgresPgVectorStore):
    """RAG service: chunking, embedding, storage, hybrid BM25 + vector search with RRF, and re-indexing."""

    def _build_chunk_docs(self, doc_id: str, title: str, content: str, metadata: dict) -> List[Dict[str, Any]]:
        doc_type = metadata.get("document_type", "txt")
        chunks = chunk_words(content) or [content or ""]
        return [
            {
                "id": str(uuid.uuid4()),
                "parent_doc_id": doc_id,
                "title": title,
                "content": chunk_str,
                "metadata": {
                    **metadata,
                    "title": title,
                    "chunk_index": idx,
                    "total_chunks": len(chunks),
                    "document_type": doc_type
                }
            }
            for idx, chunk_str in enumerate(chunks)
        ]

    async def add_document_async(self, doc_id: str, title: str, content: str, metadata: dict) -> List[str]:
        docs_to_add = self._build_chunk_docs(doc_id, title, content, metadata)
        return await self.add_documents(
            docs_to_add,
            organization_id=metadata.get("organization_id", ""),
            property_id=metadata.get("property_id", ""),
            agent_id=metadata.get("agent_id"),
            replace_document_id=doc_id,
        )

    async def bm25_search_async(self, query: str, organization_id: str, property_id: str, top_k: int = 5, agent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """BM25 keyword search over chunks scoped by organization, property and agent."""
        if not query or not query.strip() or not organization_id:
            return []
        session, is_local = await self._get_session(organization_id)
        try:
            if _is_postgres_session(session):
                ts_query_text = build_fts_or_query(query)
                if not ts_query_text:
                    return []
                try:
                    # Indexed full-text search over every chunk (GIN index, migration l8b9c0d1e2f3);
                    # no candidate cap, so large tenants keep full keyword recall.
                    tsv = func.to_tsvector(_FTS_REGCONFIG, DocumentChunk.content)
                    tsq = func.to_tsquery(_FTS_REGCONFIG, ts_query_text)
                    rank = func.ts_rank_cd(tsv, tsq).label("rank")
                    stmt_fts = select(DocumentChunk, rank).join(Document, DocumentChunk.document_id == Document.id).where(tsv.op("@@")(tsq))
                    stmt_fts = self._scope_filters(stmt_fts, organization_id, property_id, agent_id)
                    stmt_fts = stmt_fts.order_by(rank.desc()).limit(top_k)
                    async with session.begin_nested():
                        rows = (await session.execute(stmt_fts)).all()
                    return [
                        {
                            "id": c.id,
                            "content": c.content,
                            "metadata": c.metadata_json or {},
                            "document_id": c.document_id,
                            "bm25_score": round(float(r), 4),
                            "score": round(float(r), 4),
                        }
                        for c, r in rows
                    ]
                except Exception as e:
                    logger.warning("[RAG] Postgres full-text search failed (%s); using in-memory BM25.", e)

            stmt = select(DocumentChunk).join(Document, DocumentChunk.document_id == Document.id)
            stmt = self._scope_filters(stmt, organization_id, property_id, agent_id)
            stmt = stmt.order_by(DocumentChunk.created_at.desc()).limit(BM25_MAX_CANDIDATE_CHUNKS)
            chunks = (await session.execute(stmt)).scalars().all()
            if len(chunks) >= BM25_MAX_CANDIDATE_CHUNKS:
                logger.warning("[RAG] BM25 candidate cap (%d) reached for org=%s property=%s; older chunks excluded from keyword search.",
                               BM25_MAX_CANDIDATE_CHUNKS, organization_id, property_id)
            corpus = [
                {
                    "id": c.id,
                    "content": c.content,
                    "metadata": c.metadata_json or {},
                    "document_id": c.document_id
                }
                for c in chunks
            ]
            return compute_bm25_scores(query, corpus, k1=1.5, b=0.75)[:top_k]
        finally:
            if is_local:
                await session.close()

    async def hybrid_search_async(self, query: str, organization_id: str, property_id: str, top_k: int = 5, agent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Hybrid search combining vector similarity and BM25 using Reciprocal Rank Fusion (RRF)."""
        if not query or not query.strip() or not organization_id:
            return []

        vector_results = await self.similarity_search(
            query=query, organization_id=organization_id, property_id=property_id, agent_id=agent_id, top_k=top_k * 2
        )
        bm25_results = await self.bm25_search_async(
            query=query, organization_id=organization_id, property_id=property_id, top_k=top_k * 2, agent_id=agent_id
        )
        return reciprocal_rank_fusion(vector_results, bm25_results, k=60)[:top_k]

    async def reindex_document_async(self, doc_id: str, title: str, content: str, organization_id: str, property_id: str, metadata: dict) -> List[str]:
        """Re-indexes a document atomically: new chunks are embedded first, then old chunks are
        replaced in a single transaction, so a failure never leaves the document empty."""
        full_meta = {**metadata, "organization_id": organization_id, "property_id": property_id}
        docs_to_add = self._build_chunk_docs(doc_id, title, content, full_meta)
        embeddings = await self.embedder.embed_documents_async([d["content"] for d in docs_to_add])

        session, is_local = await self._get_session(organization_id)
        try:
            res = await session.execute(select(Document).where(Document.id == doc_id, Document.organization_id == organization_id))
            doc_record = res.scalar_one_or_none()
            if doc_record is None:
                raise LookupError(f"Document '{doc_id}' not found for organization '{organization_id}'.")
            doc_record.title = title
            doc_record.content = content
            doc_record.content_raw = content
            doc_record.status = "INDEXED"
            doc_record.error_message = None

            await session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc_id))
            added = await self._write_chunks(session, docs_to_add, embeddings, organization_id, property_id, metadata.get("agent_id") or doc_record.agent_id)
            await session.commit()
            return added
        except Exception:
            await session.rollback()
            raise
        finally:
            if is_local:
                await session.close()

    async def search_async(self, query: str, top_k: int = 3, organization_id: str = "", property_id: str = "", agent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return await self.hybrid_search_async(query=query, organization_id=organization_id, property_id=property_id, top_k=top_k, agent_id=agent_id)
