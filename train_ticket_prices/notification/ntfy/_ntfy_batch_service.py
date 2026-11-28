from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.notification.ntfy._ntfy_drop_message_service import (
    NtfyDropMessageService,
)
from train_ticket_prices.price_source import PriceQuote


class NtfyBatchService(BaseModel):
    """Joins drops into ntfy message bodies under the size limit."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # ntfy turns longer message bodies into an attachment instead of plain text.
    max_body_bytes: int = 4000
    messages: NtfyDropMessageService = Field(
        default_factory=NtfyDropMessageService
    )
    separator: str = "\n"

    def batch_messages(
        self, quotes: tuple[PriceQuote, ...]
    ) -> tuple[str, ...]:
        """Joins drops into bodies of at most max_body_bytes, so ntfy keeps them as text.

        Returns:
            Message bodies, each within the size limit.
        """
        texts = tuple(self.messages.format_message(quote) for quote in quotes)
        batches: tuple[str, ...] = ()
        for text in texts:
            batches = self._join(batches, text)
        return batches

    def _join(self, batches: tuple[str, ...], text: str) -> tuple[str, ...]:
        if batches and self._fits(f"{batches[-1]}{self.separator}{text}"):
            return (*batches[:-1], f"{batches[-1]}{self.separator}{text}")
        return (*batches, text)

    def _fits(self, body: str) -> bool:
        return len(body.encode()) <= self.max_body_bytes
