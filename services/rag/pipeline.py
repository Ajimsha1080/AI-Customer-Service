import os
import re
import uuid
from typing import List, Dict, Any, Optional
from services.rag.vector_store import (
    VectorStoreInterface, PostgresPgVectorStore, chunk_words, DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP
)

NO_CONTEXT_MESSAGE = "No specific property document context found."

_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "of", "to", "in", "on", "at", "for", "from", "by", "with",
    "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those",
    "i", "you", "we", "they", "he", "she", "me", "my", "your", "our", "their", "us", "them",
    "do", "does", "did", "have", "has", "had", "will", "would", "can", "could", "should", "may", "might",
    "as", "so", "not", "no", "yes", "please", "thank", "thanks", "hello", "hi", "there", "here", "what",
    "when", "where", "which", "who", "how", "any", "all", "some", "about", "into", "also", "than", "then",
}


def _content_words(text: str) -> set:
    return {w for w in re.findall(r"\w+", (text or "").lower()) if w not in _STOPWORDS and len(w) > 1}


def _neutralise_delimiters(text: str) -> str:
    """Prevents retrieved text from closing or forging the untrusted-document wrapper."""
    return re.sub(r"</?\s*(retrieved_document|system|assistant|user)\b[^>]*>", "[removed-tag]", text or "", flags=re.IGNORECASE)


