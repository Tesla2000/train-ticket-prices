from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from train_ticket_prices.models import (
    DepartureRange,
    PriceAlert,
    PriceWatchConfig,
)
from train_ticket_prices.stations import Station


class NtfyConfigParser(BaseModel):
    """Parses an ntfy config message: one alert per line or space.

    PriceAlert format: origin->destination;start->end;threshold
    The end is optional and defaults to 23:59 on the start day.
    Spaces are accepted because the ntfy app turns newlines into spaces.
    Words without ";" are skipped.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    def parse_config(
        self, text: str
    ) -> PriceWatchConfig | ValueError | ArithmeticError:
        parsed = tuple(
            self._parse_alert(token) for token in text.split() if ";" in token
        )
        errors = tuple(
            alert for alert in parsed if not isinstance(alert, PriceAlert)
        )
        if errors:
            return errors[0]
        return PriceWatchConfig(
            alerts=tuple(
                alert for alert in parsed if isinstance(alert, PriceAlert)
            )
        )

    @staticmethod
    def _parse_alert(
        line: str,
    ) -> PriceAlert | ValueError | ArithmeticError:
        try:
            route, when, threshold = line.split(";")
            origin, destination = route.split("->")
            start, _, end = when.partition("->")
            return PriceAlert(
                origin=Station(origin),
                destination=Station(destination),
                departure=DepartureRange(
                    start=datetime.fromisoformat(start),
                    end=datetime.fromisoformat(end or f"{start[:10]}T23:59"),
                ),
                threshold_pln=Decimal(threshold),
            )
        except (ValueError, ArithmeticError) as error:
            return error
