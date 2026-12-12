from enum import StrEnum, auto


class ConfigSaverType(StrEnum):
    FILE = auto()
    GIT_BRANCH = auto()
    POSTGRES = auto()
