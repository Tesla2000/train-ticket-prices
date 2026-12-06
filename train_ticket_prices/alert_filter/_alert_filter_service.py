from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from train_ticket_prices.models import PriceAlert


class AlertFilterService(BaseModel, ABC):
    """Selects which alerts a run checks and what window each one searches."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        frozen=True, extra="forbid"
    )

    @staticmethod
    @abstractmethod
    def filter_alerts(
        alerts: tuple[PriceAlert, ...],
    ) -> tuple[PriceAlert, ...]: ...
