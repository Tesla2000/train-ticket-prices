import pytest

from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.git_state import (
    GitBranchStateService,
    GitCommandError,
    GitCommandService,
    GitTreeEntry,
    NoMatchStore,
)


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_missing_branch_reads_as_no_file() -> None:
    assert await GitBranchStateService().read_file("a.json") is None


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_written_file_is_read_back() -> None:
    state = GitBranchStateService()

    assert await state.write_file("a.json", "one") is None

    assert await state.read_file("a.json") == "one"


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_write_keeps_other_files_and_a_single_commit() -> None:
    state = GitBranchStateService()

    await state.write_file("a.json", "one")
    await state.write_file("b.json", "two")
    await state.write_file("a.json", "three")

    assert await state.read_file("a.json") == "three"
    assert await state.read_file("b.json") == "two"
    count = await GitCommandService().run_git(
        "rev-list", "--count", "refs/remotes/origin/price-watch-state"
    )
    assert count == "1\n"


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_missing_file_on_existing_branch_reads_as_none() -> None:
    state = GitBranchStateService()
    await state.write_file("a.json", "one")

    assert await state.read_file("b.json") is None


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_unreachable_remote_is_returned_not_raised() -> None:
    state = GitBranchStateService(remote="nowhere")

    assert isinstance(await state.read_file("a.json"), GitCommandError)
    assert isinstance(await state.write_file("a.json", "x"), GitCommandError)


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_missing_git_executable_is_returned() -> None:
    state = GitBranchStateService(
        git=GitCommandService(executable="no-such-git")
    )

    assert isinstance(await state.read_file("a.json"), OSError)


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_store_returns_saved_flag() -> None:
    store = NoMatchStore()
    assert await store.load_notified() is False

    await store.save_notified(notified=True)

    assert await store.load_notified() is True


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_store_returns_error_for_corrupt_file() -> None:
    store = NoMatchStore()
    await store.state.write_file(store.file_name, "not json")

    assert isinstance(await store.load_notified(), Exception)


@pytest.mark.unit
def test_tree_entry_round_trips_a_listing_line() -> None:
    line = "100644 blob abc123\ta.json\n"

    assert GitTreeEntry.parse_line(line.rstrip()).format_line() == line


@pytest.mark.unit
@pytest.mark.usefixtures("git_clone")
@run_async
async def test_store_returns_error_for_unreachable_remote() -> None:
    store = NoMatchStore(state=GitBranchStateService(remote="nowhere"))

    assert isinstance(await store.load_notified(), GitCommandError)
