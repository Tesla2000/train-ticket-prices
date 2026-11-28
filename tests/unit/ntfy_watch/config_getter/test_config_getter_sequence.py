import asyncio
from pathlib import Path

import httpx
import pytest

from tests.unit.ntfy_watch.configs import CONFIG, OTHER_CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch import NtfyTopicReader
from train_ticket_prices.ntfy_watch.config_getter import (
    ConfigGetterSequence,
    FileConfigGetter,
    NtfyMessageConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_saver import FileConfigSaver


@pytest.fixture
def second_has_config() -> None:
    asyncio.run(FileConfigSaver(path=Path("second.json")).save_config(CONFIG))
    asyncio.run(
        FileConfigSaver(path=Path("third.json")).save_config(OTHER_CONFIG)
    )


def files(*paths: Path) -> ConfigGetterSequence:
    return ConfigGetterSequence(
        getters=tuple(FileConfigGetter(path=path) for path in paths)
    )


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "second_has_config")
@run_async
async def test_first_getter_with_config_wins() -> None:
    result = await files(
        Path("first.json"), Path("second.json"), Path("third.json")
    ).get_config()

    assert result == CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path", "second_has_config")
@run_async
async def test_failing_getter_falls_back_to_the_next() -> None:
    assert await files(Path(), Path("second.json")).get_config() == CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path")
@run_async
async def test_no_getter_with_config_means_no_config() -> None:
    assert await files(Path("a.json"), Path("b.json")).get_config() is None


@pytest.mark.unit
@run_async
async def test_failing_ntfy_getter_is_skipped() -> None:
    sequence = ConfigGetterSequence(
        getters=(
            NtfyMessageConfigGetter(
                reader=NtfyTopicReader(
                    topic="trains",
                    client=httpx.AsyncClient(
                        transport=httpx.MockTransport(
                            lambda _request: httpx.Response(500)
                        )
                    ),
                )
            ),
        )
    )

    assert await sequence.get_config() is None
