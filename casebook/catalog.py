"""Discover the numbered query files and parse their header comments.

Every query file starts with a block of `-- Key: value` comment lines:

    -- Question: Which lanes earn the most revenue?
    -- Why it matters: ...
    -- Technique: ...
    -- Skills: window functions, CTE
    -- Assumptions: ...

Continuation lines (`--   more text`) are appended to the previous key.
This module is pure (file reading aside) so it is easy to test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

REQUIRED_KEYS = ("Question", "Why it matters", "Technique", "Skills", "Assumptions")
QUERY_DIR = Path(__file__).resolve().parent.parent / "sql" / "queries"
_FILE_RE = re.compile(r"^(\d{2})_([a-z0-9_]+)\.sql$")
_KEY_RE = re.compile(r"^--\s*([A-Z][A-Za-z ]+):\s*(.*)$")


@dataclass(frozen=True)
class QueryFile:
    number: str
    slug: str
    path: Path
    header: dict[str, str]
    sql: str

    @property
    def name(self) -> str:
        return f"{self.number}_{self.slug}"

    @property
    def section(self) -> str:
        return self.header.get("Section", "")

    @property
    def skills(self) -> list[str]:
        return [s.strip() for s in self.header.get("Skills", "").split(",") if s.strip()]


def parse_header(sql: str) -> dict[str, str]:
    """Parse the leading comment block into an ordered dict of key -> text."""
    header: dict[str, str] = {}
    last: str | None = None
    for raw in sql.splitlines():
        line = raw.rstrip()
        if not line.startswith("--"):
            break
        match = _KEY_RE.match(line)
        if match:
            last = match.group(1).strip()
            header[last] = match.group(2).strip()
        elif last is not None:
            extra = line[2:].strip()
            if extra:
                header[last] = f"{header[last]} {extra}".strip()
    return header


def missing_keys(header: dict[str, str]) -> list[str]:
    return [k for k in REQUIRED_KEYS if not header.get(k)]


def load_queries(directory: Path = QUERY_DIR) -> list[QueryFile]:
    queries = []
    for path in sorted(directory.glob("*.sql")):
        match = _FILE_RE.match(path.name)
        if not match:
            raise ValueError(f"query file name must look like 01_some_name.sql: {path.name}")
        sql = path.read_text(encoding="utf-8")
        queries.append(QueryFile(match.group(1), match.group(2), path, parse_header(sql), sql))
    numbers = [q.number for q in queries]
    if len(numbers) != len(set(numbers)):
        raise ValueError("duplicate query numbers")
    return queries


def find_query(queries: list[QueryFile], key: str) -> QueryFile:
    """Look a query up by number ('7' or '07'), full name or slug."""
    key = key.strip().removesuffix(".sql")
    for q in queries:
        if key.isdigit() and int(key) == int(q.number):
            return q
        if key in (q.name, q.slug):
            return q
    raise KeyError(f"no query matches {key!r}")


def catalog_markdown(queries: list[QueryFile]) -> str:
    """The README table: question -> skills -> file, grouped by section."""
    lines = ["| # | Question | SQL skills shown | File |", "|---|---|---|---|"]
    for q in queries:
        question = q.header.get("Question", "").replace("|", "\\|")
        skills = ", ".join(q.skills)
        lines.append(f"| {q.number} | {question} | {skills} | [`{q.path.name}`](sql/queries/{q.path.name}) |")
    return "\n".join(lines)
