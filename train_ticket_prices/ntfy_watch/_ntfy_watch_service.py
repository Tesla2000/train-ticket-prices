from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices._price_watcher import PriceWatcher
from train_ticket_prices.ntfy_watch._ntfy_watch_config_service import (
    NtfyWatchConfigService,
)


class NtfyWatchService(BaseModel):
    """One check run: the config from ntfy, then one pass of the watcher."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    config: NtfyWatchConfigService
    watcher: PriceWatcher = Field(default_factory=PriceWatcher)

    async def run_once(self) -> None:
        alerts = await self.config.load_alerts()
        await self.watcher.run(alerts)
