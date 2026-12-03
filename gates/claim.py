"""A claim is not a verdict.

The reviewer may say "approved", or say "tests passed". Neither is accepted because it was said.
It is accepted only when the run earned it, and every check the claim mentions actually ran.
"""
from __future__ import annotations

from .report import Report, VERDICTS


def accept_claim(claim: str, report: Report, claimed_checks: dict[str, str] | None = None) -> tuple[bool, str]:
    claim = str(claim).upper()
    if claim not in VERDICTS:
        return False, f"unknown claim: {claim}"

    if not report.checks_ran():
        return False, "no check ran, so no verdict is accepted"

    earned = report.earned_verdict()
    if claim != earned:
        return False, f"the claim says {claim}, the run earned {earned}"

    if not report.is_clean():
        missing = [t.tool for t in report.tool_results if t.status != "ok"]
        return False, "the claim asserts a clean run, but " + ", ".join(missing) + " did not run"

    for tool, value in (claimed_checks or {}).items():
        if tool == "tests":
            if not (report.test_run and report.test_run.ran):
                return False, f"claimed {tool} {value}, but the test run did not run"
        elif not any(t.tool == tool and t.status == "ok" for t in report.tool_results):
            return False, f"claimed {tool} {value}, but {tool} was never run"

    return True, ""
