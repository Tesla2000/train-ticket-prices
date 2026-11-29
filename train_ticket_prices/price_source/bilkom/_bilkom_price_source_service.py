import asyncio
import html
import json
import re
from datetime import datetime
from decimal import Decimal
from itertools import starmap
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    InstanceOf,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from train_ticket_prices.models import PriceAlert
from train_ticket_prices.price_source._price_quote import PriceQuote
from train_ticket_prices.price_source.bilkom._bilkom_price_quote import (
    BilkomPriceQuote,
)
from train_ticket_prices.price_source.types import PriceSourceType
from train_ticket_prices.stations import Station

BASE_URL = "https://bilkom.pl"
BROWSER_HEADERS = {
    "Referer": f"{BASE_URL}/podroz",
    "X-Requested-With": "XMLHttpRequest",
    "Content-Type": "application/json",
}
WARSAW = ZoneInfo("Europe/Warsaw")
TRIPS_PER_REQUEST = 4
ATTEMPTS = 3
RETRY_DELAY_SECONDS = 2.0
DEPARTURE_QUERY_FORMAT = "%d%m%Y%H%M"
DEPARTURE_FORMAT = "%d-%m-%Y %H:%M CET"
TRIP_PATTERN = re.compile(r'<li class="el"([^>]*)>(.*?)</li>', re.DOTALL)
ATTRIBUTE_PATTERN = re.compile(r'(data-[a-zA-Z-]+)="([^"]*)"')
METADATA_PATTERN = re.compile(r"<[^>]*carrier-metadata[^>]*>")


class _BilkomStation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    id: str
    name: str = ""


class _BilkomStationSearch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    stations: tuple[_BilkomStation, ...]


