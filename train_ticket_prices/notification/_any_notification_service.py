from typing import Annotated

from pydantic import Field

from train_ticket_prices.notification._console_notification_service import (
    ConsoleNotificationService,
)
from train_ticket_prices.notification.ntfy import (
    NtfyNoMatchNotificationService,
    NtfyNotificationService,
)

AnyNotificationService = Annotated[
    ConsoleNotificationService
    | NtfyNotificationService
    | NtfyNoMatchNotificationService,
    Field(discriminator="type"),
]
