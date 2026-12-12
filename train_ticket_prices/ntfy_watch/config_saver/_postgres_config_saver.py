from typing import Literal

import psycopg
from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter import (
    PostgresConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_saver.types import ConfigSaverType
from train_ticket_prices.postgres import (
    PostgresConfigStore,
    PostgresNoMatchStore,
)


class PostgresConfigSaver(BaseModel):
    """Saves the config as JSON to a Postgres table row.

    The same config writes nothing. A read error stops the save, so an
    unreachable database is not overwritten. A different config also marks
    no-match as not notified, so the new config gets its own message.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigSaverType.POSTGRES] = ConfigSaverType.POSTGRES
    store: PostgresConfigStore = Field(default_factory=PostgresConfigStore)
    no_match_store: PostgresNoMatchStore = Field(
        default_factory=lambda data: PostgresNoMatchStore(
            store=PostgresConfigStore(url=data["store"].url, key="no_match"),
        )
    )

    async def save_config(
        self, config: PriceWatchConfig
    ) -> psycopg.Error | None:
        stored = await PostgresConfigGetter(store=self.store).get_config()
        if isinstance(stored, psycopg.Error):
            return stored
        if stored == config:
            return None
        reset = await self.no_match_store.save_notified(notified=False)
        if reset is not None:
            return reset
        return await self.store.write_text(config.model_dump_json())
