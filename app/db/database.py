"""Database engine/session helpers; DATABASE_URL is never logged."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

def make_engine(url: str | None = None):
    database_url = url or os.getenv("DATABASE_URL", "sqlite:///./data/market_parser.db")
    kwargs = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(database_url, **kwargs)

def make_session_factory(engine=None):
    engine = engine or make_engine()
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
