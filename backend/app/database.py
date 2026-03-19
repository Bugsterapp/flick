import asyncio
import logging
import ssl
from uuid import uuid4

import asyncpg
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import settings

logger = logging.getLogger(__name__)


class UniqueAsyncpgConnection(asyncpg.Connection):
    """
    Custom asyncpg connection class that generates unique prepared statement names.
    This fixes DuplicatePreparedStatementError when using pgbouncer in transaction mode
    even with statement_cache_size=0, because some internal operations still generate named statements.
    """
    def _get_unique_id(self, prefix: str) -> str:
        return f"__asyncpg_{prefix}_{uuid4()}__"


_connect_args: dict = {
    "connection_class": UniqueAsyncpgConnection,
}
if "supabase" in settings.DATABASE_URL:
    _ssl_ctx = ssl.create_default_context()
    _ssl_ctx.check_hostname = False
    _ssl_ctx.verify_mode = ssl.CERT_NONE
    _connect_args["ssl"] = _ssl_ctx

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    poolclass=NullPool,
    pool_pre_ping=True,
    connect_args={
        **_connect_args,
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
    },
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


async def db_retry(fn, max_retries=3):
    """Execute ``await fn(session)`` then commit, retrying on transient connection errors.

    Each attempt opens a fresh session (NullPool creates a new connection).
    Only retries when SQLAlchemy marks the error as a disconnect; all other
    exceptions propagate immediately.
    """
    for attempt in range(1, max_retries + 1):
        try:
            async with async_session() as db:
                result = await fn(db)
                await db.commit()
                return result
        except DBAPIError as e:
            if e.connection_invalidated and attempt < max_retries:
                logger.warning(
                    "DB connection error on attempt %d/%d, retrying: %s",
                    attempt, max_retries, e,
                )
                await asyncio.sleep(0.5 * attempt)
                continue
            raise
