"""The pattern list is data, not code, so a new pattern does not touch the scanner.

Matching runs over ADDED LINES ONLY. That is the whole point of this module: the data file
contains each pattern as a string, so a scanner that read whole files would flag its own
pattern list on every run.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .diff import FixtureDiff
from .report import Finding


@dataclass
class Pattern:
    name: str
    regex: str
    why: str

    def compiled(self) -> re.Pattern:
        return re.compile(self.regex)


def load_patterns(path: Path) -> list[Pattern]:
    raw = json.loads(Path(path).read_text())
    return [Pattern(name=p["name"], regex=p["regex"], why=p.get("why", "")) for p in raw]


def scan_added_lines(files: list[str], patterns: list[Pattern], diff) -> list[Finding]:
    """Every hit is a line this change introduced. Nothing else is reportable."""
    hits: list[Finding] = []
    for rel in files:
        for line, text in diff.added_lines(rel):
            for p in patterns:
                if p.compiled().search(text):
                    hits.append(
                        Finding(
                            tool="anti-pattern",
                            severity="HIGH",
                            file=rel,
                            line=line,
                            rule_id=p.name,
                            message=f"{p.name}: {text.strip()}" + (f" ({p.why})" if p.why else ""),
                        )
                    )
    return hits


CONFLICT_MARKERS = ("<<<<<<<", ">>>>>>>")


def conflict_markers(files: list[str], diff) -> list[str]:
    flagged = []
    for rel in files:
        for _line, text in diff.added_lines(rel):
            if text.startswith(CONFLICT_MARKERS):
                if rel not in flagged:
                    flagged.append(rel)
                break
    return sorted(flagged)
