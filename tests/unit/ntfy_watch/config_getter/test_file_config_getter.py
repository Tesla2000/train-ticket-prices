import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.unit.ntfy_watch.configs import CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import FileConfigGetter
from train_ticket_prices.ntfy_watch.config_saver import FileConfigSaver


@pytest.fixture
def stored_config() -> None:
    asyncio.run(FileConfigSaver(path=Path("config.json")).save_config(CONFIG))


@pytest.fixture
def stored_text() -> None:
    Path("config.json").write_text("a;b", encoding="utf-8")


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path")
@run_async
async def test_missing_file_means_no_config() -> None:
    assert await FileConfigGetter().get_config() is None


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "stored_config")
@run_async
async def test_saved_file_is_the_config() -> None:
    assert (
        await FileConfigGetter(path=Path("config.json")).get_config() == CONFIG
    )


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "stored_text")
@run_async
async def test_file_that_is_not_a_config_is_returned_as_value() -> None:
    config = await FileConfigGetter(path=Path("config.json")).get_config()

    assert isinstance(config, ValidationError)


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path")
@run_async
async def test_unreadable_file_is_returned_as_value() -> None:
    assert isinstance(
        await FileConfigGetter(path=Path()).get_config(), OSError
    )
