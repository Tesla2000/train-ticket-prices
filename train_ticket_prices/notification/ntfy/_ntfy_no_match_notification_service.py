from logging import Logger, getLogger
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, InstanceOf, PrivateAttr

from train_ticket_prices.git_state import NoMatchStore
from train_ticket_prices.notification.types import NotificationType
from train_ticket_prices.postgres import PostgresNoMatchStore
from train_ticket_prices.price_source import PriceQuote

AnyNoMatchStore = Annotated[
    NoMatchStore | PostgresNoMatchStore,
    Field(discriminator="type"),
]


class NtfyNoMatchNotificationService(BaseModel):
    """Tells once that no ticket below the threshold was found.

    notify only notes that a drop came. flush then clears that note: with no
    drop it posts the message unless the state branch says it was already
    posted, and a drop clears that record so the next empty run tells again.
    When the record cannot be read nothing is sent.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[NotificationType.NTFY_NO_MATCH] = (
        NotificationType.NTFY_NO_MATCH
    )
    server_url: str = "https://ntfy.sh"
    topic: str
    title: str = "No train connections"
    message: str = "No tickets below the threshold were found"
    client: InstanceOf[httpx.AsyncClient] = Field(
        exclude=True, default_factory=httpx.AsyncClient
    )
    store: AnyNoMatchStore = Field(default_factory=NoMatchStore)
    logger: InstanceOf[Logger] = Field(
        exclude=True, default_factory=lambda: getLogger(__name__)
    )
    _dropped: bool = PrivateAttr(default=False)

    async def notify(self, quote: PriceQuote) -> None:  # ruff: ignore[unused-method-argument]
        self._dropped = True

    async def flush(self) -> None:
        dropped = self._dropped
        self._dropped = False
        notified = await self.store.load_notified()
        if isinstance(notified, Exception):
            self.logger.warning("no-match record unreadable: %s", notified)
        elif dropped and notified:
            await self._save(notified=False)
        elif not dropped and not notified and await self._post():
            await self._save(notified=True)

    async def _post(self) -> bool:
        try:
            response = await self.client.post(
                f"{self.server_url}/{self.topic}",
                content=self.message,
                headers={"Title": self.title},
            )
            response.raise_for_status()
        except httpx.HTTPError as error:
            self.logger.warning("no-match message not posted: %s", error)
            return False
        return True

    async def _save(self, *, notified: bool) -> None:
        error = await self.store.save_notified(notified=notified)
        if error is not None:
            self.logger.warning("no-match record not saved: %s", error)
