from unittest.mock import AsyncMock, patch

import httpx
import pytest
from pydantic import BaseModel, InstanceOf

from tests.unit.notification.test_notification_services import QUOTE
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.git_state import GitCommandError, NoMatchStore
from train_ticket_prices.notification.ntfy import (
    NtfyNoMatchNotificationService,
)

TITLE = "Nothing found"
MESSAGE = "nothing below"
STATUS_ERROR = 500


class Ntfy(BaseModel):
    status: int = 200
    posted: list[InstanceOf[httpx.Request]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.posted.append(request)
        return httpx.Response(self.status)

    def bodies(self) -> list[str]:
        return [request.content.decode() for request in self.posted]


def notifier_for(ntfy: Ntfy) -> NtfyNoMatchNotificationService:
    client = httpx.AsyncClient(transport=httpx.MockTransport(ntfy.handle))
    return NtfyNoMatchNotificationService(
        topic="trains", title=TITLE, message=MESSAGE, client=client
    )


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_flush_without_a_drop_posts_the_message_and_records_it() -> None:
    ntfy = Ntfy()

    await notifier_for(ntfy).flush()

    assert ntfy.bodies() == [MESSAGE]
    assert ntfy.posted[0].headers["Title"] == TITLE
    assert await NoMatchStore().load_notified() is True


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_flush_with_a_drop_posts_nothing() -> None:
    ntfy = Ntfy()
    notifier = notifier_for(ntfy)

    await notifier.notify(QUOTE)
    await notifier.flush()

    assert ntfy.posted == []
    assert await NoMatchStore().load_notified() is False


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_message_already_posted_is_not_posted_again() -> None:
    await notifier_for(Ntfy()).flush()
    ntfy = Ntfy()

    await notifier_for(ntfy).flush()

    assert ntfy.posted == []


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_drop_clears_the_record_so_the_next_empty_run_posts() -> None:
    await notifier_for(Ntfy()).flush()
    dropping = notifier_for(Ntfy())
    await dropping.notify(QUOTE)
    await dropping.flush()
    ntfy = Ntfy()

    await notifier_for(ntfy).flush()

    assert ntfy.bodies() == [MESSAGE]


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_drop_is_forgotten_after_flush() -> None:
    ntfy = Ntfy()
    notifier = notifier_for(ntfy)
    await notifier.notify(QUOTE)
    await notifier.flush()

    await notifier.flush()

    assert ntfy.bodies() == [MESSAGE]


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_failed_post_is_not_recorded() -> None:
    await notifier_for(Ntfy(status=STATUS_ERROR)).flush()

    assert await NoMatchStore().load_notified() is False


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_unreadable_record_sends_nothing() -> None:
    ntfy = Ntfy()

    with patch.object(
        NoMatchStore,
        NoMatchStore.load_notified.__name__,
        AsyncMock(return_value=GitCommandError(1, "git")),
    ):
        await notifier_for(ntfy).flush()

    assert ntfy.posted == []


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_unsaved_record_is_logged_not_raised() -> None:
    ntfy = Ntfy()

    with patch.object(
        NoMatchStore,
        NoMatchStore.save_notified.__name__,
        AsyncMock(return_value=GitCommandError(1, "git")),
    ):
        await notifier_for(ntfy).flush()

    assert len(ntfy.posted) == 1
