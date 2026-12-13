import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# Ensure current working directory is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.database.session import Base
import services.database.models  # load all SQLAlchemy models
from apps.api.config import settings

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Use MIGRATION_DATABASE_URL (owner role) for alembic migrations, falling back to DATABASE_URL
raw_db_url = os.getenv("MIGRATION_DATABASE_URL") or getattr(settings, "MIGRATION_DATABASE_URL", None) or settings.DATABASE_URL
# Name the sync driver explicitly: SQLAlchemy 2.1 maps a bare postgresql:// URL to psycopg (v3),
# but this project installs psycopg2.
sync_db_url = raw_db_url.replace("+asyncpg", "+psycopg2").replace("+aiosqlite", "")
if sync_db_url.startswith("postgresql://"):
    sync_db_url = "postgresql+psycopg2://" + sync_db_url[len("postgresql://"):]
if "sqlite" in sync_db_url and not sync_db_url.startswith("sqlite:///"):
    sync_db_url = "sqlite:///./dev_hospitality.db"
config.set_main_option("sqlalchemy.url", sync_db_url)

def compare_type(context, inspected_column, metadata_column, inspected_type, metadata_type):
    if context.dialect.name == "sqlite":
        if "VECTOR" in str(metadata_type).upper() or "VECTOR" in str(inspected_type).upper():
            return False
    return None

# Indexes created with raw SQL in migrations (pgvector HNSW, expression GIN) that the ORM
# models cannot express; without this, `alembic check` reports them as drift to drop.
RAW_SQL_INDEXES = {"idx_document_chunks_embedding_hnsw", "idx_document_chunks_content_fts"}


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "index" and name in RAW_SQL_INDEXES:
        return False
    return True


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=compare_type,
        include_object=include_object
    )

    with context.begin_transaction():
        context.run_migrations()

def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
            compare_type=compare_type,
            include_object=include_object
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
