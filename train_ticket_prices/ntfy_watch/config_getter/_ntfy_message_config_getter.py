from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from train_ticket_prices.models import PriceWatchConfig
from train_ticket_prices.ntfy_watch._ntfy_notice_prefix import NOTICE_PREFIX
from train_ticket_prices.ntfy_watch._ntfy_topic_reader import (
    NtfySince,
    NtfyTopicReader,
)
from train_ticket_prices.ntfy_watch.config_getter._ntfy_config_parser import (
    NtfyConfigParser,
)
from train_ticket_prices.ntfy_watch.config_getter.types import (
    ConfigGetterType,
)


class NtfyMessageConfigGetter(BaseModel):
    """Gets the newest ntfy message containing ";" (ntfy keeps 12 hours)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: Literal[ConfigGetterType.NTFY_MESSAGE] = (
        ConfigGetterType.NTFY_MESSAGE
    )
    reader: NtfyTopicReader
    parser: NtfyConfigParser = Field(default_factory=NtfyConfigParser)

    async def get_config(self) -> PriceWatchConfig | Exception | None:
        messages = await self.reader.read_messages(NtfySince("all"))
        if isinstance(messages, Exception):
            return messages
        configs = tuple(
            message
            for message in messages
            if ";" in message and not message.startswith(NOTICE_PREFIX)
        )
        return self.parser.parse_config(configs[-1]) if configs else None
