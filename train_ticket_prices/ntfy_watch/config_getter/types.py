from enum import StrEnum, auto


class ConfigGetterType(StrEnum):
    NTFY_MESSAGE = auto()
    FILE = auto()
    GIT_BRANCH = auto()
    POSTGRES = auto()
