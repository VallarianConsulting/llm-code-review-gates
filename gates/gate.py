"""The verdict gate: read an answer, then act on it.

The rule that matters is the order: read it strictly, and if it cannot be read, escalate. An
answer in a shape we did not expect is not treated as an approval, because the absence of a
problem is not the same as a statement that there is no problem.
"""
from __future__ import annotations

import json
from typing import Any

from .model import ModelUnavailable
from .sink import Sink, SinkError

VERDICTS = ("APPROVE", "REQUEST_CHANGES", "ESCALATE")

SYSTEM_PROMPT = """You are a gatekeeper reviewer. An agent has finished work on an issue. Read the
work against the acceptance criteria and return one verdict.

Return JSON with a single "verdict" field, one of APPROVE, REQUEST_CHANGES, ESCALATE, and an
optional "reason" string. Output only valid JSON: no markdown, no code fences, no explanation.

VERDICTS:
- APPROVE: the work is complete and correct.
- REQUEST_CHANGES: there are problems that can be fixed.
- ESCALATE: something is seriously wrong and a person has to look.
"""

USER_TEMPLATE = """ISSUE
Title: {title}
Description: {description}
Acceptance criteria: {acceptance_criteria}

WORK REPORTED (last {max_lines} lines):
{work}

RECENT MESSAGES:
{messages}

Review the work. Return {{"verdict": "..."}}.
"""


def build_user_prompt(issue: dict, work: str, messages: list[str] | None = None, max_lines: int = 500) -> str:
    trimmed = "\n".join(work.splitlines()[-max_lines:])
    return USER_TEMPLATE.format(
        title=issue.get("title", ""),
        description=issue.get("description", ""),
        acceptance_criteria=issue.get("acceptance_criteria", ""),
        max_lines=max_lines,
        work=trimmed,
        messages="\n".join(messages or []),
    )


def parse_verdict(text: str) -> tuple[str, str]:
    """Strict JSON only. Anything that cannot be read becomes an escalation, never an approval."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return "ESCALATE", "the answer is not valid JSON, so nothing can be read from it"
    if not isinstance(data, dict):
        return "ESCALATE", "the answer is JSON but not an object"
    verdict = str(data.get("verdict", "")).upper()
    if not verdict:
        return "ESCALATE", "the answer has no verdict field"
    if verdict not in VERDICTS:
        return "ESCALATE", f"unknown verdict in the answer: {verdict}"
    return verdict, str(data.get("reason", ""))


def apply_verdict(verdict: str | None, issue_id: str, reason: str, sink: Sink) -> dict[str, Any]:
    if verdict is None:
        return {"success": False, "action": "none", "error": f"inconclusive: {reason}"}

    try:
        if verdict == "APPROVE":
            sink.transition(issue_id, "DONE")
            return {"success": True, "action": "transition", "error": None}
        if verdict == "REQUEST_CHANGES":
            sink.comment(issue_id, reason or "no reason given")
            return {"success": True, "action": "comment", "error": None}
        if verdict == "ESCALATE":
            sink.escalate(issue_id, reason or "gatekeeper escalation")
            return {"success": True, "action": "escalated", "error": None}
    except SinkError as exc:
        return {"success": False, "action": _action_name(verdict), "error": str(exc)}

    return {"success": False, "action": "none", "error": f"unhandled verdict: {verdict}"}


def _action_name(verdict: str) -> str:
    return {"APPROVE": "transition", "REQUEST_CHANGES": "comment", "ESCALATE": "escalated"}[verdict]


def review(model, issue: dict, work: str, sink: Sink | None = None, messages: list[str] | None = None) -> dict[str, Any]:
    """Ask, read, act. An unreachable model proves nothing, so nothing is written and the result
    is inconclusive."""
    try:
        answer = model.complete(SYSTEM_PROMPT, build_user_prompt(issue, work, messages))
    except ModelUnavailable as exc:
        return {"verdict": None, "reason": str(exc), "inconclusive": True, "applied": None}

    verdict, reason = parse_verdict(answer)
    applied = apply_verdict(verdict, issue.get("id", ""), reason, sink) if sink is not None else None
    return {"verdict": verdict, "reason": reason, "inconclusive": False, "applied": applied}
