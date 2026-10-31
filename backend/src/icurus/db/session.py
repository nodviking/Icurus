from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from icurus.core.config import settings

_engine = None
_maker: async_sessionmaker[AsyncSession] | None = None


def engine():
    global _engine, _maker
    if _engine is None:
        _engine = create_async_engine(settings().database_url, pool_pre_ping=True)
        _maker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def maker() -> async_sessionmaker[AsyncSession]:
    engine()
    assert _maker is not None
    return _maker


async def get_db() -> AsyncIterator[AsyncSession]:
    async with maker()() as db:
        yield db
