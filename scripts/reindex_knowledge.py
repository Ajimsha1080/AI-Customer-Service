"""Re-embeds every knowledge document with the current embedding model and chunk size.

Run this once after changing EMBEDDING_MODEL / EMBEDDING_PROVIDER / RAG_CHUNK_WORDS (and after
upgrading to the multilingual default). Until a document is re-indexed, dense search skips its
old chunks (they belong to a different model) and only keyword search finds it.

    python -m scripts.reindex_knowledge            # all organizations
    python -m scripts.reindex_knowledge --org ORG  # one organization
    python -m scripts.reindex_knowledge --dry-run  # list what would be re-indexed
"""
import argparse
import asyncio
import logging

from sqlalchemy import select

from services.database.models import Document, Organization
from services.database.session import AsyncSessionLocal, set_tenant_context
from services.rag.vector_store import RAGVectorService

logger = logging.getLogger("hospitality_agent_cloud.scripts.reindex")


async def reindex(org_filter: str | None = None, dry_run: bool = False) -> dict:
    stats = {"documents": 0, "reindexed": 0, "failed": 0, "skipped_empty": 0}
    async with AsyncSessionLocal() as session:
        stmt = select(Organization.id)
        if org_filter:
            stmt = stmt.where(Organization.id == org_filter)
        org_ids = [row[0] for row in (await session.execute(stmt)).all()]

    for org_id in org_ids:
        async with AsyncSessionLocal() as session:
            await set_tenant_context(session, org_id)
            docs = (await session.execute(
                select(Document.id, Document.title, Document.content, Document.property_id, Document.agent_id,
                       Document.document_type)
                .where(Document.organization_id == org_id)
            )).all()

        for doc_id, title, content, property_id, agent_id, document_type in docs:
            stats["documents"] += 1
            if not (content or "").strip():
                stats["skipped_empty"] += 1
                continue
            if dry_run:
                logger.info("would re-index org=%s doc=%s (%s)", org_id, doc_id, title)
                continue
            try:
                await RAGVectorService().reindex_document_async(
                    doc_id=doc_id, title=title, content=content, organization_id=org_id,
                    property_id=property_id,
                    metadata={"agent_id": agent_id, "document_type": document_type or "txt"},
                )
                stats["reindexed"] += 1
                logger.info("re-indexed org=%s doc=%s (%s)", org_id, doc_id, title)
            except Exception as e:  # keep going: one bad document must not stop the run
                stats["failed"] += 1
                logger.error("re-index failed org=%s doc=%s: %s", org_id, doc_id, e)
    return stats


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org", help="Only this organization id")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    stats = asyncio.run(reindex(args.org, args.dry_run))
    print(stats)
    if stats["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
