from datetime import datetime
from decimal import Decimal

from tests.unit.price_source.fixtures import WARSAW
from train_ticket_prices.models import (
    DepartureRange,
    PriceAlert,
    PriceWatchConfig,
)
from train_ticket_prices.stations import Station

CONFIG_TEXT = (
    "wroclaw-glowny->lodz-kaliska;2099-11-23T06:00->2099-11-23T12:00;30"
)
CONFIG = PriceWatchConfig(
    alerts=(
        PriceAlert(
            origin=Station.WROCLAW_GLOWNY,
            destination=Station.LODZ_KALISKA,
            departure=DepartureRange(
                start=datetime(2099, 11, 23, 6, 0, tzinfo=WARSAW),
                end=datetime(2099, 11, 23, 12, 0, tzinfo=WARSAW),
            ),
            threshold_pln=Decimal(30),
        ),
    )
)
OTHER_CONFIG = CONFIG.model_copy(update={"alerts": ()})
