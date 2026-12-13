"""Database layer. SQLite by default, PostgreSQL when DATABASE_URL is set."""
from sqlalchemy import (Column, Float, ForeignKey, Integer, LargeBinary, MetaData,
                        String, Table, Text, create_engine, update)

from . import config


def _database_url() -> str:
    url = config.DATABASE_URL
    if not url:
        data = config.ROOT / "data"
        data.mkdir(exist_ok=True)
        return f"sqlite:///{data / 'rag.db'}"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


URL = _database_url()
engine = create_engine(
    URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 30} if URL.startswith("sqlite") else {},
)
metadata = MetaData()

documents = Table(
    "documents", metadata,
    Column("id", String(32), primary_key=True),
    Column("name", String(255), nullable=False),
    Column("size", Integer, nullable=False),
    Column("sha256", String(64), nullable=False, index=True),
    Column("status", String(16), nullable=False),  # processing | ready | failed
    Column("progress", Integer, nullable=False, default=0),
    Column("error", Text),
    Column("chunk_count", Integer, nullable=False, default=0),
    Column("created_at", Float, nullable=False),
)
chunks = Table(
    "chunks", metadata,
    Column("id", String(32), primary_key=True),
    Column("document_id", String(32), ForeignKey("documents.id"), nullable=False, index=True),
    Column("position", Integer, nullable=False),
    Column("page", Integer),
    Column("content", Text, nullable=False),
    Column("embedding", LargeBinary, nullable=False),  # float32 array
)
conversations = Table(
    "conversations", metadata,
    Column("id", String(32), primary_key=True),
    Column("title", String(120), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
)
messages = Table(
    "messages", metadata,
    Column("id", String(32), primary_key=True),
    Column("conversation_id", String(32), ForeignKey("conversations.id"), nullable=False, index=True),
    Column("role", String(16), nullable=False),
    Column("content", Text, nullable=False),
    Column("sources", Text),  # JSON
    Column("created_at", Float, nullable=False),
)


def init_db() -> None:
    metadata.create_all(engine)
    # A restart kills any indexing that was in progress.
    with engine.begin() as con:
        con.execute(update(documents).where(documents.c.status == "processing").values(
            status="failed", error="Server restarted while indexing. Delete and upload again."))
