import sys
from types import ModuleType


class Error(Exception):
    """Stands in for psycopg.Error."""


class OperationalError(Error):
    """Stands in for psycopg.OperationalError."""


class UndefinedTableError(Error):
    """Stands in for psycopg.errors.UndefinedTable."""


class AsyncConnection:
    """Stands in for psycopg.AsyncConnection. Tests patch connect."""

    @classmethod
    async def connect(cls, conninfo: str) -> "AsyncConnection":
        raise NotImplementedError(conninfo)


class SQL:
    """Stands in for psycopg.sql.SQL."""

    def __init__(self, text: str) -> None:
        self.text = text

    def format(self, *_identifiers: object) -> "SQL":
        return self


def install_psycopg_stub() -> None:
    """Registers psycopg in sys.modules so tests never import the driver.

    Runs on import of this module, which conftest imports before anything
    from train_ticket_prices, since that package imports psycopg.
    """
    psycopg = ModuleType("psycopg")
    errors = ModuleType("psycopg.errors")
    sql = ModuleType("psycopg.sql")
    psycopg.Error = Error
    psycopg.OperationalError = OperationalError
    psycopg.AsyncConnection = AsyncConnection
    psycopg.errors = errors
    psycopg.sql = sql
    errors.UndefinedTable = UndefinedTableError
    sql.SQL = SQL
    sql.Identifier = (
        str  # takes the table name, as psycopg.sql.Identifier does
    )
    sys.modules["psycopg"] = psycopg
    sys.modules["psycopg.errors"] = errors
    sys.modules["psycopg.sql"] = sql


install_psycopg_stub()
