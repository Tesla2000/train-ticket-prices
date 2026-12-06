from logging import Logger, getLogger

import httpx
from pydantic import BaseModel, ConfigDict, Field, InstanceOf

from train_ticket_prices.notification.ntfy import NtfyNotificationService
from train_ticket_prices.ntfy_watch._ntfy_notice_prefix import NOTICE_PREFIX
from train_ticket_prices.ntfy_watch._ntfy_topic_reader import (
    NtfySince,
    NtfyTopicReader,
)
from train_ticket_prices.ntfy_watch.config_getter._ntfy_config_parser import (
    NtfyConfigParser,
)


class NtfyConfigNoticeService(BaseModel):
    """Posts a notice when the newest config message is invalid.

    The config is read from the reader's topic and the notice goes to the
    notifier's topic. `history` lists the notifier's topic, so a notice that
    was already sent is not sent again.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    reader: NtfyTopicReader
    notifier: NtfyNotificationService
    parser: NtfyConfigParser = Field(default_factory=NtfyConfigParser)
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )

    async def notify(self, history: tuple[str, ...]) -> None:
        messages = await self.reader.read_messages(NtfySince("all"))
        if isinstance(messages, Exception):
            self.logger.warning("config unavailable, no notice: %s", messages)
            return
        configs = tuple(
            message
            for message in messages
            if ";" in message and not message.startswith(NOTICE_PREFIX)
        )
        if not configs:
            return
        newest = configs[-1]
        error = self.parser.parse_config(newest)
        if not isinstance(error, Exception):
            return
        notice = self._format_notice(newest, error)
        if notice in history:
            return
        await self._post(notice)

    @staticmethod
    def _format_notice(message: str, error: Exception) -> str:
        return (
            f"{NOTICE_PREFIX} the newest config message is invalid, so the "
            "previous config stays in use.\n"
            f"Message: {message}\n"
            f"Error: {error}\n"
            "Send each alert as origin->destination;start->end;max_price_in_PLN, "
            "separated with spaced, for example:\n"
            "warszawa-centralna->krakow-glowny;"
            "2026-11-23T06:00->2026-11-23T12:00;50"
        )

    async def _post(self, notice: str) -> None:
        try:
            response = await self.notifier.client.post(
                f"{self.notifier.server_url}/{self.notifier.topic}",
                content=notice,
                headers={"Title": "Price watch config"},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            self.logger.warning("config notice not posted: %s", error)
