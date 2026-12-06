from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.git_state._git_command_service import (
    GitCommandError,
    GitCommandService,
)
from train_ticket_prices.git_state._git_tree_entry import GitTreeEntry


class GitBranchStateService(BaseModel):
    """Reads and writes files of a branch that holds a single commit.

    A write force-pushes a new commit with no parent, so the branch never
    grows, and keeps every other file of the branch as it was.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    remote: str = "origin"
    branch: str = "price-watch-state"
    author_name: str = "price-watch"
    author_email: str = "price-watch@users.noreply.github.com"
    commit_message: str = "Newest price-watch state"
    git: GitCommandService = Field(default_factory=GitCommandService)

    async def read_file(
        self, name: str
    ) -> str | GitCommandError | OSError | None:
        """Reads one file of the branch.

        Returns:
            The file text, or None when the branch or the file is missing.
        """
        entries = await self._list_entries()
        if isinstance(entries, Exception):
            return entries
        entry = next((entry for entry in entries if entry.name == name), None)
        if entry is None:
            return None
        return await self.git.run_git("cat-file", "blob", entry.sha)

    async def write_file(
        self, name: str, text: str
    ) -> GitCommandError | OSError | None:
        entries = await self._list_entries()
        if isinstance(entries, Exception):
            return entries
        blob = await self.git.run_git(
            "hash-object", "-w", "--stdin", stdin=text
        )
        if isinstance(blob, Exception):
            return blob
        kept = tuple(entry for entry in entries if entry.name != name)
        written = GitTreeEntry(sha=blob.strip(), name=name)
        commit = await self._create_commit((*kept, written))
        if isinstance(commit, Exception):
            return commit
        pushed = await self.git.run_git(
            "push",
            "--force",
            self.remote,
            f"{commit}:refs/heads/{self.branch}",
        )
        return pushed if isinstance(pushed, Exception) else None

    async def _list_entries(
        self,
    ) -> tuple[GitTreeEntry, ...] | GitCommandError | OSError:
        heads = await self.git.run_git(
            "ls-remote", "--heads", self.remote, self.branch
        )
        if isinstance(heads, Exception):
            return heads
        if not heads.strip():
            return ()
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
        listing = await self.git.run_git("ls-tree", tracking_ref)
        if isinstance(listing, Exception):
            return listing
        return tuple(
            GitTreeEntry.parse_line(line) for line in listing.splitlines()
        )

    async def _create_commit(
        self, entries: tuple[GitTreeEntry, ...]
    ) -> str | GitCommandError | OSError:
        tree = await self.git.run_git(
            "mktree", stdin="".join(entry.format_line() for entry in entries)
        )
        if isinstance(tree, Exception):
            return tree
        commit = await self.git.run_git(
            "-c",
            f"user.name={self.author_name}",
            "-c",
            f"user.email={self.author_email}",
            "commit-tree",
            tree.strip(),
            "-m",
            self.commit_message,
        )
        return commit if isinstance(commit, Exception) else commit.strip()
