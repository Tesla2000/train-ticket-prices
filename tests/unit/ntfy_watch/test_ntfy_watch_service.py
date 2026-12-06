import json
from decimal import Decimal

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, InstanceOf

from tests.unit.notification.test_notification_services import QUOTE, message
from tests.unit.price_source.fixtures import run_async
from train_ticket_prices import PriceWatcher
from train_ticket_prices.git_state import NoMatchStore
from train_ticket_prices.models import PriceAlert
from train_ticket_prices.notification.ntfy import (
    NtfyNoMatchNotificationService,
    NtfyNotificationService,
    NtfyTopicReader,
)
from train_ticket_prices.ntfy_watch import (
    NtfyWatchConfigService,
    NtfyWatchService,
)
from train_ticket_prices.ntfy_watch.config_getter import (
    ConfigGetterSequence,
    NtfyMessageConfigGetter,
)
from train_ticket_prices.price_source import (
    BilkomPriceQuote,
    KoleoPriceQuote,
    KoleoPriceSourceService,
    PriceSourceType,
)

CONFIG_LINE = (
    "warszawa-centralna->krakow-glowny;2099-11-23T06:00->2099-11-23T12:00;50"
)
EXPENSIVE = QUOTE.model_copy(update={"price_pln": Decimal(90)})
HISTORY_READ_NUMBER = 2
NO_MATCH_TITLE = "No train connections"

# The no-match notifier keeps its record on the git branch of the current
# directory, so every run here gets a throwaway clone.
pytestmark = pytest.mark.usefixtures("git_clone")


class FakeSource(KoleoPriceSourceService):
    result: object

    async def fetch_quotes(self, _alert: PriceAlert) -> object:
        return self.result


