from collections.abc import Iterator
from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from tests.unit.price_source.fixtures import ALERT, json_response, run_async
from train_ticket_prices.price_source import BilkomPriceSourceService

TRIP_HTML = (
    '<li class="el" data-id="7" data-trip-id="trip-1">'
    '<div class="carrier-metadata" '
    'data-partoftrip="1|821452|0|51|23112026" data-number="1320" '
    'data-carrierId="IC" data-startDate="23-11-2026 06:04 CET" '
    'data-arrivaldate="23-11-2026 09:56 CET" data-departure="5100065" '
    'data-arrival="5100028" data-stations="5100065;5100028" '
    'data-partoftripobj="{&quot;id&quot;:&quot;1&quot;}"></div>'
    "</li>"
)
STATIONS = {"stations": [{"id": "A=1@O=Warszawa Centralna"}]}
HTTP_OK = 200
DEFAULT_PRICE = {"id": "7", "tripId": "trip-1", "totalPrice": 4550}
UPSTREAM_ERROR_PRICE = {
    "id": "7",
    "tripId": "trip-1",
    "totalPrice": 0,
    "errorMessages": ["upstream"],
}

pytestmark = pytest.mark.usefixtures("no_retry_delay")


@pytest.fixture
def no_retry_delay() -> Iterator[None]:
    with patch(
        "train_ticket_prices.price_source.bilkom._bilkom_price_source_service"
        ".RETRY_DELAY_SECONDS",
        0,
    ):
        yield


class BilkomStub(BaseModel):
    """Serves canned Bilkom station, trip and price responses."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    page: str = TRIP_HTML
    prices: list[dict[str, object]] = Field(
        default_factory=lambda: [DEFAULT_PRICE]
    )
    price_status: int = HTTP_OK
    upstream_failures: int = 0
    _price_calls: int = PrivateAttr(default=0)

    def build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._respond))

    def _respond(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/stacje/szukaj":
            return json_response(STATIONS)
        if request.url.path == "/podroz":
            return httpx.Response(200, text=self.page)
        return self._price_response()

    def _price_response(self) -> httpx.Response:
        self._price_calls += 1
        if self._price_calls <= self.upstream_failures:
            return json_response({"journeyPrices": [UPSTREAM_ERROR_PRICE]})
        if self.price_status != HTTP_OK:
            return httpx.Response(self.price_status)
        return json_response({"journeyPrices": self.prices})


@pytest.mark.unit
@run_async
async def test_parses_trips_and_converts_grosze_to_pln() -> None:
    service = BilkomPriceSourceService(client=BilkomStub().build_client())

    quotes = await service.fetch_quotes(ALERT)

    assert [(quote.price_pln, quote.train_label) for quote in quotes] == [
        (Decimal("45.50"), "1320")
    ]


@pytest.mark.unit
@run_async
async def test_station_search_failure_is_returned_as_value() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await BilkomPriceSourceService(client=client).fetch_quotes(ALERT)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_destination_station_search_failure_is_returned_as_value() -> (
    None
):
    responses = iter([json_response(STATIONS), httpx.Response(503)])

    def handler(_request: httpx.Request) -> httpx.Response:
        return next(responses)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await BilkomPriceSourceService(client=client).fetch_quotes(ALERT)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_unknown_station_name_returns_no_quotes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/stacje/szukaj":
            return json_response({"stations": []})
        return httpx.Response(200, text="")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await BilkomPriceSourceService(client=client).fetch_quotes(ALERT)

    assert result == ()


@pytest.mark.unit
@run_async
async def test_trips_page_failure_is_returned_as_value() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/stacje/szukaj":
            return json_response(STATIONS)
        return httpx.Response(500)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))

    result = await BilkomPriceSourceService(client=client).fetch_quotes(ALERT)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_trip_without_offered_trains_is_skipped() -> None:
    page = '<li class="el" data-trip-id="trip-1"></li>'
    service = BilkomPriceSourceService(
        client=BilkomStub(page=page).build_client()
    )

    assert await service.fetch_quotes(ALERT) == ()


@pytest.mark.unit
@run_async
async def test_bus_leg_without_train_data_is_ignored() -> None:
    bus_leg = (
        '<div class="carrier-metadata walk" data-carrierId="HAFAS_NO_TRAIN" '
        'data-startDate="23-11-2026 07:00 CET" data-departure="5100065" '
        'data-arrival="5100028" data-stations="5100065;5100028"></div>'
    )
    page = TRIP_HTML.replace("</li>", f"{bus_leg}</li>")
    service = BilkomPriceSourceService(
        client=BilkomStub(page=page).build_client()
    )

    quotes = await service.fetch_quotes(ALERT)

    assert [quote.train_label for quote in quotes] == ["1320"]


@pytest.mark.unit
@run_async
async def test_price_request_failure_yields_no_quote() -> None:
    service = BilkomPriceSourceService(
        client=BilkomStub(price_status=500).build_client()
    )

    assert await service.fetch_quotes(ALERT) == ()


@pytest.mark.unit
@run_async
async def test_zero_price_with_error_message_is_dropped() -> None:
    prices = [{**UPSTREAM_ERROR_PRICE, "totalPrice": 0}]
    service = BilkomPriceSourceService(
        client=BilkomStub(prices=prices).build_client()
    )

    assert await service.fetch_quotes(ALERT) == ()


@pytest.mark.unit
@run_async
async def test_retries_price_request_after_upstream_error() -> None:
    service = BilkomPriceSourceService(
        client=BilkomStub(upstream_failures=1).build_client()
    )

    quotes = await service.fetch_quotes(ALERT)

    assert [quote.price_pln for quote in quotes] == [Decimal("45.50")]
