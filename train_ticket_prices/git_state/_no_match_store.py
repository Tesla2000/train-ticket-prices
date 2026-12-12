from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from train_ticket_prices.git_state._git_branch_state_service import (
    GitBranchStateService,
)
from train_ticket_prices.git_state._git_command_service import (
    GitCommandError,
)
from train_ticket_prices.git_state.types import NoMatchStoreType


class NoMatchState(BaseModel):
    """The content of the no-match file."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    notified: bool = False


class NoMatchStore(BaseModel):
    """Keeps in a file of the state branch whether no-match was notified."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[NoMatchStoreType.GIT_BRANCH] = NoMatchStoreType.GIT_BRANCH
    file_name: str = "no_match.json"
    state: GitBranchStateService = Field(default_factory=GitBranchStateService)

    async def load_notified(
        self,
    ) -> bool | GitCommandError | OSError | ValidationError:
        text = await self.state.read_file(self.file_name)
        if text is None:
            return False
        if isinstance(text, Exception):
            return text
        try:
            return NoMatchState.model_validate_json(text).notified
        except ValidationError as error:
            return error

    async def save_notified(
        self, *, notified: bool
    ) -> GitCommandError | OSError | None:
        return await self.state.write_file(
            self.file_name, NoMatchState(notified=notified).model_dump_json()
        )
