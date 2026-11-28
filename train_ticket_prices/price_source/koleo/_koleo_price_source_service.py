import asyncio
from datetime import datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field, InstanceOf, ValidationError

from train_ticket_prices.models import DepartureRange, PriceAlert
from train_ticket_prices.price_source._price_quote import PriceQuote
from train_ticket_prices.price_source.koleo._koleo_price_quote import (
    KoleoPriceQuote,
)
from train_ticket_prices.price_source.types import PriceSourceType
from train_ticket_prices.stations import Station

BASE_URL = "https://api.koleo.pl/v2/main"
HEADERS = {
    "X-KOLEO-Version": "2",
    "X-KOLEO-Client": "Nuxt-ef331c2",
    "Accept": "application/json",
}
SEARCH_HEADERS = {**HEADERS, "Accept-EOL-Response-Version": "2"}
WARSAW = ZoneInfo("Europe/Warsaw")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"


class _KoleoStation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    id: int
    name_slug: str


class _KoleoLeg(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    train_full_name: str = ""


class _KoleoConnection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    uuid: str
    departure: datetime
    legs: tuple[_KoleoLeg, ...]


class _KoleoPrice(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    price: Decimal
    purchasable: bool


class _KoleoRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_id: int
    end_id: int


class _KoleoCrawl(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    route: _KoleoRoute
    window: DepartureRange
    after: datetime
    found: tuple[_KoleoConnection, ...] = ()
    done: bool = False


class _PricedConnection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    connection: _KoleoConnection
    price: _KoleoPrice


class KoleoPriceSourceService(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[PriceSourceType.KOLEO] = PriceSourceType.KOLEO
    client: InstanceOf[httpx.AsyncClient] = Field(
        exclude=True, default_factory=httpx.AsyncClient
    )

    async def fetch_quotes(
        self, alert: PriceAlert
    ) -> tuple[PriceQuote, ...] | httpx.HTTPError | ValidationError:
        connections = await self._departing_connections(alert)
        if not isinstance(connections, tuple):
            return connections
        return await self._priced_quotes(alert, connections)

    async def _departing_connections(
        self, alert: PriceAlert
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        stations = await self._stations()
        if not isinstance(stations, tuple):
            return stations
        return await self._connections_on(alert, stations)

    async def _connections_on(
        self, alert: PriceAlert, stations: tuple[_KoleoStation, ...]
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        route = self._route(alert, stations)
        if route is None:
            return ()
        return await self._within(alert, route)

    async def _within(
        self, alert: PriceAlert, route: _KoleoRoute
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        connections = await self._connections(route, alert.departure)
        if not isinstance(connections, tuple):
            return connections
        return tuple(
            connection
            for connection in connections
            if alert.departure.contains(self._local(connection.departure))
        )

    async def _priced_quotes(
        self, alert: PriceAlert, connections: tuple[_KoleoConnection, ...]
    ) -> tuple[PriceQuote, ...]:
        prices = await asyncio.gather(
            *(self._price(connection.uuid) for connection in connections)
        )
        priced = tuple(
            _PricedConnection(connection=connection, price=price)
            for connection, price in zip(connections, prices, strict=True)
            if isinstance(price, _KoleoPrice) and price.purchasable
        )
        return tuple(self._quote(alert, item) for item in priced)

    async def _stations(
        self,
    ) -> tuple[_KoleoStation, ...] | httpx.HTTPError | ValidationError:
        try:
            response = await self.client.get(
                f"{BASE_URL}/stations", headers=HEADERS
            )
            response.raise_for_status()
            return tuple(
                _KoleoStation.model_validate(item) for item in response.json()
            )
        except (httpx.HTTPError, ValidationError) as error:
            return error

    async def _connections(
        self, route: _KoleoRoute, window: DepartureRange
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        return await self._crawl(
            _KoleoCrawl(route=route, window=window, after=window.start)
        )

    async def _crawl(
        self, crawl: _KoleoCrawl
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        advanced = await self._advance(crawl)
        if not isinstance(advanced, _KoleoCrawl):
            return advanced
        return advanced.found if advanced.done else await self._crawl(advanced)

    async def _advance(
        self, crawl: _KoleoCrawl
    ) -> _KoleoCrawl | httpx.HTTPError | ValidationError:
        page = await self._search(crawl.route, crawl.after)
        if not isinstance(page, tuple):
            return page
        return self._absorb(crawl, page)

    @staticmethod
    def _absorb(
        crawl: _KoleoCrawl, page: tuple[_KoleoConnection, ...]
    ) -> _KoleoCrawl:
        known = {connection.uuid for connection in crawl.found}
        fresh = tuple(
            connection for connection in page if connection.uuid not in known
        )
        if not fresh:
            return crawl.model_copy(update={"done": True})
        last = max(KoleoPriceSourceService._local(c.departure) for c in fresh)
        return _KoleoCrawl(
            route=crawl.route,
            window=crawl.window,
            after=last,
            found=(*crawl.found, *fresh),
            done=last >= crawl.window.end,
        )

    async def _search(
        self, route: _KoleoRoute, after: datetime
    ) -> tuple[_KoleoConnection, ...] | httpx.HTTPError | ValidationError:
        try:
            response = await self.client.post(
                f"{BASE_URL}/eol_connections/search",
                headers=SEARCH_HEADERS,
                json={
                    "start_id": route.start_id,
                    "end_id": route.end_id,
                    "departure_after": after.strftime(TIME_FORMAT),
                    "only_direct": False,
                },
            )
            response.raise_for_status()
            return tuple(
                _KoleoConnection.model_validate(item)
                for item in response.json()
            )
        except (httpx.HTTPError, ValidationError) as error:
            return error

    async def _price(
        self, uuid: str
    ) -> _KoleoPrice | httpx.HTTPError | ValidationError:
        try:
            response = await self.client.get(
                f"{BASE_URL}/eol_connections/{uuid}/price",
                headers=SEARCH_HEADERS,
            )
            response.raise_for_status()
            return _KoleoPrice.model_validate(response.json())
        except (httpx.HTTPError, ValidationError) as error:
            return error

    def _quote(
        self, alert: PriceAlert, priced: _PricedConnection
    ) -> KoleoPriceQuote:
        return KoleoPriceQuote(
            origin=alert.origin,
            destination=alert.destination,
            departure=self._local(priced.connection.departure),
            train_label=priced.connection.legs[0].train_full_name,
            price_pln=priced.price.price,
        )

    @staticmethod
    def _route(
        alert: PriceAlert, stations: tuple[_KoleoStation, ...]
    ) -> _KoleoRoute | None:
        start_id = KoleoPriceSourceService._station_id(stations, alert.origin)
        end_id = KoleoPriceSourceService._station_id(
            stations, alert.destination
        )
        if start_id is None or end_id is None:
            return None
        return _KoleoRoute(start_id=start_id, end_id=end_id)

    @staticmethod
    def _station_id(
        stations: tuple[_KoleoStation, ...], station: Station
    ) -> int | None:
        return next(
            (
                found.id
                for found in stations
                if station.value
                in {found.name_slug, f"{found.name_slug}-{found.id}"}
            ),
            None,
        )

    @staticmethod
    def _local(moment: datetime) -> datetime:
        return moment.astimezone(WARSAW)
