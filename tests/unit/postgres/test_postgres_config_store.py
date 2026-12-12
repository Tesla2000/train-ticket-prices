from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from psycopg import errors

from tests.unit.postgres.fakes import URL, fake_connection
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.postgres import PostgresConfigStore

CREATE_AND_UPSERT_QUERIES = 2


@pytest.mark.unit
@run_async
async def test_stored_text_is_read() -> None:
    connect = AsyncMock(return_value=fake_connection(row=("text",)))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        text = await PostgresConfigStore(url=URL).read_text()

    assert text == "text"
    connect.assert_awaited_once_with(URL)


@pytest.mark.unit
@run_async
async def test_missing_row_reads_as_none() -> None:
    connect = AsyncMock(return_value=fake_connection(row=None))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresConfigStore(url=URL).read_text() is None


@pytest.mark.unit
@run_async
async def test_missing_table_reads_as_none() -> None:
    connect = AsyncMock(
        return_value=fake_connection(error=errors.UndefinedTable("missing"))
    )

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresConfigStore(url=URL).read_text() is None


@pytest.mark.unit
@run_async
async def test_unreachable_database_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(side_effect=error)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresConfigStore(url=URL).read_text() is error


@pytest.mark.unit
@run_async
async def test_write_creates_table_then_upserts_the_row() -> None:
    connection = fake_connection()
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        result = await PostgresConfigStore(url=URL).write_text("text")

    assert result is None
    assert connection.execute.await_count == CREATE_AND_UPSERT_QUERIES
    upsert = connection.execute.await_args_list[-1]
    assert upsert.args[1] == ("config", "text")


@pytest.mark.unit
@run_async
async def test_write_failure_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(return_value=fake_connection(error=error))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresConfigStore(url=URL).write_text("text") is error


@pytest.mark.unit
def test_url_comes_from_postgres_url_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("POSTGRES_URL", URL)

    assert PostgresConfigStore().url.get_secret_value() == URL
