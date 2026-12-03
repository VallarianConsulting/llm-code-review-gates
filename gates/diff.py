"""What a change actually added.

A scanner that reads whole files reports the pattern list it was handed, and reports code that
was already there before the change. Neither is the change. Everything here answers one
question: which lines did this change introduce?
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


@dataclass
class FixtureDiff:
    """A diff written by hand, for tests and for the sample run. line -> text."""

    entries: dict[str, list[tuple[int, str]]] = field(default_factory=dict)

    def files(self) -> list[str]:
        return sorted(self.entries)

    def added_lines(self, rel: str) -> list[tuple[int, str]]:
        return self.entries.get(rel, [])


class GitDiff:
    """The same shape, read from git. Only added lines, with the line numbers the diff reports."""

    def __init__(self, root, base: str = "HEAD"):
        self.root = str(root)
        self.base = base

    def files(self) -> list[str]:
        out = self._git(["diff", "--name-only", "-U0", self.base])
        return [l for l in out.splitlines() if l]

    def added_lines(self, rel: str) -> list[tuple[int, str]]:
        out = self._git(["diff", "-U0", self.base, "--", rel])
        lines: list[tuple[int, str]] = []
        line = 0
        for raw in out.splitlines():
            m = HUNK.match(raw)
            if m:
                line = int(m.group(1))
                continue
            if raw.startswith("+++") or raw.startswith("---"):
                continue
            if raw.startswith("+"):
                lines.append((line, raw[1:]))
                line += 1
        return lines

    def _git(self, args: list[str]) -> str:
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True).stdout
