import asyncio
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from tests.unit.ntfy_watch.configs import CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import (
    GitBranchConfigGetter,
    GitCommandError,
    GitCommandService,
)
from train_ticket_prices.ntfy_watch.config_saver import GitBranchConfigSaver

FAILED = GitCommandError(1, ("git",))


@pytest.fixture
def saved_config() -> None:
    asyncio.run(GitBranchConfigSaver().save_config(CONFIG))


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_missing_branch_means_no_config() -> None:
    assert await GitBranchConfigGetter().get_config() is None


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone", "saved_config")
@run_async
async def test_file_on_branch_is_the_config() -> None:
    assert await GitBranchConfigGetter().get_config() == CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_unreachable_remote_is_returned_as_value() -> None:
    result = await GitBranchConfigGetter(remote="nowhere").get_config()

    assert isinstance(result, GitCommandError)


@pytest.mark.unit
@pytest.mark.parametrize(
    "results",
    [
        pytest.param(("sha refs/heads/x\n", FAILED), id="fetch"),
        pytest.param(("sha refs/heads/x\n", "", FAILED), id="show"),
    ],
)
def test_git_failure_is_returned_as_value(
    results: tuple[str | GitCommandError, ...],
) -> None:
    responses = iter(results)
    with patch.object(
        GitCommandService,
        GitCommandService.run_git.__name__,
        autospec=True,
        side_effect=lambda *_args, **_kwargs: next(responses),
    ):
        result = asyncio.run(GitBranchConfigGetter().get_config())

    assert result is FAILED


@pytest.mark.unit
def test_file_that_is_not_a_config_is_returned_as_value() -> None:
    responses = iter(("sha refs/heads/x\n", "", "a;b"))
    with patch.object(
        GitCommandService,
        GitCommandService.run_git.__name__,
        autospec=True,
        side_effect=lambda *_args, **_kwargs: next(responses),
    ):
        result = asyncio.run(GitBranchConfigGetter().get_config())

    assert isinstance(result, ValidationError)
