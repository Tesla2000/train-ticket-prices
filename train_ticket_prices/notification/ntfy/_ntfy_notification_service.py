from logging import Logger, getLogger
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, InstanceOf, PrivateAttr

from train_ticket_prices.notification.ntfy._ntfy_batch_service import (
    NtfyBatchService,
)
from train_ticket_prices.notification.ntfy._ntfy_drop_key_service import (
    NtfyDropKeyService,
)
from train_ticket_prices.notification.ntfy._ntfy_drop_message_service import (
    NtfyDropMessageService,
)
from train_ticket_prices.notification.ntfy._ntfy_topic_reader import (
    NtfyTopicReader,
)
from train_ticket_prices.notification.types import NotificationType
from train_ticket_prices.postgres import PostgresSentStore
from train_ticket_prices.price_source import PriceQuote


class NtfyNotificationService(BaseModel):
    """Queues drops on notify, posts them to ntfy as plain text on flush.

    The first drop loads the keys of the drops already sent, read from history
    as text lines whichever kind of history it is. Each batch posted is recorded
    in history. A drop is skipped when its key is already sent or queued, so one
    train listed by two sources is sent once. When the sent keys cannot be read,
    every drop is skipped.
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
    history: NtfyTopicReader | PostgresSentStore
    pending: list[PriceQuote] = Field(default_factory=list, exclude=True)
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )
    _sent: frozenset[str] | Exception | None = PrivateAttr(default=None)

    async def notify(self, quote: PriceQuote) -> None:
        reason = await self._skip_reason(quote)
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

    async def _load_sent(self) -> frozenset[str] | Exception:
        if self._sent is None:
            self._sent = await self._read_sent()
            if isinstance(self._sent, Exception):
                self.logger.warning(
                    "sent history unavailable, notifying nothing: %s",
                    self._sent,
                )
        return self._sent

    async def _read_sent(self) -> frozenset[str] | Exception:
        texts = await self.history.read_messages()
        if isinstance(texts, Exception):
            return texts
        return frozenset(
            self.keys.extract_key(line)
            for text in texts
            for line in text.splitlines()
        )

    async def _skip_reason(self, quote: PriceQuote) -> str | None:
        sent = await self._load_sent()
        if isinstance(sent, Exception):
            return "history unavailable"
        key = self._key(quote)
        if key in sent:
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
            await self._record(content)
        return None

    async def _record(self, content: str) -> None:
        error = await self.history.record_sent(tuple(content.splitlines()))
        if error is not None:
            self.logger.error("sent drops not recorded: %s", error)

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
