"""Check runners. A runner is anything that can be pointed at the change and returns findings.

The real ones are thin wrappers over a command: what a tool prints is a shape we parse, so the
shape is stated here rather than hidden in a shell pipeline. The stub is what the tests and the
sample run use, so the whole thing can be proven offline without any tool installed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .report import Finding, TestRunResult, ToolResult


@dataclass
class RunnerContext:
    root: Path
    files: list[str]
    interpreter: str
    diff: Any
    mode: str


def parse_json(text: str) -> list[Finding]:
    """Shape: a JSON array of {"rule","severity","file","line","message"}."""
    try:
        data = json.loads(text or "[]")
    except json.JSONDecodeError:
        return []
    out = []
    for item in data if isinstance(data, list) else []:
        out.append(
            Finding(
                tool="",
                severity=str(item.get("severity", "LOW")).upper(),
                file=str(item.get("file", "")),
                line=int(item["line"]) if item.get("line") not in (None, "") else None,
                rule_id=str(item.get("rule") or item.get("ruleId") or ""),
                message=str(item.get("message", "")),
            )
        )
    return out


def parse_colons(text: str) -> list[Finding]:
    """Shape: one finding per line as ``file:line:SEVERITY message``."""
    out = []
    for raw in text.splitlines():
        parts = raw.split(":", 3)
        if len(parts) < 4:
            continue
        out.append(Finding(tool="", severity=parts[2].strip().upper(), file=parts[0], line=_int(parts[1]), rule_id="", message=parts[3].strip()))
    return out


def parse_gitleaks(text: str) -> list[Finding]:
    """Shape: gitleaks JSON, one object per match. A secret is always blocking."""
    findings = parse_json(text)
    for f in findings:
        f.severity = "CRITICAL"
    return findings


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass
class StubRunner:
    """A stand-in check. It reports what it was told to report, so a test can prove a rule."""

    name: str
    findings: list[Finding] = field(default_factory=list)
    status: str = "ok"
    error: str | None = None

    def run(self, ctx: RunnerContext) -> ToolResult:
        if ctx.mode == "out_of_repo":
            return ToolResult(self.name, "skipped", error="no diff against a directory")
        return ToolResult(self.name, self.status, self.error, list(self.findings))


@dataclass
class RunTestsRunner:
    """Running the tests is a check like any other, except that its result is counts."""

    exit_code: int | None = None
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    error: str | None = None

    def run(self, ctx: RunnerContext) -> ToolResult:
        ran = self.exit_code is not None
        test_run = TestRunResult(
            ran=ran,
            exit=self.exit_code,
            passed=self.passed,
            failed=self.failed,
            skipped=self.skipped,
            error=self.error,
        )
        return ToolResult("test run", "ok" if ran else "skipped", self.error, [], test_run)


@dataclass
class SubprocessRunner:
    """A real check: a command template, a timeout, and the shape its output is parsed as.

    Placeholders in the command: ``{files}`` the changed files, ``{interpreter}`` the repo's own
    interpreter. A check that cannot run reports its status; it does not invent a finding.
    """

    name: str
    command: list[str]
    parse: Callable[[str], list[Finding]] = parse_json
    timeout: int = 60
    needs_diff: bool = True

    def run(self, ctx: RunnerContext) -> ToolResult:
        if ctx.mode == "out_of_repo" and self.needs_diff:
            return ToolResult(self.name, "skipped", error="no diff against a directory")
        tool = self.command[0]
        if not shutil.which(tool):
            return ToolResult(self.name, "not_installed", error=f"{tool} is not installed")
        args = [c.format(files=ctx.files, interpreter=ctx.interpreter) for c in self.command]
        try:
            done = subprocess.run(args, cwd=str(ctx.root), capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return ToolResult(self.name, "timeout", error=f"{self.timeout}s timeout")
        findings = self.parse(done.stdout)
        for f in findings:
            f.tool = self.name
        status = "ok" if done.returncode == 0 else "error"
        return ToolResult(self.name, status, None if done.returncode == 0 else f"exit {done.returncode}", findings)


def load_runner_config(path: Path) -> list[SubprocessRunner]:
    """Runners come from a data file so a check can be added without touching code."""
    raw = json.loads(Path(path).read_text())
    parsers = {"json": parse_json, "colons": parse_colons, "gitleaks": parse_gitleaks}
    out = []
    for entry in raw:
        out.append(
            SubprocessRunner(
                name=entry["name"],
                command=entry["command"],
                parse=parsers[entry.get("parse", "json")],
                timeout=int(entry.get("timeout", 60)),
                needs_diff=bool(entry.get("needs_diff", True)),
            )
        )
    return out
