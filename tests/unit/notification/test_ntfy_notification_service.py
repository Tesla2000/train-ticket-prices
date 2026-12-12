import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import psycopg
import pytest
from pydantic import BaseModel, Field, InstanceOf, ValidationError

from tests.unit.notification.test_notification_services import (
    QUOTE,
    message,
)
from tests.unit.postgres.fakes import URL
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.notification.ntfy import (
    NtfyDropKeyService,
    NtfyNotificationService,
    NtfyTopicReader,
)
from train_ticket_prices.postgres import PostgresSentStore
from train_ticket_prices.price_source import BilkomPriceQuote, PriceSourceType

DROP_COUNT = 60
MAX_BODY_BYTES = 4000
KEY = NtfyDropKeyService().extract_key(message(QUOTE))
BILKOM_QUOTE = BilkomPriceQuote.model_validate(
    QUOTE.model_dump() | {"source": PriceSourceType.BILKOM}
)
LATER_QUOTE = QUOTE.model_copy(
    update={"departure": QUOTE.departure.replace(hour=7)}
)
SPLIT_DROPS = tuple(
    QUOTE.model_copy(
        update={"departure": QUOTE.departure + timedelta(minutes=minutes)}
    )
    for minutes in range(DROP_COUNT)
)


class FakeNtfy(BaseModel):
    """Serves the history and records what is posted."""

    status: int = 200
    history: tuple[str, ...] = ()
    history_status: int = 200
    posted: list[InstanceOf[httpx.Request]] = Field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            text = "\n".join(
                json.dumps({"event": "message", "message": sent})
                for sent in self.history
            )
            return httpx.Response(self.history_status, text=text)
        self.posted.append(request)
        return httpx.Response(self.status)


def notifier(ntfy: FakeNtfy | None = None) -> NtfyNotificationService:
    handler = (ntfy or FakeNtfy()).handle
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return NtfyNotificationService(
        topic="trains",
        client=client,
        history=NtfyTopicReader(topic="trains", client=client),
    )


async def post_drops(
    drops: tuple[object, ...], status: int = 200
) -> tuple[list[httpx.Request], httpx.HTTPError | None]:
    ntfy = FakeNtfy(status=status)
    drop_notifier = notifier(ntfy)
    for drop in drops:
        await drop_notifier.notify(drop)
    return ntfy.posted, await drop_notifier.flush()


@pytest.mark.unit
def test_koleo_link_points_to_koleo_route_page() -> None:
    assert QUOTE.link() == (
        "https://koleo.pl/rozklad-pkp/warszawa-centralna/krakow-glowny/23-11-2026_06:04"
    )


@pytest.mark.unit
def test_bilkom_link_prefills_stations_and_departure() -> None:
    assert BILKOM_QUOTE.link() == (
        "https://bilkom.pl/podroz?basketKey=&carrierKeys=&trainGroupKeys="
        "&returnForOrderKey=&fromStation=Warszawa+Centralna"
        "&toStation=Krakow+Glowny&poczatkowa=Warszawa+Centralna"
        "&docelowa=Krakow+Glowny"
        "&middleStation1=&posrednia1=&posrednia1czas="
        "&middleStation2=&posrednia2=&posrednia2czas="
        "&data=231120260604&date=23%2F11%2F2026&time=06%3A04"
        "&minChangeTime=&przyjazd=false&_csrf="
    )


