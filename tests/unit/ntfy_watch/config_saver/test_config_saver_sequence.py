from pathlib import Path

import pytest

from tests.unit.ntfy_watch.configs import CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import FileConfigGetter
from train_ticket_prices.ntfy_watch.config_saver import (
    ConfigSaverSequence,
    FileConfigSaver,
)


@pytest.fixture
def file_in_place_of_directory() -> None:
    Path("file").write_text("", encoding="utf-8")


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "file_in_place_of_directory")
@run_async
async def test_every_saver_saves_even_after_a_failure() -> None:
    sequence = ConfigSaverSequence(
        savers=(
            FileConfigSaver(path=Path("file") / "config.json"),
            FileConfigSaver(path=Path("a.json")),
            FileConfigSaver(path=Path("b.json")),
        )
    )

    await sequence.save_config(CONFIG)

    assert await FileConfigGetter(path=Path("a.json")).get_config() == CONFIG
    assert await FileConfigGetter(path=Path("b.json")).get_config() == CONFIG
