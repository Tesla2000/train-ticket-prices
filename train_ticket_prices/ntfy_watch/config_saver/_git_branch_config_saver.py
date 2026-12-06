from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.git_state import (
    GitBranchStateService,
    GitCommandError,
    NoMatchStore,
)
from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter import GitBranchConfigGetter
from train_ticket_prices.ntfy_watch.config_saver.types import ConfigSaverType


class GitBranchConfigSaver(BaseModel):
    """Saves the config as JSON to a branch that holds a single commit.

    A different config force-pushes a new commit with no parent, so the
    branch never grows. The same config pushes nothing. The branch is the
    one stored_config reads, and its other files are kept. A different config
    also marks no-match as not notified, so the new config gets its own
    message.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigSaverType.GIT_BRANCH] = ConfigSaverType.GIT_BRANCH
    stored_config: GitBranchConfigGetter = Field(
        default_factory=GitBranchConfigGetter
    )
    state: GitBranchStateService = Field(
        default_factory=lambda data: GitBranchStateService(
            remote=data["stored_config"].remote,
            branch=data["stored_config"].branch,
            commit_message="Newest price-watch config",
            git=data["stored_config"].git,
        )
    )

    no_match_store: NoMatchStore = Field(
        default_factory=lambda data: NoMatchStore(state=data["state"])
    )

    async def save_config(
        self, config: PriceWatchConfig
    ) -> GitCommandError | OSError | None:
        stored = await self.stored_config.get_config()
        if isinstance(stored, (GitCommandError, OSError)):
            return stored
        if stored == config:
            return None
        reset = await self.no_match_store.save_notified(notified=False)
        if reset is not None:
            return reset
        return await self.state.write_file(
            self.stored_config.file_name, config.model_dump_json()
        )
