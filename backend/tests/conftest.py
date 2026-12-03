import os
import pathlib

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import create_app

from .helpers import make_settings

INIT_SQL = pathlib.Path(__file__).resolve().parents[2] / "deploy" / "init.sql"


def _statements(sql: str) -> list[str]:
    """Split the schema file into single statements; asyncpg refuses multi-statement prepares."""
    lines = [line for line in sql.splitlines() if not line.lstrip().startswith("--")]
    return [part.strip() for part in "\n".join(lines).split(";") if part.strip()]


def _database_url() -> str:
    url = os.getenv("TEST_DATABASE_URL", "")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set; database tests skipped")
    if "/p07_test" not in url:
        raise RuntimeError("TEST_DATABASE_URL must point at a database whose name starts with p07_test")
    return url


@pytest.fixture
async def database_url():
    url = _database_url()
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA IF EXISTS public CASCADE")
        await conn.exec_driver_sql("CREATE SCHEMA public")
        for statement in _statements(INIT_SQL.read_text(encoding="utf-8")):
            await conn.exec_driver_sql(statement)
    await engine.dispose()
    return url


@pytest.fixture
async def client(database_url):
    app = create_app(make_settings(database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
