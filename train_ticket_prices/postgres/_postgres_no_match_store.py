from typing import Literal

import psycopg
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from train_ticket_prices.git_state import NoMatchState
from train_ticket_prices.git_state.types import NoMatchStoreType
from train_ticket_prices.postgres._postgres_config_store import (
    PostgresConfigStore,
)


class PostgresNoMatchStore(BaseModel):
    """Keeps in a Postgres row whether no-match was notified."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[NoMatchStoreType.POSTGRES] = NoMatchStoreType.POSTGRES
    store: PostgresConfigStore = Field(
        default_factory=lambda: PostgresConfigStore(key="no_match")
    )

    async def load_notified(
        self,
    ) -> bool | psycopg.Error | ValidationError:
        text = await self.store.read_text()
        if text is None:
            return False
        if isinstance(text, Exception):
            return text
        try:
            return NoMatchState.model_validate_json(text).notified
        except ValidationError as error:
            return error

    async def save_notified(self, *, notified: bool) -> psycopg.Error | None:
        return await self.store.write_text(
            NoMatchState(notified=notified).model_dump_json()
        )
