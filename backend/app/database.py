"""Database engine, session factory, and schema initialization (SQLite & Supabase PostgreSQL)."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import DB_URL

is_sqlite = DB_URL.startswith("sqlite")
is_supabase = "supabase" in DB_URL.lower()

connect_args = {}
if is_sqlite:
    connect_args["check_same_thread"] = False
elif is_supabase and "sslmode=" not in DB_URL.lower():
    connect_args["sslmode"] = "require"

engine = create_engine(
    DB_URL,
    connect_args=connect_args,
    pool_pre_ping=True,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    import app.models  # noqa: F401
    Base.metadata.create_all(bind=engine)
