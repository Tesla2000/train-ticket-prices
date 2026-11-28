import json

import httpx
import pytest

from tests.unit.ntfy_watch.configs import CONFIG, CONFIG_TEXT
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch import NtfyTopicReader
from train_ticket_prices.ntfy_watch.config_getter import (
    NtfyMessageConfigGetter,
)


def getter(messages: list[str]) -> NtfyMessageConfigGetter:
    body = "\n".join(
        json.dumps({"event": "message", "message": message})
        for message in messages
    )
    return NtfyMessageConfigGetter(
        reader=NtfyTopicReader(
            topic="trains",
            client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda _request: httpx.Response(200, text=body)
                )
            ),
        )
    )


@pytest.mark.unit
@run_async
async def test_newest_message_with_semicolon_is_the_config() -> None:
    config = await getter(
        [
            "wroclaw-glowny->lodz-kaliska;2026-11-24T06:00;40",
            f"\n  \n{CONFIG_TEXT}\n\n",
            "wroclaw-glowny -> lodz-kaliska 23.11 06:04 X: 20 PLN (koleo)",
        ]
    ).get_config()

    assert config == CONFIG


@pytest.mark.unit
@run_async
async def test_no_message_with_semicolon_means_no_config() -> None:
    assert await getter(["drop"]).get_config() is None


@pytest.mark.unit
@run_async
async def test_invalid_message_is_returned_as_value() -> None:
    config = await getter(
        ["nowhere->lodz-kaliska;2026-11-23T06:00;30"]
    ).get_config()

    assert isinstance(config, ValueError)
