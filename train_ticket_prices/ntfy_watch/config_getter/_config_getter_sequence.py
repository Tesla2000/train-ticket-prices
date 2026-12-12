from logging import Logger, getLogger
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, InstanceOf

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter._file_config_getter import (
    FileConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_getter._git_branch_config_getter import (
    GitBranchConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_getter._ntfy_message_config_getter import (
    NtfyMessageConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_getter._postgres_config_getter import (
    PostgresConfigGetter,
)

AnyConfigGetter = Annotated[
    NtfyMessageConfigGetter
    | FileConfigGetter
    | GitBranchConfigGetter
    | PostgresConfigGetter,
    Field(discriminator="type"),
]


class ConfigGetterSequence(BaseModel):
    """Gets the config from the first getter that has one.

    Getters are asked in order; one that fails is logged and skipped.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    getters: tuple[AnyConfigGetter, ...]
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )

    async def get_config(self) -> PriceWatchConfig | None:
        for getter in self.getters:
            config = await getter.get_config()
            if isinstance(config, Exception):
                self.logger.warning(
                    "%s config failed: %s", getter.type, config
                )
            elif config is not None:
                return config
        return None
