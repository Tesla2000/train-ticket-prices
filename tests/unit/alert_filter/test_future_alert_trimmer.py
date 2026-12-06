from datetime import datetime
from decimal import Decimal

import pytest

from tests.unit.price_source.fixtures import WARSAW
from train_ticket_prices.alert_filter import FutureAlertTrimmer
from train_ticket_prices.models import DepartureRange, PriceAlert
from train_ticket_prices.stations import Station


def alert(start: datetime, end: datetime) -> PriceAlert:
    return PriceAlert(
        origin=Station.WARSZAWA_CENTRALNA,
        destination=Station.KRAKOW_GLOWNY,
        departure=DepartureRange(start=start, end=end),
        threshold_pln=Decimal(50),
    )


PAST = datetime(2020, 11, 23, 6, 0, tzinfo=WARSAW)
PAST_END = datetime(2020, 11, 23, 12, 0, tzinfo=WARSAW)
FUTURE = datetime(2099, 11, 23, 6, 0, tzinfo=WARSAW)
FUTURE_END = datetime(2099, 11, 23, 12, 0, tzinfo=WARSAW)


@pytest.mark.unit
def test_drops_alert_whose_whole_range_is_past() -> None:
    kept = FutureAlertTrimmer.filter_alerts((alert(PAST, PAST_END),))

    assert kept == ()


@pytest.mark.unit
def test_keeps_alert_whose_range_is_in_the_future_unchanged() -> None:
    future = alert(FUTURE, FUTURE_END)

    assert FutureAlertTrimmer.filter_alerts((future,)) == (future,)


@pytest.mark.unit
def test_starts_partly_past_range_from_now() -> None:
    partly_past = alert(PAST, FUTURE_END)

    (kept,) = FutureAlertTrimmer.filter_alerts((partly_past,))

    assert kept.departure.end == FUTURE_END
    assert kept.departure.start > PAST
    assert kept.departure.start <= datetime.now(WARSAW)


@pytest.mark.unit
def test_keeps_only_upcoming_alerts_in_order() -> None:
    future = alert(FUTURE, FUTURE_END)

    kept = FutureAlertTrimmer.filter_alerts(
        (alert(PAST, PAST_END), future, alert(PAST, PAST_END))
    )

    assert kept == (future,)
