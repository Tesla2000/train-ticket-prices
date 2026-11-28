from pathlib import Path

import pytest

from tests.unit.ntfy_watch.configs import CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import FileConfigGetter
from train_ticket_prices.ntfy_watch.config_saver import FileConfigSaver


@pytest.fixture
def file_in_place_of_directory() -> None:
    Path("file").write_text("", encoding="utf-8")


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path")
@run_async
async def test_config_is_written_creating_directories() -> None:
    path = Path("state") / "config.json"

    assert await FileConfigSaver(path=path).save_config(CONFIG) is None

    assert await FileConfigGetter(path=path).get_config() == CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "file_in_place_of_directory")
@run_async
async def test_save_failure_is_returned_as_value() -> None:
    saver = FileConfigSaver(path=Path("file") / "config.json")

    assert isinstance(await saver.save_config(CONFIG), OSError)
