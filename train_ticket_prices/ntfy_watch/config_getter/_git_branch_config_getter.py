from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter._git_command_service import (
    GitCommandError,
    GitCommandService,
)
from train_ticket_prices.ntfy_watch.config_getter.types import (
    ConfigGetterType,
)


class GitBranchConfigGetter(BaseModel):
    """Gets the config from a JSON file on a branch of the remote."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigGetterType.GIT_BRANCH] = ConfigGetterType.GIT_BRANCH
    remote: str = "origin"
    branch: str = "price-watch-state"
    file_name: str = "config.json"
    git: GitCommandService = Field(default_factory=GitCommandService)

    async def get_config(
        self,
    ) -> PriceWatchConfig | GitCommandError | OSError | ValidationError | None:
        heads = await self.git.run_git(
            "ls-remote", "--heads", self.remote, self.branch
        )
        if isinstance(heads, Exception):
            return heads
        return await self._read_branch() if heads.strip() else None

    async def _read_branch(
        self,
    ) -> PriceWatchConfig | GitCommandError | OSError | ValidationError:
        text = await self._show_file()
        if isinstance(text, Exception):
            return text
        try:
            return PriceWatchConfig.model_validate_json(text)
        except ValidationError as error:
            return error

    async def _show_file(self) -> str | GitCommandError | OSError:
        tracking_ref = f"refs/remotes/{self.remote}/{self.branch}"
        fetched = await self.git.run_git(
            "fetch",
            "--depth",
            "1",
            self.remote,
            f"+refs/heads/{self.branch}:{tracking_ref}",
        )
        if isinstance(fetched, Exception):
            return fetched
        return await self.git.run_git(
            "show", f"{tracking_ref}:{self.file_name}"
        )
