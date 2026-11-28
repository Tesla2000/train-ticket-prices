import pytest

from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch.config_getter import (
    GitCommandError,
    GitCommandService,
)


@pytest.mark.unit
@run_async
async def test_returns_standard_output_and_passes_stdin() -> None:
    result = await GitCommandService().run_git(
        "hash-object", "--stdin", stdin="a"
    )

    assert result == "2e65efe2a145dda7ee51d1741299f848e5bf752e\n"


@pytest.mark.unit
@run_async
async def test_failed_command_is_returned_as_value() -> None:
    result = await GitCommandService().run_git("no-such-command")

    assert isinstance(result, GitCommandError)
    assert "no-such-command" in result.stderr


@pytest.mark.unit
@run_async
async def test_missing_executable_is_returned_as_value() -> None:
    result = await GitCommandService(executable="no-such-git").run_git(
        "status"
    )

    assert isinstance(result, OSError)