@pytest.mark.unit
def test_bilkom_link_matches_site_format_with_resolved_stations() -> None:
    quote = BILKOM_QUOTE.model_copy(
        update={
            "departure": BILKOM_QUOTE.departure.replace(
                month=12, day=19, hour=6, minute=32
            ),
            "origin_name": "Warszawa Centralna",
            "destination_name": "Kraków Główny",
            "origin_id": (
                "A=1@O=Warszawa Centralna@X=21003333@Y=52228888@U=55"
                "@L=5100065@B=1@p=1795781427@"
            ),
            "destination_id": (
                "A=1@O=Kraków Główny@X=19947423@Y=50067192@U=55"
                "@L=5100028@B=1@p=1795781427@"
            ),
        }
    )
    assert quote.link() == (
        "https://bilkom.pl/podroz?basketKey=&carrierKeys=&trainGroupKeys="
        "&returnForOrderKey=&fromStation=Warszawa+Centralna"
        "&toStation=Krak%C3%B3w+G%C5%82%C3%B3wny"
        "&poczatkowa=A%3D1%40O%3DWarszawa+Centralna%40X%3D21003333"
        "%40Y%3D52228888%40U%3D55%40L%3D5100065%40B%3D1%40p%3D1795781427%40"
        "&docelowa=A%3D1%40O%3DKrak%C3%B3w+G%C5%82%C3%B3wny%40X%3D19947423"
        "%40Y%3D50067192%40U%3D55%40L%3D5100028%40B%3D1%40p%3D1795781427%40"
        "&middleStation1=&posrednia1=&posrednia1czas="
        "&middleStation2=&posrednia2=&posrednia2czas="
        "&data=191220260632&date=19%2F12%2F2026&time=06%3A32"
        "&minChangeTime=&przyjazd=false&_csrf="
    )


@pytest.mark.unit
@run_async
async def test_notify_sends_nothing_until_flush() -> None:
    ntfy = FakeNtfy()
    drop_notifier = notifier(ntfy)

    await drop_notifier.notify(BILKOM_QUOTE)

    assert ntfy.posted == []


@pytest.mark.unit
@run_async
async def test_flush_posts_message_with_link_and_title() -> None:
    posted, result = await post_drops((BILKOM_QUOTE,))

    assert result is None
    assert posted[0].headers["Title"] == "Train price drop"
    assert posted[0].content.decode() == message(BILKOM_QUOTE)


@pytest.mark.unit
@run_async
async def test_flush_posts_all_queued_drops_as_one_message() -> None:
    posted, _ = await post_drops((QUOTE, LATER_QUOTE))

    assert [request.content.decode() for request in posted] == [
        f"{message(QUOTE)}\n{message(LATER_QUOTE)}"
    ]


@pytest.mark.unit
@run_async
async def test_flush_splits_drops_into_bodies_under_the_limit() -> None:
    posted, _ = await post_drops(SPLIT_DROPS)

    bodies = [request.content.decode() for request in posted]
    assert len(bodies) > 1
    assert all(len(body.encode()) <= MAX_BODY_BYTES for body in bodies)
    assert sum(body.count(" PLN (") for body in bodies) == DROP_COUNT


@pytest.mark.unit
@run_async
async def test_flush_without_drops_posts_nothing() -> None:
    posted, result = await post_drops(())

    assert result is None
    assert posted == []


@pytest.mark.unit
@run_async
async def test_flush_returns_http_error_as_value() -> None:
    _, result = await post_drops((QUOTE,), status=500)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_notify_skips_drop_already_in_sent_history() -> None:
    ntfy = FakeNtfy(history=(message(QUOTE),))
    drop_notifier = notifier(ntfy)

    await drop_notifier.notify(QUOTE)

    assert (
        drop_notifier.pending,
        await drop_notifier.flush(),
        ntfy.posted,
    ) == (
        [],
        None,
        [],
    )


@pytest.mark.unit
@run_async
async def test_notify_skips_train_already_queued_from_another_source() -> None:
    drop_notifier = notifier()
    bilkom = BilkomPriceQuote.model_validate(
        QUOTE.model_dump()
        | {"source": PriceSourceType.BILKOM, "price_pln": Decimal(41)}
    )

    await drop_notifier.notify(QUOTE)
    await drop_notifier.notify(bilkom)

    assert drop_notifier.pending == [QUOTE]


