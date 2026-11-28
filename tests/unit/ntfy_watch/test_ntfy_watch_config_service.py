import json
from pathlib import Path

import httpx
import pytest

from tests.unit.ntfy_watch.configs import CONFIG, CONFIG_TEXT
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch import (
    NtfyTopicReader,
    NtfyWatchConfigService,
)
from train_ticket_prices.ntfy_watch.config_getter import (
    ConfigGetterSequence,
    FileConfigGetter,
    NtfyMessageConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_saver import (
    ConfigSaverSequence,
    FileConfigSaver,
)


def service(messages: list[str]) -> NtfyWatchConfigService:
    body = "\n".join(
        json.dumps({"event": "message", "message": message})
        for message in messages
    )
    return NtfyWatchConfigService(
        getter=ConfigGetterSequence(
            getters=(
                NtfyMessageConfigGetter(
                    reader=NtfyTopicReader(
                        topic="trains",
                        client=httpx.AsyncClient(
                            transport=httpx.MockTransport(
                                lambda _request: httpx.Response(200, text=body)
                            )
                        ),
                    )
                ),
            )
        ),
    )


@pytest.mark.unit
@run_async
async def test_alerts_of_the_config_are_loaded() -> None:
    assert await service([CONFIG_TEXT]).load_alerts() == CONFIG.alerts


@pytest.mark.unit
@run_async
async def test_no_config_means_no_alerts() -> None:
    assert await service(["x"]).load_alerts() == ()


@pytest.mark.unit
@pytest.mark.usefixtures("in_tmp_path")
@run_async
async def test_config_found_is_saved() -> None:
    config = service([CONFIG_TEXT]).model_copy(
        update={
            "saver": ConfigSaverSequence(
                savers=(FileConfigSaver(path=Path("config.json")),)
            )
        }
    )

    await config.load_alerts()

    assert (
        await FileConfigGetter(path=Path("config.json")).get_config() == CONFIG
    )
