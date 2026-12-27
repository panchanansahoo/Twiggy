from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        connect_args: dict[str, object] = {"timeout": settings.readiness_timeout_seconds}
        if settings.db_ssl_mode == "disable":
            connect_args["ssl"] = False
        elif settings.db_ssl_mode != "prefer":
            connect_args["ssl"] = settings.db_ssl_mode
        self.engine = create_async_engine(
            settings.database_url,
            pool_pre_ping=settings.db_pool_pre_ping,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            pool_recycle=settings.db_pool_recycle_seconds,
            hide_parameters=True,
            connect_args=connect_args,
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self._autocommit_cache: tuple[AsyncEngine, async_sessionmaker[AsyncSession]] | None = None

    @property
    def autocommit_sessions(self) -> async_sessionmaker[AsyncSession]:
        # Follow sessions.kw["bind"] when isolated test fixtures swap the sessionmaker.
        # Shares the underlying pool; avoids BEGIN/COMMIT/ROLLBACK RTTs on single-statement paths.
        bind = self.sessions.kw.get("bind")
        engine = bind if isinstance(bind, AsyncEngine) else self.engine
        if self._autocommit_cache is None or self._autocommit_cache[0] is not engine:
            maker = async_sessionmaker(
                engine.execution_options(isolation_level="AUTOCOMMIT"),
                expire_on_commit=False,
            )
            self._autocommit_cache = (engine, maker)
        return self._autocommit_cache[1]

    async def close(self) -> None:
        await self.engine.dispose()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async with database.sessions() as session:
        yield session


async def get_read_session(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    async with database.autocommit_sessions() as session:
        yield session
