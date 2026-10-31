import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from icurus.core.config import settings
from icurus.db import models  # noqa: F401 - registers the tables
from icurus.db.base import Base

target_metadata = Base.metadata


def run(connection):
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def main():
    url = context.config.attributes.get("url") or settings().database_url
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        await conn.run_sync(run)
    await engine.dispose()


asyncio.run(main())
