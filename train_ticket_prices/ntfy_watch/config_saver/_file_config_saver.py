from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_saver.types import ConfigSaverType


class FileConfigSaver(BaseModel):
    """Saves the config to a local JSON file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigSaverType.FILE] = ConfigSaverType.FILE
    path: Path = Path(".price-watch/config.json")

    async def save_config(self, config: PriceWatchConfig) -> OSError | None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(config.model_dump_json(), encoding="utf-8")
        except OSError as error:
            return error
        return None
