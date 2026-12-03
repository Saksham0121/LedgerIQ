from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import URL, Engine, create_engine, make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings


def sqlalchemy_url(url: str) -> URL:
    # DATABASE_URL stays a plain postgresql:// URL; SQLAlchemy needs the driver named.
    return make_url(url).set(drivername="postgresql+psycopg")


@lru_cache
def get_engine() -> Engine:
    return create_engine(sqlalchemy_url(get_settings().database_url), pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
