import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field

from tests.unit.price_source.fixtures import (
    ALERT,
    KOLEO_CONNECTIONS,
    KOLEO_STATIONS,
    json_response,
    run_async,
)
from train_ticket_prices.price_source import KoleoPriceSourceService

HTTP_OK = 200
SEARCH_PAGES = 2


class KoleoStub(BaseModel):
    """Serves canned Koleo station, search and price responses."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    search: object = KOLEO_CONNECTIONS
    stations: object = KOLEO_STATIONS
    stations_status: int = HTTP_OK
    search_status: int = HTTP_OK
    price_status: int = HTTP_OK
    searches: list[str] = Field(default_factory=list)

    def build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self._respond))

    def _respond(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/stations"):
            return self._stations_response()
        if request.url.path.endswith("/eol_connections/search"):
            return self._search_response(request)
        return self._price_response()

    def _stations_response(self) -> httpx.Response:
        if self.stations_status != HTTP_OK:
            return httpx.Response(self.stations_status)
        return json_response(self.stations)

    def _search_response(self, request: httpx.Request) -> httpx.Response:
        self.searches.append(request.content.decode())
        if self.search_status != HTTP_OK:
            return httpx.Response(self.search_status)
        return json_response(self.search)

    def _price_response(self) -> httpx.Response:
        if self.price_status != HTTP_OK:
            return httpx.Response(self.price_status)
        return json_response({"price": "45.5", "purchasable": True})


@pytest.mark.unit
@run_async
async def test_returns_quotes_within_departure_range() -> None:
    service = KoleoPriceSourceService(client=KoleoStub().build_client())

    quotes = await service.fetch_quotes(ALERT)

    assert [(quote.train_label, str(quote.price_pln)) for quote in quotes] == [
        ("IC 1320", "45.5")
    ]


@pytest.mark.unit
@run_async
async def test_unknown_station_returns_no_quotes() -> None:
    stub = KoleoStub(stations=KOLEO_STATIONS[1:])
    service = KoleoPriceSourceService(client=stub.build_client())

    assert await service.fetch_quotes(ALERT) == ()


@pytest.mark.unit
@run_async
async def test_http_failure_is_returned_as_value() -> None:
    stub = KoleoStub(stations_status=500)
    service = KoleoPriceSourceService(client=stub.build_client())

    result = await service.fetch_quotes(ALERT)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_search_failure_is_returned_as_value() -> None:
    stub = KoleoStub(search_status=400)
    service = KoleoPriceSourceService(client=stub.build_client())

    result = await service.fetch_quotes(ALERT)

    assert isinstance(result, httpx.HTTPError)


@pytest.mark.unit
@run_async
async def test_search_pages_until_no_new_connections() -> None:
    stub = KoleoStub(search=KOLEO_CONNECTIONS[:1])
    service = KoleoPriceSourceService(client=stub.build_client())

    await service.fetch_quotes(ALERT)

    assert len(stub.searches) == SEARCH_PAGES
    assert stub.searches[1].startswith(
        '{"start_id":33605,"end_id":80416,"departure_after":"2026-11-23T06:04:00"'
    )


@pytest.mark.unit
@run_async
async def test_failed_price_request_drops_that_connection() -> None:
    stub = KoleoStub(search=KOLEO_CONNECTIONS[:1], price_status=500)
    service = KoleoPriceSourceService(client=stub.build_client())

    assert await service.fetch_quotes(ALERT) == ()
