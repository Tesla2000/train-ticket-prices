from enum import StrEnum, auto


class NotificationType(StrEnum):
    NTFY = auto()
    NTFY_NO_MATCH = auto()
    CONSOLE = auto()
