"""GIN full-text index on document_chunks.content for keyword (BM25-style) retrieval

Revision ID: l8b9c0d1e2f3
Revises: k7a8b9c0d1e2
Create Date: 2026-12-10 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op

revision: str = 'l8b9c0d1e2f3'
down_revision: Union[str, Sequence[str], None] = 'k7a8b9c0d1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Must match the expression used in RAGVectorService.bm25_search_async exactly,
    # or Postgres will not use the index.
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX IF NOT EXISTS idx_document_chunks_content_fts "
            "ON document_chunks USING gin (to_tsvector('english'::regconfig, content));"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS idx_document_chunks_content_fts;")
