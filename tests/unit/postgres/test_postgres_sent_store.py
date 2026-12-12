from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from psycopg import errors

from tests.unit.postgres.fakes import URL, fake_connection
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.postgres import PostgresSentStore

KEYS = ("first", "second")


@pytest.mark.unit
@run_async
async def test_read_returns_keys_within_the_window() -> None:
    connection = fake_connection()
    connection.execute.return_value.fetchall = AsyncMock(
        return_value=[("first",), ("second",)]
    )
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        keys = await PostgresSentStore(url=URL).read_messages()

    assert keys == KEYS
    connect.assert_awaited_once_with(URL)


@pytest.mark.unit
@run_async
async def test_missing_table_reads_as_no_keys() -> None:
    connection = fake_connection(
        error=errors.UndefinedTable("no table"),
    )
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        keys = await PostgresSentStore(url=URL).read_messages()

    assert keys == ()


@pytest.mark.unit
@run_async
async def test_unreachable_database_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(side_effect=error)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresSentStore(url=URL).read_messages() is error


@pytest.mark.unit
@run_async
async def test_write_creates_table_then_upserts_each_key() -> None:
    connection = fake_connection()
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        result = await PostgresSentStore(url=URL).record_sent(KEYS)

    assert result is None
    # create table, then one upsert per key
    assert connection.execute.await_count == 1 + len(KEYS)
    assert connection.execute.await_args_list[-1].args[1] == ("second",)


@pytest.mark.unit
@run_async
async def test_write_failure_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(return_value=fake_connection(error=error))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await PostgresSentStore(url=URL).record_sent(KEYS) is error
