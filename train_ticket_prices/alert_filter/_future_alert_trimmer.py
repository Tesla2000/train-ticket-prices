from datetime import datetime
from zoneinfo import ZoneInfo

from train_ticket_prices.alert_filter._alert_filter_service import (
    AlertFilterService,
)
from train_ticket_prices.models import DepartureRange, PriceAlert

WARSAW = ZoneInfo("Europe/Warsaw")


class FutureAlertTrimmer(AlertFilterService):
    """Drops alerts whose departure range has ended and starts the rest from now."""

    @staticmethod
    def filter_alerts(
        alerts: tuple[PriceAlert, ...],
    ) -> tuple[PriceAlert, ...]:
        now = datetime.now(WARSAW)
        return tuple(
            alert.model_copy(
                update={
                    "departure": DepartureRange(
                        start=max(alert.departure.start, now),
                        end=alert.departure.end,
                    )
                }
            )
            for alert in alerts
            if alert.departure.end >= now
        )