class _BilkomAttributes(BaseModel):
    """Raw HTML attributes: keys lowercased, values unescaped."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def normalize_attributes(cls, data: dict[str, str]) -> dict[str, str]:
        return {
            key.lower(): html.unescape(value) for key, value in data.items()
        }


class _BilkomTripTag(_BilkomAttributes):
    id: str = Field(default="1", validation_alias="data-id")
    trip_id: str = Field(validation_alias="data-trip-id")


class _BilkomCode(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    hafas_id: str = Field(alias="hafasId")


class _BilkomCarrier(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    short_name: str = Field(alias="shortName")


class _BilkomTrainTag(_BilkomAttributes):
    partoftrip: str = Field(validation_alias="data-partoftrip")
    partoftripobj: str = Field(validation_alias="data-partoftripobj")
    number: str = Field(validation_alias="data-number")
    carrierid: str = Field(validation_alias="data-carrierid")
    startdate: str = Field(validation_alias="data-startdate")
    arrivaldate: str = Field(validation_alias="data-arrivaldate")
    departure: str = Field(validation_alias="data-departure")
    arrival: str = Field(validation_alias="data-arrival")
    stations: str = Field(default="", validation_alias="data-stations")


class _BilkomWalkTag(_BilkomAttributes):
    """Bus or walking leg: carries no train data."""

    carrierid: Literal["HAFAS_NO_TRAIN"] = Field(
        validation_alias="data-carrierid"
    )


AnyBilkomMetadataTag = _BilkomTrainTag | _BilkomWalkTag


_BILKOM_METADATA_TAG = TypeAdapter(AnyBilkomMetadataTag)


class _BilkomOfferedTrain(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True
    )

    part_of_trip_id: str = Field(alias="partOfTripId")
    part_of_trip: object = Field(alias="partOfTrip")
    train_number: str = Field(alias="trainNumber")
    carrier: _BilkomCarrier
    departure_date: str = Field(alias="departureDate")
    arrival_date: str = Field(alias="arrivalDate")
    departure_station_code: _BilkomCode = Field(alias="departureStationCode")
    arrival_station_code: _BilkomCode = Field(alias="arrivalStationCode")
    station_ids: tuple[str, ...] = Field(alias="stationIds")
    departure: datetime = Field(exclude=True)


class _BilkomTrip(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True
    )

    id: str
    trip_id: str = Field(alias="tripId")
    offered_trains: tuple[_BilkomOfferedTrain, ...] = Field(
        alias="offeredTrains"
    )


class _BilkomJourneyRequest(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", populate_by_name=True
    )

    journey_prices: tuple[_BilkomTrip, ...] = Field(alias="journeyPrices")


class _BilkomPrice(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="ignore", populate_by_name=True
    )

    id: str
    trip_id: str = Field(alias="tripId")
    total_price: int = Field(alias="totalPrice")
    error_messages: tuple[str, ...] | None = Field(
        default=None, alias="errorMessages"
    )


class _BilkomPriceResponse(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="ignore", populate_by_name=True
    )

    journey_prices: tuple[_BilkomPrice, ...] = Field(alias="journeyPrices")


class _BilkomRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    origin_station: Station
    destination_station: Station
    origin: _BilkomStation
    destination: _BilkomStation


class _PricedTrip(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    trip: _BilkomTrip
    price: _BilkomPrice


class BilkomPriceSourceService(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[PriceSourceType.BILKOM] = PriceSourceType.BILKOM
    client: InstanceOf[httpx.AsyncClient] = Field(
        exclude=True, default_factory=httpx.AsyncClient
    )

    async def fetch_quotes(
        self, alert: PriceAlert
    ) -> tuple[PriceQuote, ...] | httpx.HTTPError | ValidationError:
        route = await self._route(alert)
        if not isinstance(route, _BilkomRoute):
            return route
        trips = await self._trips_from(alert, route)
        if not isinstance(trips, tuple):
            return trips
        return await self._priced_quotes(route, trips)

    async def _trips_from(
        self, alert: PriceAlert, route: _BilkomRoute
    ) -> tuple[_BilkomTrip, ...] | httpx.HTTPError:
        trips = await self._trips(alert, route)
        if not isinstance(trips, tuple):
            return trips
        return tuple(
            trip
            for trip in trips
            if alert.departure.contains(trip.offered_trains[0].departure)
        )

    async def _route(
        self, alert: PriceAlert
    ) -> _BilkomRoute | httpx.HTTPError | ValidationError:
        origin = await self._find_station(alert.origin)
        if not isinstance(origin, _BilkomStation):
            return origin
        return await self._route_from(alert, origin)

    async def _route_from(
        self, alert: PriceAlert, origin: _BilkomStation
    ) -> _BilkomRoute | httpx.HTTPError | ValidationError:
        destination = await self._find_station(alert.destination)
        if not isinstance(destination, _BilkomStation):
            return destination
        return _BilkomRoute(
            origin_station=alert.origin,
            destination_station=alert.destination,
            origin=origin,
            destination=destination,
        )

    async def _priced_quotes(
        self, route: _BilkomRoute, trips: tuple[_BilkomTrip, ...]
    ) -> tuple[PriceQuote, ...]:
        batches = self._batches(trips)
        responses = tuple(
            await asyncio.gather(*(self._prices(batch) for batch in batches))
        )
        priced = self._priced_trips(batches, responses)
        return tuple(self._quote(route, item) for item in priced)

    @staticmethod
    def _batches(
        trips: tuple[_BilkomTrip, ...],
    ) -> tuple[_BilkomJourneyRequest, ...]:
        return tuple(
            _BilkomJourneyRequest(
                journeyPrices=trips[index : index + TRIPS_PER_REQUEST]
            )
            for index in range(0, len(trips), TRIPS_PER_REQUEST)
        )

    @staticmethod
    def _priced_trips(
        batches: tuple[_BilkomJourneyRequest, ...],
        responses: tuple[
            _BilkomPriceResponse | httpx.HTTPError | ValidationError, ...
        ],
    ) -> tuple[_PricedTrip, ...]:
        return tuple(
            _PricedTrip(trip=trip, price=price)
            for batch, response in zip(batches, responses, strict=True)
            if isinstance(response, _BilkomPriceResponse)
            for trip, price in zip(
                batch.journey_prices, response.journey_prices, strict=True
            )
            if not price.error_messages and price.total_price > 0
        )

    async def _find_station(
        self, station: Station
    ) -> _BilkomStation | httpx.HTTPError | ValidationError:
        found = await self._search_stations(station)
        if not isinstance(found, _BilkomStationSearch):
            return found
        return found.stations[0] if found.stations else _BilkomStation(id="")

    async def _search_stations(
        self, station: Station
    ) -> _BilkomStationSearch | httpx.HTTPError | ValidationError:
        name = station.value.replace("-", " ").title()
        try:
            response = await self.client.get(
                f"{BASE_URL}/stacje/szukaj", params={"q": name}
            )
            response.raise_for_status()
            return _BilkomStationSearch.model_validate(response.json())
        except (httpx.HTTPError, ValidationError) as error:
            return error

    async def _trips(
        self, alert: PriceAlert, route: _BilkomRoute
    ) -> tuple[_BilkomTrip, ...] | httpx.HTTPError:
        try:
            response = await self.client.get(
                f"{BASE_URL}/podroz",
                params={
                    "poczatkowa": route.origin.id,
                    "docelowa": route.destination.id,
                    "data": alert.departure.start.strftime(
                        DEPARTURE_QUERY_FORMAT
                    ),
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            return error
        return self._parse_trips(response.text)

    def _parse_trips(self, page: str) -> tuple[_BilkomTrip, ...]:
        trips = starmap(self._parse_trip, TRIP_PATTERN.findall(page))
        return tuple(trip for trip in trips if trip is not None)

    @classmethod
    def _parse_trip(cls, attributes: str, block: str) -> _BilkomTrip | None:
        tag = _BilkomTripTag.model_validate(
            dict(ATTRIBUTE_PATTERN.findall(attributes))
        )
        offered = cls._offered_trains(block)
        if not offered:
            return None
        return _BilkomTrip(
            id=tag.id, tripId=tag.trip_id, offeredTrains=offered
        )

    @classmethod
    def _offered_trains(cls, block: str) -> tuple[_BilkomOfferedTrain, ...]:
        tags = tuple(
            _BILKOM_METADATA_TAG.validate_python(
                dict(ATTRIBUTE_PATTERN.findall(meta))
            )
            for meta in METADATA_PATTERN.findall(block)
        )
        return tuple(
            cls._offered_train(tag)
            for tag in tags
            if isinstance(tag, _BilkomTrainTag)
        )

    async def _prices(
        self, batch: _BilkomJourneyRequest
    ) -> _BilkomPriceResponse | httpx.HTTPError | ValidationError:
        result = await self._post_prices(batch)
        for _ in range(ATTEMPTS - 1):
            if self._succeeded(result):
                break
            await asyncio.sleep(RETRY_DELAY_SECONDS)
            result = await self._post_prices(batch)
        return result

    async def _post_prices(
        self, batch: _BilkomJourneyRequest
    ) -> _BilkomPriceResponse | httpx.HTTPError | ValidationError:
        try:
            response = await self.client.post(
                f"{BASE_URL}/podroz/ceny",
                content=batch.model_dump_json(by_alias=True),
                headers=BROWSER_HEADERS,
            )
            response.raise_for_status()
            return _BilkomPriceResponse.model_validate(response.json())
        except (httpx.HTTPError, ValidationError) as error:
            return error

    @staticmethod
    def _succeeded(
        result: _BilkomPriceResponse | httpx.HTTPError | ValidationError,
    ) -> bool:
        return isinstance(result, _BilkomPriceResponse) and all(
            not price.error_messages for price in result.journey_prices
        )

    @staticmethod
    def _quote(route: _BilkomRoute, priced: _PricedTrip) -> BilkomPriceQuote:
        first = priced.trip.offered_trains[0]
        return BilkomPriceQuote(
            origin=route.origin_station,
            destination=route.destination_station,
            departure=first.departure,
            train_label=first.train_number,
            price_pln=Decimal(priced.price.total_price) / 100,
            origin_name=route.origin.name,
            destination_name=route.destination.name,
            origin_id=route.origin.id,
            destination_id=route.destination.id,
        )

    @staticmethod
    def _offered_train(tag: _BilkomTrainTag) -> _BilkomOfferedTrain:
        departure_date = tag.startdate
        return _BilkomOfferedTrain(
            partOfTripId=tag.partoftrip,
            partOfTrip=json.loads(tag.partoftripobj),
            trainNumber=tag.number,
            carrier=_BilkomCarrier(shortName=tag.carrierid),
            departureDate=departure_date,
            arrivalDate=tag.arrivaldate,
            departureStationCode=_BilkomCode(hafasId=tag.departure),
            arrivalStationCode=_BilkomCode(hafasId=tag.arrival),
            stationIds=tuple(tag.stations.split(";")),
            departure=datetime.strptime(
                departure_date, DEPARTURE_FORMAT
            ).replace(tzinfo=WARSAW),
        )
