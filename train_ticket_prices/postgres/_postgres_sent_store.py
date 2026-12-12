from datetime import timedelta
from os import environ

import psycopg
from psycopg import errors, sql
from pydantic import BaseModel, ConfigDict, Field, SecretStr


class PostgresSentStore(BaseModel):
    """Keeps the lines of sent messages, one row per line, in a Postgres table.

    A line sent longer ago than window is no longer read, so its drop can be
    sent again, as with the ntfy history window. The url is POSTGRES_URL
    unless one is given.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: SecretStr = Field(
        default_factory=lambda: SecretStr(environ.get("POSTGRES_URL", ""))
    )
    table_name: str = "price_watch_sent"
    window: timedelta = timedelta(hours=12)

    async def read_messages(self) -> tuple[str, ...] | psycopg.Error:
        """Reads the lines sent within the window.

        Returns:
            The lines, or an empty tuple when the table does not exist yet.
        """
        try:
            async with await psycopg.AsyncConnection.connect(
                self.url.get_secret_value()
            ) as connection:
                cursor = await connection.execute(
                    sql.SQL(
                        "SELECT message FROM {} WHERE sent_at > now() - %s"
                    ).format(sql.Identifier(self.table_name)),
                    (self.window,),
                )
                rows = await cursor.fetchall()
        except errors.UndefinedTable:
            return ()
        except psycopg.Error as error:
            return error
        return tuple(row[0] for row in rows)

    async def record_sent(
        self, posted: tuple[str, ...]
    ) -> psycopg.Error | None:
        table = sql.Identifier(self.table_name)
        try:
            async with await psycopg.AsyncConnection.connect(
                self.url.get_secret_value()
            ) as connection:
                await connection.execute(
                    sql.SQL(
                        "CREATE TABLE IF NOT EXISTS {} (message TEXT "
                        "PRIMARY KEY, sent_at TIMESTAMPTZ NOT NULL "
                        "DEFAULT now())"
                    ).format(table)
                )
                for line in posted:
                    await connection.execute(
                        sql.SQL(
                            "INSERT INTO {} (message) VALUES (%s) "
                            "ON CONFLICT (message) DO UPDATE "
                            "SET sent_at = now()"
                        ).format(table),
                        (line,),
                    )
        except psycopg.Error as error:
            return error
        return None
