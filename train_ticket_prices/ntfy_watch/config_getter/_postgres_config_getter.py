from typing import Literal

import psycopg
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter.types import (
    ConfigGetterType,
)
from train_ticket_prices.postgres import PostgresConfigStore


class PostgresConfigGetter(BaseModel):
    """Gets the config from the row of a Postgres table."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigGetterType.POSTGRES] = ConfigGetterType.POSTGRES
    store: PostgresConfigStore = Field(default_factory=PostgresConfigStore)

    async def get_config(
        self,
    ) -> PriceWatchConfig | psycopg.Error | ValidationError | None:
        text = await self.store.read_text()
        if text is None or isinstance(text, Exception):
            return text
        try:
            return PriceWatchConfig.model_validate_json(text)
        except ValidationError as error:
            return error
