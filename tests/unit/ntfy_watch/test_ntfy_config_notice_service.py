import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, InstanceOf

from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.notification.ntfy import NtfyNotificationService
from train_ticket_prices.ntfy_watch import (
    NtfyConfigNoticeService,
    NtfyTopicReader,
)

VALID_LINE = (
    "warszawa-centralna->krakow-glowny;2099-11-23T06:00->2099-11-23T12:00;50"
)
INVALID_LINE = "nowhere->krakow-glowny;2026-11-23T06:00;50"
OTHER_INVALID_LINE = "warszawa-centralna->krakow-glowny;2026-11-23T06:00;abc"
FORMAT_HELP = (
    "Send each alert as origin->destination;start->end;max_price_in_PLN, "
    "separated with spaced, for example:\n"
    "warszawa-centralna->krakow-glowny;2026-11-23T06:00->2026-11-23T12:00;50"
)
NOTICE = (
    "Price watch notice: the newest config message is invalid, so the "
    "previous config stays in use.\n"
    f"Message: {INVALID_LINE}\n"
    "Error: 'nowhere' is not a valid Station\n"
    f"{FORMAT_HELP}"
)
OTHER_NOTICE = (
    "Price watch notice: the newest config message is invalid, so the "
    "previous config stays in use.\n"
    f"Message: {OTHER_INVALID_LINE}\n"
    "Error: [<class 'decimal.ConversionSyntax'>]\n"
    f"{FORMAT_HELP}"
)


class FakeNtfy(BaseModel):
    """Serves `messages` as the topic. Posts are recorded and added to it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    messages: list[str]
    read_status: int = 200
    posts: list[InstanceOf[httpx.Request]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            self.posts.append(request)
            self.messages.append(request.content.decode())
            return httpx.Response(200)
        return self._read()

    def _read(self) -> httpx.Response:
        body = "\n".join(
            json.dumps({"event": "message", "message": message})
            for message in self.messages
        )
        return httpx.Response(self.read_status, text=body)


def service_for(ntfy: FakeNtfy) -> NtfyConfigNoticeService:
    client = httpx.AsyncClient(transport=httpx.MockTransport(ntfy.handle))
    return NtfyConfigNoticeService(
        reader=NtfyTopicReader(topic="trains", client=client),
        notifier=NtfyNotificationService(topic="trains", client=client),
    )


def bodies(ntfy: FakeNtfy) -> list[str]:
    return [request.content.decode() for request in ntfy.posts]


@pytest.mark.unit
@run_async
async def test_invalid_newest_config_posts_the_notice() -> None:
    ntfy = FakeNtfy(messages=(VALID_LINE, INVALID_LINE))

    await service_for(ntfy).notify(())

    assert bodies(ntfy) == [NOTICE]


@pytest.mark.unit
@run_async
async def test_notice_is_posted_to_the_notifier_topic_with_a_title() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))

    await service_for(ntfy).notify(())

    assert [str(post.url) for post in ntfy.posts] == ["https://ntfy.sh/trains"]
    assert [post.headers["Title"] for post in ntfy.posts] == [
        "Price watch config"
    ]


@pytest.mark.unit
@run_async
async def test_notice_already_in_history_is_not_posted_again() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))

    await service_for(ntfy).notify((NOTICE,))

    assert bodies(ntfy) == []


@pytest.mark.unit
@run_async
async def test_other_notice_in_history_does_not_block_this_one() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))

    await service_for(ntfy).notify((OTHER_NOTICE,))

    assert bodies(ntfy) == [NOTICE]


@pytest.mark.unit
@run_async
async def test_valid_newest_config_posts_nothing() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE, VALID_LINE))

    await service_for(ntfy).notify(())

    assert bodies(ntfy) == []


@pytest.mark.unit
@run_async
async def test_no_config_message_posts_nothing() -> None:
    ntfy = FakeNtfy(messages=("hello",))

    await service_for(ntfy).notify(())

    assert bodies(ntfy) == []


@pytest.mark.unit
@run_async
async def test_notice_on_the_topic_is_not_read_as_config() -> None:
    ntfy = FakeNtfy(messages=(NOTICE,))

    await service_for(ntfy).notify(())

    assert bodies(ntfy) == []


@pytest.mark.unit
@run_async
async def test_unreadable_config_posts_nothing() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,), read_status=500)

    await service_for(ntfy).notify(())

    assert bodies(ntfy) == []


@pytest.mark.unit
@run_async
async def test_second_run_does_not_repeat_the_notice() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))
    service = service_for(ntfy)

    await service.notify(tuple(ntfy.messages))
    await service.notify(tuple(ntfy.messages))

    assert bodies(ntfy) == [NOTICE]


@pytest.mark.unit
@run_async
async def test_new_invalid_config_after_a_notice_gets_a_new_notice() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))
    service = service_for(ntfy)
    await service.notify(tuple(ntfy.messages))

    ntfy.messages.append(OTHER_INVALID_LINE)
    await service.notify(tuple(ntfy.messages))

    assert bodies(ntfy) == [NOTICE, OTHER_NOTICE]


@pytest.mark.unit
@run_async
async def test_valid_config_after_a_notice_posts_nothing_more() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))
    service = service_for(ntfy)
    await service.notify(tuple(ntfy.messages))

    ntfy.messages.append(VALID_LINE)
    await service.notify(tuple(ntfy.messages))

    assert bodies(ntfy) == [NOTICE]


@pytest.mark.unit
@run_async
async def test_same_invalid_config_sent_again_is_not_noticed_again() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))
    service = service_for(ntfy)
    await service.notify(tuple(ntfy.messages))

    ntfy.messages.append(INVALID_LINE)
    await service.notify(tuple(ntfy.messages))

    assert bodies(ntfy) == [NOTICE]


@pytest.mark.unit
@run_async
async def test_invalid_config_after_a_valid_one_is_noticed() -> None:
    ntfy = FakeNtfy(messages=(INVALID_LINE,))
    service = service_for(ntfy)
    await service.notify(tuple(ntfy.messages))
    ntfy.messages.append(VALID_LINE)
    await service.notify(tuple(ntfy.messages))

    ntfy.messages.append(OTHER_INVALID_LINE)
    await service.notify(tuple(ntfy.messages))

    assert bodies(ntfy) == [NOTICE, OTHER_NOTICE]
