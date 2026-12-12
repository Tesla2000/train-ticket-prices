from os import environ

import psycopg
from psycopg import errors, sql
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class PostgresConfigStore(BaseModel):
    """Keeps text in one row of a Postgres table.

    The url is POSTGRES_URL unless one is given. The table is created on the
    first write, and a missing table reads as no text.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: SecretStr = Field(
        default_factory=lambda: SecretStr(environ.get("POSTGRES_URL", ""))
    )
    table_name: str = "price_watch_config"
    key: str = "config"

    async def read_text(self) -> str | psycopg.Error | None:
        """Reads the row.

        Returns:
            The stored text, or None when the table or the row is missing.
        """
        try:
            async with await psycopg.AsyncConnection.connect(
                self.url.get_secret_value()
            ) as connection:
                cursor = await connection.execute(
                    sql.SQL("SELECT config FROM {} WHERE name = %s").format(
                        sql.Identifier(self.table_name)
                    ),
                    (self.key,),
                )
                row = await cursor.fetchone()
        except errors.UndefinedTable:
            return None
        except psycopg.Error as error:
            return error
        return None if row is None else row[0]

    async def write_text(self, text: str) -> psycopg.Error | None:
        table = sql.Identifier(self.table_name)
        try:
            async with await psycopg.AsyncConnection.connect(
                self.url.get_secret_value()
            ) as connection:
                await connection.execute(
                    sql.SQL(
                        "CREATE TABLE IF NOT EXISTS {} "
                        "(name TEXT PRIMARY KEY, config TEXT NOT NULL)"
                    ).format(table)
                )
                await connection.execute(
                    sql.SQL(
                        "INSERT INTO {} (name, config) VALUES (%s, %s) "
                        "ON CONFLICT (name) DO UPDATE "
                        "SET config = EXCLUDED.config"
                    ).format(table),
                    (self.key, text),
                )
        except psycopg.Error as error:
            return error
        return None
