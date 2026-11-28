from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter.types import (
    ConfigGetterType,
)


class FileConfigGetter(BaseModel):
    """Gets the config from a local JSON file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigGetterType.FILE] = ConfigGetterType.FILE
    path: Path = Path(".price-watch/config.json")

    async def get_config(
        self,
    ) -> PriceWatchConfig | OSError | ValidationError | None:
        if not self.path.exists():
            return None
        try:
            return PriceWatchConfig.model_validate_json(
                self.path.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError) as error:
            return error