class RAGPipeline:
    """RAG Pipeline: query rewriting, hybrid retrieval, Reciprocal Rank Fusion (RRF), reranking,
    context assembly (as untrusted data), and grounding verification."""
    def __init__(self, vector_store: Optional[VectorStoreInterface] = None):
        self.vector_store = vector_store or PostgresPgVectorStore()

    def chunk_text(self, text: str, chunk_size: int = DEFAULT_CHUNK_SIZE, overlap: int = DEFAULT_CHUNK_OVERLAP) -> List[str]:
        """Splits raw document text into clean overlapping chunks."""
        return chunk_words(text, chunk_size=chunk_size, overlap=overlap)

    def _min_dense_score(self) -> float:
        env = os.getenv("RAG_MIN_DENSE_SCORE")
        if env is not None:
            try:
                return float(env)
            except ValueError:
                pass
        embedder = getattr(self.vector_store, "embedder", None)
        return float(getattr(embedder, "min_relevance_score", 0.0) or 0.0)

    def rewrite_query(self, query: str) -> List[str]:
        """Expands user input into the primary query and domain-specific search variants."""
        cleaned = query.strip()
        queries = [cleaned]

        lower = cleaned.lower()
        if any(w in lower for w in ["check-in", "check in", "arrival", "timing"]):
            queries.append(f"{cleaned} check-in time operational hours front desk policy")
        if any(w in lower for w in ["wifi", "internet", "wireless"]):
            queries.append(f"{cleaned} wi-fi password network guest access")
        if any(w in lower for w in ["food", "breakfast", "dinner", "restaurant", "menu"]):
            queries.append(f"{cleaned} dining hours restaurant menu cuisine options")
        if any(w in lower for w in ["pool", "gym", "spa", "amenity", "facility"]):
            queries.append(f"{cleaned} facility opening closing timing rules")

        return list(dict.fromkeys(queries))

    def reciprocal_rank_fusion(
        self,
        dense_results: List[Dict[str, Any]],
        keyword_results: List[Dict[str, Any]],
        k: int = 60
    ) -> List[Dict[str, Any]]:
        """Fuses dense and keyword rankings: RRF_Score(d) = sum(1 / (k + rank(d)))."""
        rrf_scores: Dict[str, float] = {}
        item_map: Dict[str, Dict[str, Any]] = {}

        for rank, item in enumerate(dense_results, start=1):
            doc_id = item["id"]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank))
            item_map[doc_id] = item

        for rank, item in enumerate(keyword_results, start=1):
            doc_id = item["id"]
            rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank))
            if doc_id not in item_map:
                item_map[doc_id] = item

        sorted_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
        fused_list = []
        for doc_id in sorted_ids:
            elem = item_map[doc_id].copy()
            elem["rrf_score"] = round(rrf_scores[doc_id], 6)
            fused_list.append(elem)
        return fused_list

    def rerank_candidates(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int = 4,
        lexical_weight: float = 0.3
    ) -> List[Dict[str, Any]]:
        """Reranks candidates: normalised RRF score (0..1) blended with content-word overlap (0..1),
        so neither signal swamps the other."""
        if not candidates:
            return []
        query_words = _content_words(query)
        max_rrf = max((c.get("rrf_score", c.get("score", 0.0)) or 0.0) for c in candidates) or 1.0

        for item in candidates:
            rrf_norm = (item.get("rrf_score", item.get("score", 0.0)) or 0.0) / max_rrf
            overlap = len(query_words & _content_words(item.get("content", ""))) / (len(query_words) or 1)
            item["final_rank_score"] = round((1.0 - lexical_weight) * rrf_norm + lexical_weight * overlap, 6)

        candidates.sort(key=lambda x: x.get("final_rank_score", 0.0), reverse=True)
        return candidates[:top_k]

    async def ingest_document(
        self,
        title: str,
        content: str,
        document_type: str,
        organization_id: str,
        property_id: str,
        agent_id: Optional[str] = None,
        source_url: Optional[str] = None,
        document_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Cleans, chunks, embeds, and stores a document (all chunks under one Document row)."""
        chunks = self.chunk_text(content)
        parent_doc_id = document_id or str(uuid.uuid4())
        documents_to_add = [
            {
                "id": str(uuid.uuid4()),
                "parent_doc_id": parent_doc_id,
                "content": chunk,
                "metadata": {
                    "title": title,
                    "document_type": document_type,
                    "chunk_index": idx,
                    "total_chunks": len(chunks),
                    "source_url": source_url or ""
                }
            }
            for idx, chunk in enumerate(chunks)
        ]

        chunk_ids = await self.vector_store.add_documents(
            documents=documents_to_add,
            organization_id=organization_id,
            property_id=property_id,
            agent_id=agent_id
        )

        return {
            "document_id": parent_doc_id,
            "title": title,
            "document_type": document_type,
            "chunks_created": len(chunks),
            "chunk_ids": chunk_ids,
            "organization_id": organization_id,
            "property_id": property_id,
            "agent_id": agent_id
        }

    async def retrieve_context(
        self,
        query: str,
        organization_id: str,
        property_id: str,
        agent_id: Optional[str] = None,
        top_k: int = 4
    ) -> str:
        """Hybrid retrieval -> RRF -> reranking -> context assembly with citations."""
        queries = self.rewrite_query(query)
        primary_query = queries[0]

        dense_results = await self.vector_store.similarity_search(
            query=primary_query,
            organization_id=organization_id,
            property_id=property_id,
            agent_id=agent_id,
            top_k=top_k * 2
        )

        keyword_results: List[Dict[str, Any]] = []
        if hasattr(self.vector_store, "bm25_search_async"):
            keyword_results = await self.vector_store.bm25_search_async(
                query=" ".join(queries),
                organization_id=organization_id,
                property_id=property_id,
                top_k=top_k * 2,
                agent_id=agent_id
            )
        elif len(queries) > 1:
            keyword_results = await self.vector_store.similarity_search(
                query=queries[1],
                organization_id=organization_id,
                property_id=property_id,
                agent_id=agent_id,
                top_k=top_k * 2
            )

        # Drop dense hits that are not actually related (nearest neighbours always exist, even
        # for off-topic questions). Keyword hits matched real terms and are kept.
        min_score = self._min_dense_score()
        if min_score > 0:
            dense_results = [r for r in dense_results if (r.get("score") or 0.0) >= min_score]

        fused_candidates = self.reciprocal_rank_fusion(dense_results, keyword_results)
        reranked_results = self.rerank_candidates(primary_query, fused_candidates, top_k=top_k)

        if not reranked_results:
            return NO_CONTEXT_MESSAGE

        context_blocks = []
        for idx, res in enumerate(reranked_results):
            meta = res.get("metadata", {}) or {}
            source_title = _neutralise_delimiters(str(meta.get("title", "Property Document")))
            source_url = meta.get("source_url", "")
            url_str = f" ({source_url})" if source_url else ""
            context_blocks.append(
                f"[Citation {idx+1}: {source_title}{url_str}]\n"
                f"<retrieved_document index=\"{idx+1}\">\n{_neutralise_delimiters(res['content'])}\n</retrieved_document>"
            )

        return "\n\n".join(context_blocks)

    def verify_grounding(self, response_text: str, context_text: str) -> Dict[str, Any]:
        """Heuristic grounding check: share of the response's content words that appear in the context.
        Stopwords are ignored; with no reference context the answer is reported as ungrounded."""
        if not context_text or NO_CONTEXT_MESSAGE in context_text:
            return {"is_grounded": False, "confidence": 0.0, "reason": "No reference context retrieved."}

        response_words = _content_words(response_text)
        if not response_words:
            return {"is_grounded": True, "confidence": 1.0, "reason": "No factual content to verify."}

        overlap = response_words & _content_words(context_text)
        grounding_ratio = len(overlap) / len(response_words)
        is_grounded = grounding_ratio >= 0.3
        return {
            "is_grounded": is_grounded,
            "confidence": round(grounding_ratio, 2),
            "reason": "Sufficient context overlap verified." if is_grounded else "Low overlap with reference context."
        }

    async def delete_document(
        self,
        document_id: str,
        organization_id: str,
        property_id: str
    ) -> bool:
        """Deletes a document and its chunks from vector storage."""
        return await self.vector_store.delete_document(
            document_id=document_id,
            organization_id=organization_id,
            property_id=property_id
        )
