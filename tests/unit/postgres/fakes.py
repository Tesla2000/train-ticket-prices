from unittest.mock import AsyncMock, MagicMock

URL = "postgresql://localhost/prices"


def fake_connection(
    row: tuple[str] | None = None, error: Exception | None = None
) -> MagicMock:
    cursor = MagicMock(
        fetchone=AsyncMock(return_value=row),
        fetchall=AsyncMock(return_value=[] if row is None else [row]),
    )
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    connection.__aexit__.return_value = False
    connection.execute = AsyncMock(return_value=cursor, side_effect=error)
    return connection
