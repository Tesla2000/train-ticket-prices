from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter import (
    GitBranchConfigGetter,
    GitCommandError,
)
from train_ticket_prices.ntfy_watch.config_saver.types import ConfigSaverType


class GitBranchConfigSaver(BaseModel):
    """Saves the config as JSON to a branch that holds a single commit.

    A different config force-pushes a new commit with no parent, so the
    branch never grows. The same config pushes nothing. The branch is the
    one stored_config reads.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigSaverType.GIT_BRANCH] = ConfigSaverType.GIT_BRANCH
    stored_config: GitBranchConfigGetter = Field(
        default_factory=GitBranchConfigGetter
    )
    author_name: str = "price-watch"
    author_email: str = "price-watch@users.noreply.github.com"
    commit_message: str = "Newest price-watch config"

    async def save_config(
        self, config: PriceWatchConfig
    ) -> GitCommandError | OSError | None:
        stored = await self.stored_config.get_config()
        if isinstance(stored, (GitCommandError, OSError)):
            return stored
        if stored == config:
            return None
        return await self._push_config(config.model_dump_json())

    async def _push_config(
        self, text: str
    ) -> GitCommandError | OSError | None:
        commit = await self._create_commit(text)
        if isinstance(commit, Exception):
            return commit
        pushed = await self.stored_config.git.run_git(
            "push",
            "--force",
            self.stored_config.remote,
            f"{commit}:refs/heads/{self.stored_config.branch}",
        )
        return pushed if isinstance(pushed, Exception) else None

    async def _create_commit(
        self, text: str
    ) -> str | GitCommandError | OSError:
        # No parent, so the pushed branch always holds this one commit.
        tree = await self._create_tree(text)
        if isinstance(tree, Exception):
            return tree
        commit = await self.stored_config.git.run_git(
            "-c",
            f"user.name={self.author_name}",
            "-c",
            f"user.email={self.author_email}",
            "commit-tree",
            tree,
            "-m",
            self.commit_message,
        )
        return commit if isinstance(commit, Exception) else commit.strip()

    async def _create_tree(self, text: str) -> str | GitCommandError | OSError:
        blob = await self.stored_config.git.run_git(
            "hash-object", "-w", "--stdin", stdin=text
        )
        if isinstance(blob, Exception):
            return blob
        tree = await self.stored_config.git.run_git(
            "mktree",
            stdin=f"100644 blob {blob.strip()}\t{self.stored_config.file_name}\n",
        )
        return tree if isinstance(tree, Exception) else tree.strip()
