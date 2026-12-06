import asyncio
from unittest.mock import patch

import pytest

from tests.unit.ntfy_watch.configs import CONFIG, OTHER_CONFIG
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import (
    GitBranchConfigGetter,
    GitCommandError,
    GitCommandService,
)
from train_ticket_prices.ntfy_watch.config_saver import GitBranchConfigSaver

FAILED = GitCommandError(1, ("git",))


async def remote_log() -> list[str]:
    log = await GitCommandService().run_git(
        "log", "--format=%H", "origin/price-watch-state"
    )
    assert isinstance(log, str)
    return log.split()


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_first_save_creates_the_branch() -> None:
    assert await GitBranchConfigSaver().save_config(CONFIG) is None

    assert await GitBranchConfigGetter().get_config() == CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_same_config_pushes_nothing() -> None:
    saver = GitBranchConfigSaver()
    await saver.save_config(CONFIG)
    first = await remote_log()

    await saver.save_config(CONFIG)

    assert await remote_log() == first


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_different_config_replaces_the_single_commit() -> None:
    await GitBranchConfigSaver().save_config(CONFIG)
    first = await remote_log()

    await GitBranchConfigSaver().save_config(OTHER_CONFIG)

    (commit,) = await remote_log()
    assert [commit] != first


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_different_config_is_saved() -> None:
    await GitBranchConfigSaver().save_config(CONFIG)

    await GitBranchConfigSaver().save_config(OTHER_CONFIG)

    assert await GitBranchConfigGetter().get_config() == OTHER_CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_unreachable_remote_is_returned_as_value() -> None:
    saver = GitBranchConfigSaver(
        stored_config=GitBranchConfigGetter(remote="nowhere")
    )

    assert isinstance(await saver.save_config(CONFIG), GitCommandError)


RESET_DONE = ("", "blob\n", "tree\n", "commit\n", "")
FAILING_WRITES = {
    "list-entries": (FAILED,),
    "hash-object": ("", FAILED),
    "mktree": ("", "blob\n", FAILED),
    "commit-tree": ("", "blob\n", "tree\n", FAILED),
    "push": ("", "blob\n", "tree\n", "commit\n", FAILED),
}


@pytest.mark.unit
@pytest.mark.parametrize(
    "results",
    [
        *(
            pytest.param(("", *tail), id=f"reset-{name}")
            for name, tail in FAILING_WRITES.items()
        ),
        *(
            pytest.param(("", *RESET_DONE, *tail), id=f"config-{name}")
            for name, tail in FAILING_WRITES.items()
        ),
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
        result = asyncio.run(GitBranchConfigSaver().save_config(CONFIG))

    assert result is FAILED


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_different_config_marks_no_match_as_not_notified() -> None:
    saver = GitBranchConfigSaver()
    await saver.save_config(CONFIG)
    await saver.no_match_store.save_notified(notified=True)

    await saver.save_config(OTHER_CONFIG)

    assert await saver.no_match_store.load_notified() is False
    assert await GitBranchConfigGetter().get_config() == OTHER_CONFIG


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_same_config_keeps_no_match_notified() -> None:
    saver = GitBranchConfigSaver()
    await saver.save_config(CONFIG)
    await saver.no_match_store.save_notified(notified=True)

    await saver.save_config(CONFIG)

    assert await saver.no_match_store.load_notified() is True
