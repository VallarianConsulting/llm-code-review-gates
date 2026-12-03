"""The battery: run every check that can be run, then let the report state the verdict.

Two rules decide everything here, and both came from real failures:

1. A verdict is not accepted on the word of the model that produced it. It is accepted when the
   checks ran and nothing blocked.
2. The check has to look at the right thing: the lines the change added, the root the write
   scope actually points at, and the interpreter the repo itself provides.

Tools that are not installed, timed out, or had nothing to look at do not block — they cannot
prove anything. They are reported, and a run where a check did not run is never called clean.
"""
from __future__ import annotations

import os
from pathlib import Path

from .diff import FixtureDiff
from .patterns import conflict_markers, scan_added_lines
from .report import Report, ScopeCheck
from .runners import RunnerContext


def resolve_root_and_mode(root, scope: list[Path] | None) -> tuple[Path, bool]:
    """Where the check runs, and whether the write scope points outside the repo.

    A scope that lives outside the repo is not a mistake to report — it is what the operator
    asked for. Scanning the repo for it finds nothing, so the effective root switches and the
    diff-based checks stop, because there is no diff against a directory.
    """
    if not scope:
        return Path(root).resolve(), False
    r = Path(root).resolve()
    for p in scope:
        p = Path(p).resolve()
        if p == r or r in p.parents or p in r.parents:
            return r, False
    return Path(scope[0]).resolve(), True


def pick_interpreter(root) -> str:
    """The repo's own interpreter when it has one. A system binary is a fallback, not the choice."""
    venv = Path(root) / ".venv" / "bin" / "python"
    if venv.exists():
        return str(venv)
    return "python3"


def run_battery(
    root,
    touched: list[str],
    runners,
    scope: list[Path] | None = None,
    diff=None,
    patterns=None,
) -> Report:
    eff, out_of_repo = resolve_root_and_mode(root, scope)
    mode = "out_of_repo" if out_of_repo else "in_repo"
    d = diff if diff is not None else FixtureDiff()

    if out_of_repo:
        files = sorted(p.name for p in Path(eff).rglob("*") if p.is_file())
    else:
        files = list(touched)

    # The report shows the root as it was given, not the resolved absolute path of whoever ran it.
    display_root = str(scope[0]) if out_of_repo else str(root)
    report = Report(root=display_root, mode=mode, touched=files, declared=len(runners))

    if scope:
        check = ScopeCheck(changed_files=files, allowed_write_configured=True)
        allowed = [Path(p).resolve() for p in scope]
        for rel in files:
            full = Path(eff).resolve() / rel if not out_of_repo else Path(eff).resolve() / rel
            if not any(full == a or a in full.parents or full in a.parents for a in allowed):
                check.out_of_scope.append(rel)
        report.scope = check

    if not out_of_repo:
        report.conflict_markers = conflict_markers(files, d)
        if patterns:
            report.scanned = True
            report.anti_pattern_hits = scan_added_lines(files, patterns, d)

    ctx = RunnerContext(root=eff, files=files, interpreter=pick_interpreter(root), diff=d, mode=mode)
    for runner in runners:
        result = runner.run(ctx)
        report.tool_results.append(result)
        if result.test_run is not None:
            report.test_run = result.test_run

    return report