@pytest.mark.unit
@run_async
async def test_history_skips_every_line_of_combined_messages() -> None:
    combined = f"{message(QUOTE)}\n{message(LATER_QUOTE)}"
    drop_notifier = notifier(FakeNtfy(history=(combined,)))

    await drop_notifier.notify(QUOTE)
    await drop_notifier.notify(LATER_QUOTE)

    assert drop_notifier.pending == []


@pytest.mark.unit
@run_async
async def test_unreadable_history_skips_every_drop() -> None:
    ntfy = FakeNtfy(history_status=500)
    drop_notifier = notifier(ntfy)

    await drop_notifier.notify(QUOTE)
    await drop_notifier.notify(LATER_QUOTE)

    assert (
        drop_notifier.pending,
        await drop_notifier.flush(),
        ntfy.posted,
    ) == (
        [],
        None,
        [],
    )


def sent_notifier(ntfy: FakeNtfy | None = None) -> NtfyNotificationService:
    handler = (ntfy or FakeNtfy()).handle
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return NtfyNotificationService(
        topic="trains",
        client=client,
        history=PostgresSentStore(url=URL),
    )


@pytest.mark.unit
def test_notifier_needs_history() -> None:
    with pytest.raises(ValidationError):
        NtfyNotificationService(topic="trains")


@pytest.mark.unit
def test_history_config_picks_topic_reader_or_sent_store() -> None:
    topic_history = NtfyNotificationService.model_validate(
        {"topic": "trains", "history": {"topic": "trains"}}
    )
    sent_history = NtfyNotificationService.model_validate(
        {"topic": "trains", "history": {"url": URL}}
    )

    assert isinstance(topic_history.history, NtfyTopicReader)
    assert isinstance(sent_history.history, PostgresSentStore)


@pytest.mark.unit
@run_async
async def test_sent_store_skips_drop_already_sent() -> None:
    drop_notifier = sent_notifier()
    read_messages = AsyncMock(return_value=(message(QUOTE),))

    with patch.object(PostgresSentStore, "read_messages", read_messages):
        await drop_notifier.notify(QUOTE)

    assert drop_notifier.pending == []


@pytest.mark.unit
@run_async
async def test_sent_store_records_keys_of_each_posted_batch() -> None:
    ntfy = FakeNtfy()
    drop_notifier = sent_notifier(ntfy)
    read_messages = AsyncMock(return_value=())
    record_sent = AsyncMock(return_value=None)

    with (
        patch.object(PostgresSentStore, "read_messages", read_messages),
        patch.object(PostgresSentStore, "record_sent", record_sent),
    ):
        await drop_notifier.notify(QUOTE)
        result = await drop_notifier.flush()

    assert result is None
    assert len(ntfy.posted) == 1
    record_sent.assert_awaited_once_with(tuple(message(QUOTE).splitlines()))


@pytest.mark.unit
@run_async
async def test_unrecorded_batch_is_still_posted() -> None:
    ntfy = FakeNtfy()
    drop_notifier = sent_notifier(ntfy)
    read_messages = AsyncMock(return_value=())
    record_sent = AsyncMock(return_value=psycopg.OperationalError("down"))

    with (
        patch.object(PostgresSentStore, "read_messages", read_messages),
        patch.object(PostgresSentStore, "record_sent", record_sent),
    ):
        await drop_notifier.notify(QUOTE)
        result = await drop_notifier.flush()

    assert result is None
    assert len(ntfy.posted) == 1


@pytest.mark.unit
@run_async
async def test_unreadable_sent_store_skips_every_drop() -> None:
    ntfy = FakeNtfy()
    drop_notifier = sent_notifier(ntfy)
    read_messages = AsyncMock(return_value=psycopg.OperationalError("down"))

    with patch.object(PostgresSentStore, "read_messages", read_messages):
        await drop_notifier.notify(QUOTE)

    assert drop_notifier.pending == []
    assert await drop_notifier.flush() is None
    assert ntfy.posted == []
