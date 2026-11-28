from logging import Logger, getLogger
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, InstanceOf

from train_ticket_prices.notification.ntfy._ntfy_batch_service import (
    NtfyBatchService,
)
from train_ticket_prices.notification.ntfy._ntfy_drop_key_service import (
    NtfyDropKeyService,
)
from train_ticket_prices.notification.ntfy._ntfy_drop_message_service import (
    NtfyDropMessageService,
)
from train_ticket_prices.notification.types import NotificationType
from train_ticket_prices.price_source import PriceQuote


class NtfyNotificationService(BaseModel):
    """Queues drops on notify, posts them to ntfy as plain text on flush.

    `sent` holds keys from history; a drop is skipped when its key is in
    `sent` or already queued, so one train listed by two sources is sent once.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[NotificationType.NTFY] = NotificationType.NTFY
    server_url: str = "https://ntfy.sh"
    topic: str
    title: str = "Train price drop"
    client: InstanceOf[httpx.AsyncClient] = Field(
        exclude=True, default_factory=httpx.AsyncClient
    )
    batcher: NtfyBatchService = Field(default_factory=NtfyBatchService)
    keys: NtfyDropKeyService = Field(default_factory=NtfyDropKeyService)
    messages: NtfyDropMessageService = Field(
        default_factory=NtfyDropMessageService
    )
    sent: frozenset[str] = frozenset()
    pending: list[PriceQuote] = Field(default_factory=list, exclude=True)
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )

    async def notify(self, quote: PriceQuote) -> None:
        reason = self._skip_reason(quote)
        if reason is None:
            self.pending.append(quote)
        else:
            self.logger.info(
                "skipped, %s: %s (%s)",
                reason,
                self._key(quote),
                quote.source.value,
            )

    async def flush(self) -> httpx.HTTPError | None:
        """Posts queued drops in batches under the size limit, then clears the queue.

        Returns:
            The first HTTP error met while posting, or None when every batch posted.
        """
        contents = self.batcher.batch_messages(tuple(self.pending))
        self.pending.clear()
        return await self._post_all(contents)

    def _key(self, quote: PriceQuote) -> str:
        return self.keys.extract_key(self.messages.format_message(quote))

    def _skip_reason(self, quote: PriceQuote) -> str | None:
        key = self._key(quote)
        if key in self.sent:
            return "already in history"
        return (
            "already listed this run" if key in self._queued_keys() else None
        )

    def _queued_keys(self) -> set[str]:
        return {self._key(queued) for queued in self.pending}

    async def _post_all(
        self, contents: tuple[str, ...]
    ) -> httpx.HTTPError | None:
        for content in contents:
            error = await self._post(content)
            if error is not None:
                return error
        return None

    async def _post(self, content: str) -> httpx.HTTPError | None:
        try:
            response = await self.client.post(
                f"{self.server_url}/{self.topic}",
                content=content,
                headers={"Title": self.title},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            return error
        return None
