from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.models import PriceAlert
from train_ticket_prices.ntfy_watch.config_getter import (
    ConfigGetterSequence,
)
from train_ticket_prices.ntfy_watch.config_saver import ConfigSaverSequence


class NtfyWatchConfigService(BaseModel):
    """Gets the config, saves it and hands out its alerts."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    getter: ConfigGetterSequence
    saver: ConfigSaverSequence = Field(default_factory=ConfigSaverSequence)

    async def load_alerts(self) -> tuple[PriceAlert, ...]:
        config = await self.getter.get_config()
        if config is None:
            return ()
        await self.saver.save_config(config)
        return config.alerts
