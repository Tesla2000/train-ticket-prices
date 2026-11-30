from datetime import timedelta
from decimal import Decimal

import httpx
import pytest

from tests.unit.notification.test_notification_services import (
    QUOTE,
    key,
    message,
)
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.notification.ntfy import (
    NtfyNotificationFactory,
    NtfyNotificationService,
)
from train_ticket_prices.price_source import BilkomPriceQuote, PriceSourceType

DROP_COUNT = 60
MAX_BODY_BYTES = 4000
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


def notifier(
    status: int = 200, posted: list[httpx.Request] | None = None
) -> NtfyNotificationService:
    def handler(request: httpx.Request) -> httpx.Response:
        if posted is not None:
            posted.append(request)
        return httpx.Response(status)

    return NtfyNotificationService(
        topic="trains",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


async def post_drops(
    drops: tuple[object, ...], status: int = 200
) -> tuple[list[httpx.Request], httpx.HTTPError | None]:
    posted: list[httpx.Request] = []
    drop_notifier = notifier(status=status, posted=posted)
    for drop in drops:
        await drop_notifier.notify(drop)
    return posted, await drop_notifier.flush()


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
    posted: list[httpx.Request] = []
    drop_notifier = notifier(posted=posted)

    await drop_notifier.notify(BILKOM_QUOTE)

    assert posted == []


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
    posted: list[httpx.Request] = []
    drop_notifier = notifier(posted=posted).model_copy(
        update={"sent": frozenset({key(message(QUOTE))})}
    )

    await drop_notifier.notify(QUOTE)

    assert (drop_notifier.pending, await drop_notifier.flush(), posted) == (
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
def test_history_skips_every_line_of_combined_messages() -> None:
    combined = f"{message(QUOTE)}\n{message(LATER_QUOTE)}"

    drop_notifier = NtfyNotificationFactory(notifier=notifier()).create(
        (combined,)
    )

    assert key(message(QUOTE)) in drop_notifier.sent
    assert key(message(LATER_QUOTE)) in drop_notifier.sent
