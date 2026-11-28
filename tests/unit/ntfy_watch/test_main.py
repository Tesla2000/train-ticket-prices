import runpy
import sys
from unittest.mock import AsyncMock, patch

import pytest
from pydantic_settings import CliApp

from tests.unit.price_source.fixtures import run_async
from train_ticket_prices.ntfy_watch import (
    NtfySince,
    NtfyWatchMain,
    NtfyWatchService,
)
from train_ticket_prices.ntfy_watch.config_getter import (
    GitBranchConfigGetter,
    NtfyMessageConfigGetter,
)
from train_ticket_prices.ntfy_watch.config_saver import GitBranchConfigSaver


@pytest.mark.unit
def test_entrypoint_hands_main_to_cli_app() -> None:
    with patch.object(CliApp, "run") as cli_run:
        runpy.run_module("train_ticket_prices.ntfy_watch", run_name="__main__")

    cli_run.assert_called_once_with(NtfyWatchMain)


@pytest.fixture
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["ntfy_watch"])
    monkeypatch.setenv(
        "SERVICE__CONFIG__GETTER__GETTERS",
        '[{"type": "ntfy_message", "reader": {"topic": "config"}},'
        ' {"type": "git_branch"}]',
    )
    monkeypatch.setenv(
        "SERVICE__CONFIG__SAVER__SAVERS", '[{"type": "git_branch"}]'
    )
    monkeypatch.setenv("SERVICE__HISTORY__TOPIC", "trains")
    monkeypatch.setenv("SERVICE__NOTIFIER_FACTORY__NOTIFIER__TOPIC", "trains")


@pytest.mark.unit
@pytest.mark.usefixtures("environment")
def test_getters_are_injected_from_environment() -> None:
    ntfy_message, git_branch = NtfyWatchMain().service.config.getter.getters

    assert isinstance(ntfy_message, NtfyMessageConfigGetter)
    assert ntfy_message.reader.topic == "config"
    assert isinstance(git_branch, GitBranchConfigGetter)


@pytest.mark.unit
@pytest.mark.usefixtures("environment")
def test_savers_are_injected_from_environment() -> None:
    (saver,) = NtfyWatchMain().service.config.saver.savers

    assert isinstance(saver, GitBranchConfigSaver)


@pytest.mark.unit
@pytest.mark.usefixtures("environment")
def test_topics_are_injected_from_environment() -> None:
    service = NtfyWatchMain().service

    assert service.history.topic == "trains"
    assert service.notifier_factory.notifier.topic == "trains"


@pytest.mark.unit
@run_async
async def test_cli_runs_one_check() -> None:
    run_once = AsyncMock()
    service = NtfyWatchService.model_construct(
        config=None,
        history=None,
        notifier_factory=None,
        sources=(),
        window=NtfySince("12h"),
    )

    with patch.object(NtfyWatchService, "run_once", run_once):
        await NtfyWatchMain.model_construct(service=service).cli_cmd()

    run_once.assert_awaited_once()
