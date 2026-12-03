"""Run the battery, check the claim, and exit with the honest code.

Exit codes, as stated in the README:
  0  clean — every check ran and nothing blocked
  1  failure — something blocked, or a claim contradicts what the run earned
  2  inconclusive — the run could not be judged as clean: nothing ran, or a declared check could not run
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .battery import run_battery
from .claim import accept_claim
from .diff import FixtureDiff, GitDiff
from .gate import review
from .model import config_from_env, Model
from .patterns import load_patterns
from .report import as_json
from .runners import load_runner_config
from .sink import HttpSink, MemorySink

EXIT_CLEAN = 0
EXIT_FAILURE = 1
EXIT_INCONCLUSIVE = 2

REPO = Path(__file__).resolve().parents[1]


def _list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def main(argv: list[str] | None = None, env: dict | None = None) -> int:
    env = env if env is not None else dict(os.environ)
    parser = argparse.ArgumentParser(description="Run a check battery over a change.")
    parser.add_argument("--root", required=True)
    parser.add_argument("--files", default="", help="changed files, comma separated")
    parser.add_argument("--diff-json", default="", help="a fixture diff JSON file: {\"path\": [[line, text], ...]}")
    parser.add_argument("--git", action="store_true", help="read the diff from git instead of a fixture")
    parser.add_argument("--config", default=str(REPO / "config" / "runners.json"))
    parser.add_argument("--patterns", default=str(REPO / "patterns" / "anti_patterns.json"))
    parser.add_argument("--scope", default="", help="paths a writer is allowed to write, comma separated")
    parser.add_argument("--claim", default="", help="the verdict the reviewer claimed")
    parser.add_argument("--claimed", default="", help="checks the claim relies on, as tool=value pairs")
    parser.add_argument("--issue", default="", help="issue id to act on when a model is configured")
    parser.add_argument("--work-file", default="", help="the work report to review")
    parser.add_argument("--sink", default="memory", choices=("memory", "http"))
    args = parser.parse_args(argv)

    root = Path(args.root)
    if args.git:
        diff = GitDiff(root)
        files = diff.files()
    else:
        fixture = json.loads(Path(args.diff_json).read_text()) if args.diff_json else {}
        diff = FixtureDiff({k: [(int(l), t) for l, t in v] for k, v in fixture.items()})
        files = _list(args.files) or diff.files()

    report = run_battery(
        root,
        files,
        load_runner_config(Path(args.config)),
        scope=_list(args.scope) or None,
        diff=diff,
        patterns=load_patterns(Path(args.patterns)),
    )

    print(report.render())
    print()
    print(report.short_summary())

    # A real finding is a failure even when a tool could not run; a run that could not be judged
    # at all is inconclusive, not clean.
    code = EXIT_FAILURE if report.has_blocker() else (EXIT_CLEAN if report.is_clean() else EXIT_INCONCLUSIVE)

    claimed_checks = {}
    for pair in _list(args.claimed):
        key, _, value = pair.partition("=")
        claimed_checks[key] = value
    if args.claim:
        ok, why = accept_claim(args.claim, report, claimed_checks)
        print(f"claim {args.claim}: {'accepted' if ok else 'REJECTED'}" + (f" — {why}" if why else ""))
        if not ok and code == EXIT_CLEAN:
            code = EXIT_INCONCLUSIVE if not report.checks_ran() else EXIT_FAILURE

    if args.issue:
        model_cfg = config_from_env(env)
        sink = HttpSink.from_env(env) if args.sink == "http" else MemorySink()
        work = Path(args.work_file).read_text() if args.work_file else ""
        result = review(Model(model_cfg), {"id": args.issue}, work, sink)
        print(f"gate: {result['verdict'] if result['verdict'] is not None else 'inconclusive'}")
        if result["inconclusive"]:
            code = max(code, EXIT_INCONCLUSIVE)

    return code
