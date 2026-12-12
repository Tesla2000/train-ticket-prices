from unittest.mock import AsyncMock, patch

import psycopg
import pytest
from pydantic import ValidationError

from tests.unit.ntfy_watch.configs import CONFIG
from tests.unit.postgres.fakes import URL, fake_connection
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import PostgresConfigGetter
from train_ticket_prices.postgres import PostgresConfigStore


@pytest.mark.unit
@run_async
async def test_stored_row_is_the_config() -> None:
    connect = AsyncMock(
        return_value=fake_connection(row=(CONFIG.model_dump_json(),))
    )

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        config = await PostgresConfigGetter(
            store=PostgresConfigStore(url=URL)
        ).get_config()

    assert config == CONFIG


@pytest.mark.unit
@run_async
async def test_missing_row_means_no_config() -> None:
    connect = AsyncMock(return_value=fake_connection(row=None))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        config = await PostgresConfigGetter(
            store=PostgresConfigStore(url=URL)
        ).get_config()

    assert config is None


@pytest.mark.unit
@run_async
async def test_row_that_is_not_a_config_is_returned_as_value() -> None:
    connect = AsyncMock(return_value=fake_connection(row=("a;b",)))

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        config = await PostgresConfigGetter(
            store=PostgresConfigStore(url=URL)
        ).get_config()

    assert isinstance(config, ValidationError)


@pytest.mark.unit
@run_async
async def test_database_error_is_returned_as_value() -> None:
    error = psycopg.OperationalError("down")
    connect = AsyncMock(side_effect=error)

    with patch.object(psycopg.AsyncConnection, "connect", connect):
        config = await PostgresConfigGetter(
            store=PostgresConfigStore(url=URL)
        ).get_config()

    assert config is error
