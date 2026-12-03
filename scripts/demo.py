"""Three labelled runs, deterministic, no tools installed and no network.

The checks here are the real ones where they can be: the pattern scan runs over the fixture
diff. Where a real tool would have to be installed, a stand-in reports what that tool would have
reported, and the label says so. The point of the sample is the three outcomes: a run that is
clean, a run that is red, and a run that proves nothing.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))  # so this runs from a clone without installing the package

from gates.battery import run_battery
from gates.claim import accept_claim
from gates.diff import FixtureDiff
from gates.gate import apply_verdict, parse_verdict
from gates.patterns import load_patterns
from gates.runners import RunTestsRunner, StubRunner
from gates.sink import MemorySink
PATTERNS = load_patterns(REPO / "patterns" / "anti_patterns.json")


def run(label, fixture, runners, claim, claimed_checks, patterns=PATTERNS):
    print(label)
    print()
    diff = FixtureDiff({path: [(int(line), text) for line, text in lines] for path, lines in fixture.items()})
    files = sorted(diff.files())
    report = run_battery(Path("."), files, runners, scope=[Path("src")], diff=diff, patterns=patterns)
    print(report.render())
    print()
    print(report.short_summary())
    ok, why = accept_claim(claim, report, claimed_checks)
    print(f"claim {claim}: {'accepted' if ok else 'REJECTED'}" + (f" — {why}" if why else ""))
    code = 1 if report.has_blocker() else (0 if report.is_clean() else 2)
    if not ok:
        code = 2 if not report.ran_checks() else 1
    print(f"exit={code}")
    print()
    return code


def main() -> int:
    print("The literal output of `python scripts/demo.py`. Five labelled runs, no tools installed,")
    print("no network, no key.")
    print()


    run(
        "Run 1 — a change that is fine. Every check ran, nothing blocked, the claim matches what was earned.",
        {"src/retry.py": [(4, "for attempt in range(3):")]},
        [StubRunner("lint", findings=[]), StubRunner("sast", findings=[]), RunTestsRunner(exit_code=0, passed=3)],
        "APPROVED",
        {"tests": "passed"},
    )

    run(
        "Run 2 — the same checks over a change that is not fine. The pattern scan is the real one; the test-run numbers are what the runner reported.",
        {
            "src/retry.py": [(7, "while True:")],
            "src/config.py": [(2, 'token = "not-a-real-token-1234567890"')],
        },
        [StubRunner("lint", findings=[]), RunTestsRunner(exit_code=1, passed=2, failed=1)],
        "APPROVED",
        {"tests": "passed", "sast": "clean"},
    )

    run(
        "Run 3 — a claim with nothing run at all: no check configured, no scan. This is the original bug.",
        {"src/retry.py": [(7, "for attempt in range(3):")]},
        [],
        "APPROVED",
        {"tests": "passed"},
        patterns=None,
    )

    print("Run 4 — an answer that cannot be read is never an approval.")
    print()
    answer = '```json\n{"verdict": "APPROVE"}\n```'
    print(f"answer: {answer!r}")
    verdict, reason = parse_verdict(answer)
    print(f"read as: {verdict} — {reason}")
    sink = MemorySink()
    print(f"applied: {apply_verdict(verdict, 'T-1', reason, sink)}")
    print()

    print("Run 5 — a write that failed is not reported as done.")
    print()
    failing = MemorySink(fail_on=("transition",))
    result = apply_verdict("APPROVE", "T-1", "", failing)
    print(f"applied: {result}")
    print(f"written to the issue: {failing.actions} (attempted: {failing.attempted})")
    return 0  # the demo's own exit is not the point; each run prints its exit code above


if __name__ == "__main__":
    sys.exit(main())
