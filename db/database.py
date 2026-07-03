from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from config import DATABASE_URL

# Build engine kwargs — connect_args is only valid for SQLite
_engine_kwargs = {"echo": False, "pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
    # Use NullPool for SQLite to avoid threading issues with in-memory DBs
    # For file-based SQLite, StaticPool is not needed; default pool is fine.

engine = create_engine(DATABASE_URL, **_engine_kwargs)

Base = declarative_base()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Create all tables."""
    import db.models  # noqa: F401 — ensure models are registered
    Base.metadata.create_all(bind=engine)


def get_db():
    """Yield a DB session and ensure it's closed after use."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_db_session():
    """Return a plain session (not a generator) for use outside request context."""
    return SessionLocal()
