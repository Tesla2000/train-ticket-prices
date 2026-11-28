from datetime import datetime

import pytest

from tests.unit.ntfy_watch.configs import CONFIG, CONFIG_TEXT
from tests.unit.price_source.fixtures import WARSAW
from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch.config_getter import NtfyConfigParser


@pytest.mark.unit
def test_parses_lines_with_explicit_range() -> None:
    assert NtfyConfigParser().parse_config(CONFIG_TEXT) == CONFIG


@pytest.mark.unit
def test_range_end_defaults_to_end_of_start_day() -> None:
    config = NtfyConfigParser().parse_config(
        "wroclaw-glowny->lodz-kaliska;2026-11-23T06:00;30"
    )

    assert isinstance(config, PriceWatchConfig)
    assert config.alerts[0].departure.end == datetime(
        2026, 11, 23, 23, 59, tzinfo=WARSAW
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    "text",
    [
        pytest.param("wroclaw-glowny;2026-11-23T06:00;30", id="no-route"),
        pytest.param(
            "nowhere->lodz-kaliska;2026-11-23T06:00;30", id="unknown-station"
        ),
    ],
)
def test_invalid_line_is_returned_as_value(text: str) -> None:
    assert isinstance(NtfyConfigParser().parse_config(text), ValueError)


@pytest.mark.unit
def test_alerts_separated_by_spaces_are_parsed() -> None:
    first = "wroclaw-glowny->lodz-chojny;2026-11-28T00:00->2026-11-28T23:59;40"
    second = (
        "wroclaw-glowny->lodz-chojny;2026-11-29T00:00->2026-11-29T23:59;40"
    )

    config = NtfyConfigParser().parse_config(f"{first} {second}")

    assert isinstance(config, PriceWatchConfig)
    assert [alert.departure.start.day for alert in config.alerts] == [28, 29]


@pytest.mark.unit
def test_words_without_semicolon_are_skipped() -> None:
    config = NtfyConfigParser().parse_config(f"{CONFIG_TEXT} note from app")

    assert config == CONFIG
