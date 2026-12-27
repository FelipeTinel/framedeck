import os
from collections.abc import Iterator

from sqlmodel import Session, create_engine

DEFAULT_DATABASE_URL = "postgresql+psycopg://framedeck:framedeck@localhost:5434/framedeck"


def normalize_database_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


DATABASE_URL = normalize_database_url(os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL))

engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def get_session() -> Iterator[Session]:
    """Yield a SQLModel database session for FastAPI dependency injection."""
    with Session(engine) as session:
        yield session
