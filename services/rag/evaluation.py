"""Retrieval quality evaluation: hit-rate@k and MRR over a labelled question set.

Use it as a regression gate: run against a fixed dataset after any change to chunking,
embeddings, search or reranking, and fail the build if scores drop below a threshold.
"""
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.rag.vector_store import RAGVectorService

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "data" / "rag_eval" / "hotel_eval.json"


@dataclass
class RetrievalEvalReport:
    k: int
    total: int
    hits: int
    mrr: float
    misses: List[Dict[str, Any]] = field(default_factory=list)
    # language -> {"total": n, "hits": n, "rr_sum": float}
    by_language: Dict[str, Dict[str, float]] = field(default_factory=dict)

    @property
    def hit_rate(self) -> float:
        return self.hits / self.total if self.total else 0.0

    def summary(self) -> str:
        return f"hit@{self.k}={self.hit_rate:.2%} ({self.hits}/{self.total})  MRR={self.mrr:.3f}  misses={len(self.misses)}"

    def language_hit_rates(self) -> Dict[str, float]:
        return {lang: (s["hits"] / s["total"] if s["total"] else 0.0) for lang, s in self.by_language.items()}

    def language_summary(self) -> str:
        lines = []
        for lang, s in sorted(self.by_language.items()):
            total = int(s["total"])
            lines.append(f"  {lang:<10} hit@{self.k}={s['hits'] / total:.0%} ({int(s['hits'])}/{total})  MRR={s['rr_sum'] / total:.3f}")
        return "\n".join(lines)


def load_dataset(path: Optional[Path] = None) -> Dict[str, Any]:
    with open(path or DEFAULT_DATASET, encoding="utf-8") as fh:
        data = json.load(fh)
    if not data.get("documents") or not data.get("cases"):
        raise ValueError("Evaluation dataset needs non-empty 'documents' and 'cases'.")
    return data


async def ingest_dataset(service: RAGVectorService, dataset: Dict[str, Any], organization_id: str, property_id: str) -> None:
    for doc in dataset["documents"]:
        await service.add_document_async(
            f"evaldoc_{uuid.uuid4().hex[:12]}", doc["title"], doc["content"],
            {"organization_id": organization_id, "property_id": property_id, "document_type": "eval"},
        )


async def evaluate_retrieval(
    service: RAGVectorService, dataset: Dict[str, Any], organization_id: str, property_id: str, k: int = 3
) -> RetrievalEvalReport:
    hits, rr_sum, misses = 0, 0.0, []
    by_language: Dict[str, Dict[str, float]] = {}
    for case in dataset["cases"]:
        language = case.get("language", "English")
        stats = by_language.setdefault(language, {"total": 0, "hits": 0, "rr_sum": 0.0})
        stats["total"] += 1
        results = await service.hybrid_search_async(case["question"], organization_id, property_id, top_k=k)
        titles = [(r.get("metadata") or {}).get("title") for r in results]
        rank = next((i + 1 for i, t in enumerate(titles) if t == case["expected_title"]), None)
        if rank:
            hits += 1
            rr_sum += 1.0 / rank
            stats["hits"] += 1
            stats["rr_sum"] += 1.0 / rank
        else:
            misses.append({"question": case["question"], "expected": case["expected_title"], "got": titles, "language": language})
    total = len(dataset["cases"])
    return RetrievalEvalReport(k=k, total=total, hits=hits, mrr=rr_sum / total if total else 0.0,
                               misses=misses, by_language=by_language)
