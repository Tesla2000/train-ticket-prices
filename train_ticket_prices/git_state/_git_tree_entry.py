from pydantic import BaseModel, ConfigDict


class GitTreeEntry(BaseModel):
    """One line of a git tree listing, as `ls-tree` prints and `mktree` reads."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mode: str = "100644"
    kind: str = "blob"
    sha: str
    name: str

    @classmethod
    def parse_line(cls, line: str) -> "GitTreeEntry":
        meta, name = line.split("\t", 1)
        mode, kind, sha = meta.split()
        return cls(mode=mode, kind=kind, sha=sha, name=name)

    def format_line(self) -> str:
        return f"{self.mode} {self.kind} {self.sha}\t{self.name}\n"
