import json

import httpx
import pytest
from pydantic import ValidationError

from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch import (
    NtfySince,
    NtfyTopicReader,
)

MESSAGE_LINES = "\n".join(
    [
        json.dumps({"event": "open"}),
        json.dumps({"event": "message", "message": "a"}),
        json.dumps({"event": "message", "message": "b"}),
        "",
        json.dumps({"event": "message", "message": "c"}),
    ]
)


def reader(
    transport: httpx.MockTransport, window: str = "12h"
) -> NtfyTopicReader:
    return NtfyTopicReader(
        topic="trains",
        window=NtfySince(window),
        client=httpx.AsyncClient(transport=transport),
    )


@pytest.mark.unit
@run_async
async def test_returns_only_message_events_oldest_first() -> None:
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(200, text=MESSAGE_LINES)
    )

    result = await reader(transport).read_messages()

    assert result == ("a", "b", "c")


@pytest.mark.unit
@run_async
async def test_requests_topic_json_polling_the_since_window() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text="")

    await reader(httpx.MockTransport(handler), "30m").read_messages()

    assert [
        (request.url.path, request.url.params["since"]) for request in seen
    ] == [("/trains/json", "30m")]


@pytest.mark.unit
@run_async
async def test_http_error_is_returned_as_value() -> None:
    result = await reader(
        httpx.MockTransport(lambda _request: httpx.Response(500))
    ).read_messages()

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_unreadable_line_is_returned_as_value() -> None:
    result = await reader(
        httpx.MockTransport(
            lambda _request: httpx.Response(200, text="not json")
        )
    ).read_messages()

    assert isinstance(result, ValueError)


@pytest.mark.unit
def test_since_accepts_all_and_any_duration() -> None:
    assert NtfySince("all").root == "all"
    assert NtfySince("8h").root == "8h"
    assert NtfySince("30m").root == "30m"


@pytest.mark.unit
@pytest.mark.parametrize("value", ["", "soon", "8", "8 h", "8hours", "-1h"])
def test_since_rejects_other_strings(value: str) -> None:
    with pytest.raises(ValidationError):
        NtfySince(value)
