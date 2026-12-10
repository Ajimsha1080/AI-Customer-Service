"""Run the retrieval evaluation set against the configured database and embedding provider.

    python -m scripts.eval_retrieval [--dataset PATH] [--k 3] [--min-hit-rate 0.85] [--min-mrr 0.7]

Loads the dataset into a throwaway organization, scores hit-rate@k and MRR, prints misses,
removes the data again, and exits non-zero when below the thresholds (use as a CI gate).
"""
import argparse
import asyncio
import sys
import uuid
from pathlib import Path

from sqlalchemy import delete

from services.database.models import Document, Organization, Property
from services.database.session import AsyncSessionLocal, set_tenant_context
from services.rag.evaluation import evaluate_retrieval, ingest_dataset, load_dataset
from services.rag.vector_store import RAGVectorService


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--min-hit-rate", type=float, default=0.85)
    parser.add_argument("--min-mrr", type=float, default=0.7)
    args = parser.parse_args()

    dataset = load_dataset(args.dataset)
    org_id, prop_id = f"org_rag_eval_{uuid.uuid4().hex[:8]}", f"prop_rag_eval_{uuid.uuid4().hex[:8]}"
    async with AsyncSessionLocal() as session:
        await set_tenant_context(session, org_id)
        session.add(Organization(id=org_id, name="RAG Eval", slug=org_id))
        await session.flush()
        session.add(Property(id=prop_id, organization_id=org_id, name="RAG Eval Property"))
        await session.commit()

    try:
        service = RAGVectorService()
        await ingest_dataset(service, dataset, org_id, prop_id)
        report = await evaluate_retrieval(service, dataset, org_id, prop_id, k=args.k)
    finally:
        async with AsyncSessionLocal() as session:
            await set_tenant_context(session, org_id)
            await session.execute(delete(Document).where(Document.organization_id == org_id))
            await session.execute(delete(Property).where(Property.id == prop_id))
            await session.execute(delete(Organization).where(Organization.id == org_id))
            await session.commit()

    print(report.summary())
    for miss in report.misses:
        print(f"  MISS: {miss['question']!r} expected {miss['expected']!r}, got {miss['got']}")
    ok = report.hit_rate >= args.min_hit_rate and report.mrr >= args.min_mrr
    print("PASS" if ok else f"FAIL (thresholds: hit-rate {args.min_hit_rate}, MRR {args.min_mrr})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
