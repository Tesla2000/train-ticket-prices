import asyncio
from pathlib import Path

import pytest

from train_ticket_prices.ntfy_watch.config_getter import GitCommandService


@pytest.fixture
def in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def git_remote(tmp_path: Path) -> Path:
    # An empty bare repository to push to.
    remote = tmp_path / "remote.git"
    created = asyncio.run(
        GitCommandService().run_git("init", "--quiet", "--bare", str(remote))
    )
    assert isinstance(created, str)
    return remote


@pytest.fixture
def git_clone(git_remote: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A clone of git_remote, as the current directory."""
    work = git_remote.parent / "work"
    cloned = asyncio.run(
        GitCommandService().run_git(
            "clone", "--quiet", str(git_remote), str(work)
        )
    )
    assert isinstance(cloned, str)
    monkeypatch.chdir(work)
