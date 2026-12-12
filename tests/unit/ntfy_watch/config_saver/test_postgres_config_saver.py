from unittest.mock import AsyncMock, patch

import psycopg
import pytest

from tests.unit.ntfy_watch.configs import CONFIG, OTHER_CONFIG
from tests.unit.postgres.fakes import URL, fake_connection
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_saver import PostgresConfigSaver
from train_ticket_prices.postgres import PostgresConfigStore

FIRST_SAVE_QUERIES = 5
UNCHANGED_QUERIES = 1


def saver() -> PostgresConfigSaver:
    return PostgresConfigSaver(store=PostgresConfigStore(url=URL))


@pytest.mark.unit
@run_async
async def test_first_save_writes_the_config() -> None:
    connection = fake_connection(row=None)
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        result = await saver().save_config(CONFIG)

    assert result is None
    # read, then create table and upsert for no-match and for the config
    assert connection.execute.await_count == FIRST_SAVE_QUERIES


@pytest.mark.unit
@run_async
async def test_same_config_writes_nothing() -> None:
    connection = fake_connection(row=(CONFIG.model_dump_json(),))
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        result = await saver().save_config(CONFIG)

    assert result is None
    assert connection.execute.await_count == UNCHANGED_QUERIES


@pytest.mark.unit
@run_async
async def test_different_config_replaces_the_stored_one() -> None:
    connection = fake_connection(row=(CONFIG.model_dump_json(),))
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        await saver().save_config(OTHER_CONFIG)

    assert connection.execute.await_args_list[-1].args[1] == (
        "config",
        OTHER_CONFIG.model_dump_json(),
    )


@pytest.mark.unit
@run_async
async def test_unreadable_database_is_not_overwritten() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(side_effect=error)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await saver().save_config(CONFIG) is error

    assert connect.await_count == 1


@pytest.mark.unit
@run_async
async def test_write_failure_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connection = fake_connection(row=None)
    connection.execute.side_effect = [connection.execute.return_value, error]
    connect = AsyncMock(return_value=connection)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        assert await saver().save_config(CONFIG) is error
