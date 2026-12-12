from logging import Logger, getLogger
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, InstanceOf

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_saver._file_config_saver import (
    FileConfigSaver,
)
from train_ticket_prices.ntfy_watch.config_saver._git_branch_config_saver import (
    GitBranchConfigSaver,
)
from train_ticket_prices.ntfy_watch.config_saver._postgres_config_saver import (
    PostgresConfigSaver,
)

AnyConfigSaver = Annotated[
    FileConfigSaver | GitBranchConfigSaver | PostgresConfigSaver,
    Field(discriminator="type"),
]


class ConfigSaverSequence(BaseModel):
    """Saves the config with every saver; one that fails is logged."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    savers: tuple[AnyConfigSaver, ...] = ()
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )

    async def save_config(self, config: PriceWatchConfig) -> None:
        for saver in self.savers:
            saved = await saver.save_config(config)
            if isinstance(saved, Exception):
                self.logger.warning(
                    "%s config not saved: %s", saver.type, saved
                )
