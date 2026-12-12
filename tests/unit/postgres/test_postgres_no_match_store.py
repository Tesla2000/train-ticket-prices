from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from pydantic import ValidationError

from tests.unit.postgres.fakes import URL, fake_connection
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.git_state import NoMatchState
from train_ticket_prices.postgres import (
    PostgresConfigStore,
    PostgresNoMatchStore,
)

NOTIFIED_TEXT = NoMatchState(notified=True).model_dump_json()


def no_match_store() -> PostgresNoMatchStore:
    return PostgresNoMatchStore(
        store=PostgresConfigStore(url=URL, key="no_match")
    )


@pytest.mark.unit
@run_async
async def test_missing_row_reads_as_not_notified() -> None:
    connect = AsyncMock(return_value=fake_connection(row=None))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await no_match_store().load_notified() is False


@pytest.mark.unit
@run_async
async def test_stored_flag_is_read() -> None:
    connect = AsyncMock(return_value=fake_connection(row=(NOTIFIED_TEXT,)))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await no_match_store().load_notified() is True


@pytest.mark.unit
@run_async
async def test_unreadable_row_is_returned_as_value() -> None:
    connect = AsyncMock(return_value=fake_connection(row=("not json",)))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert isinstance(
            await no_match_store().load_notified(), ValidationError
        )


@pytest.mark.unit
@run_async
async def test_database_error_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(side_effect=error)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await no_match_store().load_notified() is error


@pytest.mark.unit
@run_async
async def test_save_writes_the_flag_under_its_own_key() -> None:
    connection = fake_connection()
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        result = await no_match_store().save_notified(notified=True)

    assert result is None
    assert connection.execute.await_args_list[-1].args[1] == (
        "no_match",
        NOTIFIED_TEXT,
    )
