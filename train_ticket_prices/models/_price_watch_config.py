from pydantic import BaseModel, ConfigDict

from train_ticket_prices.models._price_alert import PriceAlert


class PriceWatchConfig(BaseModel):
    """The alerts to check on each run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    alerts: tuple[PriceAlert, ...]
