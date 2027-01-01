from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

_url = settings.database_url
# Hosted Postgres URLs often come as postgres:// or postgresql://; force the psycopg3 driver
if _url.startswith("postgres://"):
    _url = _url.replace("postgres://", "postgresql+psycopg://", 1)
elif _url.startswith("postgresql://"):
    _url = _url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(
    _url,
    connect_args={"check_same_thread": False, "timeout": 30} if _url.startswith("sqlite") else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_connection, _record) -> None:
    """SQLite ignores ON DELETE CASCADE unless this is switched on per connection."""
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


def upsert(db: Session, model, rows: list[dict], keys: list[str]) -> None:
    """INSERT ... ON CONFLICT (keys) DO UPDATE every other column present in the rows."""
    if not rows:
        return
    insert = (postgresql if db.get_bind().dialect.name == "postgresql" else sqlite).insert
    update_cols = [c for c in rows[0] if c not in keys]
    # Chunked: SQLite caps bound variables per statement
    size = max(1, 30000 // len(rows[0]))
    for i in range(0, len(rows), size):
        stmt = insert(model).values(rows[i : i + size])
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=keys, set_={c: getattr(stmt.excluded, c) for c in update_cols}
            )
        )


def get_db() -> Iterator[Session]:
    with SessionLocal() as db:
        yield db
