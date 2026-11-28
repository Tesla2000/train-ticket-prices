import asyncio
from asyncio.subprocess import PIPE
from subprocess import (  # ruff: ignore[suspicious-subprocess-import] running git is this service's job
    CalledProcessError,
)

from pydantic import BaseModel, ConfigDict

GitCommandError = CalledProcessError


class GitCommandService(BaseModel):
    """Runs git in the current directory and returns its standard output."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    executable: str = "git"

    async def run_git(
        self, *args: str, stdin: str = ""
    ) -> str | GitCommandError | OSError:
        try:
            process = await asyncio.create_subprocess_exec(
                self.executable, *args, stdin=PIPE, stdout=PIPE, stderr=PIPE
            )
        except OSError as error:
            return error
        stdout, stderr = await process.communicate(stdin.encode())
        if process.returncode:
            return GitCommandError(
                process.returncode,
                (self.executable, *args),
                stdout.decode(),
                stderr.decode(),
            )
        return stdout.decode()