class Scenario(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    config: str = CONFIG_LINE
    history: tuple[str, ...] = ()
    sources: tuple[InstanceOf[FakeSource], ...] = (
        FakeSource(result=(QUOTE,)),
    )
    read_status: int = 200
    history_read_status: int = 200
    post_status: int = 200


class FakeNtfy(BaseModel):
    """Serves the config read, then the history read, and records posts."""

    scenario: Scenario
    posted: list[InstanceOf[httpx.Request]] = []
    reads: list[int] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return self._post(request)
        return self._read()

    def _post(self, request: httpx.Request) -> httpx.Response:
        self.posted.append(request)
        return httpx.Response(self.scenario.post_status)

    def _read(self) -> httpx.Response:
        self.reads.append(1)
        status = (
            self.scenario.history_read_status
            if len(self.reads) == HISTORY_READ_NUMBER
            else self.scenario.read_status
        )
        return httpx.Response(status, text=self._body())

    def _body(self) -> str:
        messages = (self.scenario.config, *self.scenario.history)
        return "\n".join(
            json.dumps({"event": "message", "message": message})
            for message in messages
        )


def service_for(
    client: httpx.AsyncClient, scenario: Scenario
) -> NtfyWatchService:
    return NtfyWatchService(
        config=NtfyWatchConfigService(
            getter=ConfigGetterSequence(
                getters=(
                    NtfyMessageConfigGetter(
                        reader=NtfyTopicReader(topic="trains", client=client)
                    ),
                )
            )
        ),
        watcher=PriceWatcher(
            sources=scenario.sources,
            notifiers=(
                NtfyNotificationService(
                    topic="trains",
                    client=client,
                    history=NtfyTopicReader(topic="trains", client=client),
                ),
                NtfyNoMatchNotificationService(topic="trains", client=client),
            ),
        ),
    )


async def run(scenario: Scenario | None = None) -> list[httpx.Request]:
    ntfy = FakeNtfy(scenario=scenario or Scenario())
    client = httpx.AsyncClient(transport=httpx.MockTransport(ntfy.handle))
    await service_for(client, ntfy.scenario).run_once()
    return ntfy.posted


def bodies(requests: list[httpx.Request]) -> list[str]:
    return [request.content.decode() for request in requests]


def drop_titles(requests: list[httpx.Request]) -> list[str]:
    return [
        request.headers["Title"]
        for request in requests
        if request.headers["Title"] != NO_MATCH_TITLE
    ]


@pytest.mark.unit
@run_async
async def test_posts_drop_below_threshold() -> None:
    posted = await run()

    assert bodies(posted) == [message(QUOTE)]


@pytest.mark.unit
@run_async
async def test_all_new_drops_of_a_run_are_sent_in_one_message() -> None:
    later = QUOTE.model_copy(
        update={"departure": QUOTE.departure.replace(hour=7)}
    )

    posted = await run(Scenario(sources=(FakeSource(result=(QUOTE, later)),)))

    combined = f"{message(QUOTE)}\n{message(later)}"

    assert bodies(posted) == [combined]


@pytest.mark.unit
@run_async
async def test_drops_listed_in_combined_history_are_not_sent_again() -> None:
    later = QUOTE.model_copy(
        update={"departure": QUOTE.departure.replace(hour=7)}
    )
    combined = f"{message(QUOTE)}\n{message(later)}"

    posted = await run(
        Scenario(
            history=(combined,), sources=(FakeSource(result=(QUOTE, later)),)
        )
    )

    assert posted == []


@pytest.mark.unit
@run_async
async def test_only_undelivered_drops_are_sent_when_history_has_some() -> None:
    later = QUOTE.model_copy(
        update={"departure": QUOTE.departure.replace(hour=7)}
    )

    posted = await run(
        Scenario(
            history=(message(QUOTE),),
            sources=(FakeSource(result=(QUOTE, later)),),
        )
    )

    assert bodies(posted) == [message(later)]


@pytest.mark.unit
@run_async
async def test_price_at_or_above_threshold_sends_only_the_no_match_message() -> (
    None
):
    posted = await run(Scenario(sources=(FakeSource(result=(EXPENSIVE,)),)))

    assert [request.headers["Title"] for request in posted] == [
        "No train connections"
    ]


@pytest.mark.unit
@run_async
async def test_no_match_message_is_sent_once_across_runs() -> None:
    scenario = Scenario(sources=(FakeSource(result=(EXPENSIVE,)),))
    await run(scenario)

    assert await run(scenario) == []
    assert await NoMatchStore().load_notified() is True


@pytest.mark.unit
@run_async
async def test_drop_already_in_history_is_not_sent_again() -> None:
    posted = await run(Scenario(history=(message(QUOTE),)))

    assert posted == []


@pytest.mark.unit
@run_async
async def test_same_drop_from_two_sources_is_sent_once() -> None:
    posted = await run(
        Scenario(
            sources=(FakeSource(result=(QUOTE,)), FakeSource(result=(QUOTE,)))
        )
    )

    assert bodies(posted) == [message(QUOTE)]


@pytest.mark.unit
@run_async
async def test_same_train_listed_by_other_source_is_not_sent_again() -> None:
    bilkom = BilkomPriceQuote.model_validate(
        QUOTE.model_dump()
        | {
            "source": PriceSourceType.BILKOM,
            "train_label": "IC 1320 (Bilkom)",
            "price_pln": Decimal(41),
        }
    )

    posted = await run(
        Scenario(
            sources=(FakeSource(result=(QUOTE,)), FakeSource(result=(bilkom,)))
        )
    )

    assert bodies(posted) == [message(QUOTE)]


@pytest.mark.unit
@run_async
async def test_failed_source_does_not_stop_other_sources() -> None:
    posted = await run(
        Scenario(
            sources=(
                FakeSource(result=httpx.ConnectError("down")),
                FakeSource(result=(QUOTE,)),
            )
        )
    )

    assert bodies(posted) == [message(QUOTE)]


@pytest.mark.unit
@run_async
async def test_unreadable_topic_sends_no_drop() -> None:
    posted = await run(Scenario(read_status=500))

    assert drop_titles(posted) == []


@pytest.mark.unit
@run_async
async def test_invalid_config_sends_no_drop() -> None:
    posted = await run(
        Scenario(config="nowhere->krakow-glowny;2026-11-23T06:00;50")
    )

    assert drop_titles(posted) == []


@pytest.mark.unit
@run_async
async def test_unreadable_history_sends_nothing() -> None:
    assert await run(Scenario(history_read_status=500)) == []


@pytest.mark.unit
@run_async
async def test_failed_notification_does_not_raise() -> None:
    posted = await run(Scenario(post_status=500))

    assert bodies(posted) == [message(QUOTE)]


@pytest.mark.unit
def test_message_matches_quote_fields() -> None:
    quote = KoleoPriceQuote.model_validate(QUOTE.model_dump())

    assert message(quote) == (
        "warszawa-centralna -> krakow-glowny 23.11 06:04 IC 1320: "
        "45.5 PLN (koleo)\n"
        "https://koleo.pl/rozklad-pkp/warszawa-centralna/krakow-glowny/"
        "23-11-2026_06:04"
    )
