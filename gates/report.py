"""The shapes the battery produces, and the rules for what counts as a blocker.

Keeping these apart from the runners is deliberate: the verdict rules are the part a client
reads, and they must be readable without reading a runner.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

BLOCKING_SEVERITIES = {"CRITICAL", "HIGH"}

# A tool that is not installed, timed out, or had nothing to look at cannot prove anything, so it
# does not block. It is still reported, and a run where a check did not run is not called clean.
FAIL_OPEN_STATUSES = {"not_installed", "timeout", "skipped", "error"}

VERDICTS = ("APPROVED", "REQUEST_CHANGES")


@dataclass
class Finding:
    tool: str
    severity: str
    file: str
    line: int | None
    rule_id: str
    message: str


@dataclass
class TestRunResult:
    ran: bool = False
    exit: int | None = None
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    error: str | None = None


@dataclass
class ToolResult:
    tool: str
    status: str  # ok | error | skipped | not_installed | timeout
    error: str | None = None
    findings: list[Finding] = field(default_factory=list)
    test_run: TestRunResult | None = None


@dataclass
class ScopeCheck:
    changed_files: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    allowed_write_configured: bool = False


@dataclass
class Report:
    root: str
    mode: str = "in_repo"  # in_repo | out_of_repo
    touched: list[str] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    test_run: TestRunResult | None = None
    conflict_markers: list[str] = field(default_factory=list)
    anti_pattern_hits: list[Finding] = field(default_factory=list)
    scope: ScopeCheck = field(default_factory=ScopeCheck)
    scanned: bool = False  # the pattern scan is a check too; it runs without any tool installed
    declared: int = 0      # how many checks the run was configured to run

    def ran_checks(self) -> list[ToolResult]:
        return [t for t in self.tool_results if t.status == "ok"]

    def checks_ran(self) -> bool:
        return bool(self.ran_checks()) or self.scanned or bool(self.test_run and self.test_run.ran)

    def has_blocker(self) -> bool:
        if self.conflict_markers:
            return True
        if self.scope.out_of_scope:
            return True
        if self.anti_pattern_hits:
            return True
        if self.test_run and self.test_run.ran and self.test_run.exit not in (0, None):
            return True
        for tr in self.tool_results:
            for f in tr.findings:
                if f.severity in BLOCKING_SEVERITIES:
                    return True
        return False

    def is_clean(self) -> bool:
        """Clean means every declared check actually ran and nothing blocked. An unrun check is not a pass."""
        if self.has_blocker():
            return False
        if not self.checks_ran():
            return False
        if len(self.ran_checks()) != self.declared:
            return False
        if self.test_run and not self.test_run.ran:
            return False
        return all(t.status == "ok" for t in self.tool_results)

    def earned_verdict(self) -> str:
        return "REQUEST_CHANGES" if self.has_blocker() else "APPROVED"

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "mode": self.mode,
            "touched": self.touched,
            "tool_results": [
                {**asdict(t), "test_run": asdict(t.test_run) if t.test_run else None}
                for t in self.tool_results
            ],
            "test_run": asdict(self.test_run) if self.test_run else None,
            "conflict_markers": self.conflict_markers,
            "anti_pattern_hits": [asdict(f) for f in self.anti_pattern_hits],
            "scope": asdict(self.scope),
            "scanned": self.scanned,
            "recommended_verdict": self.earned_verdict(),
        }

    def render(self) -> str:
        lines = [f"battery report — {self.root} (mode={self.mode})"]
        lines.append(f"changed: {', '.join(self.touched) if self.touched else 'nothing'}")
        for t in self.tool_results:
            if t.test_run is not None:
                continue  # reported below as a test run, not as a tool line
            lines.append(f"  {t.tool}: {t.status}" + (f" ({t.error})" if t.error else ""))
            for f in t.findings:
                lines.append(f"    {f.severity} {f.file}:{f.line} {f.rule_id} {f.message}")
        if self.test_run:
            lines.append(
                f"  test run: {'ran' if self.test_run.ran else 'did not run'} exit={self.test_run.exit} "
                f"passed={self.test_run.passed} failed={self.test_run.failed} skipped={self.test_run.skipped}"
                + (f" ({self.test_run.error})" if self.test_run.error else "")
            )
        if self.conflict_markers:
            lines.append(f"  conflict markers: {', '.join(self.conflict_markers)}")
        for f in self.anti_pattern_hits:
            lines.append(f"  anti-pattern {f.file}:{f.line} {f.rule_id} {f.message}")
        if self.scope.allowed_write_configured:
            lines.append(f"  scope: {'out of scope: ' + ', '.join(self.scope.out_of_scope) if self.scope.out_of_scope else 'ok'}")
        else:
            lines.append("  scope: not configured, so nothing here can be out of it")
        lines.append(f"pattern scan: {'ran over added lines' if self.scanned else 'not run'}")
        lines.append(f"verdict earned: {self.earned_verdict()}")
        return "\n".join(lines)

    def short_summary(self) -> str:
        """One line for a log: ``battery: <N> tools, <F> findings, <P> tests passed, scope=<ok|bad>, verdict=<token>``."""
        n_tools = len(self.tool_results)
        n_findings = sum(len(t.findings) for t in self.tool_results) + len(self.anti_pattern_hits)
        n_passed = self.test_run.passed if self.test_run and self.test_run.ran else 0
        scope_label = "bad" if self.scope.out_of_scope else "ok"
        return (
            f"battery: {n_tools} tools, {n_findings} findings, {n_passed} tests passed, "
            f"scope={scope_label}, verdict={self.earned_verdict()}"
        )


def as_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, default=str)
