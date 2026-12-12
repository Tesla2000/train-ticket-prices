from enum import StrEnum, auto


class NoMatchStoreType(StrEnum):
    GIT_BRANCH = auto()
    POSTGRES = auto()
