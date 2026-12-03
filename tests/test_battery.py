"""Red test for the battery rules, written before the implementation.

The rule this module exists to enforce is the one prompt rules cannot hold: a reviewer's
verdict has to be EARNED by running checks, not claimed. The rest of this file is about the
two things that made the original battery necessary — a scanner that flagged its own pattern
list because it read whole files, and a run that used the wrong root and the wrong
interpreter when the write scope lived outside the repo.
"""
import json
import os
import tempfile
from pathlib import Path

from gates.battery import pick_interpreter, resolve_root_and_mode, run_battery
from gates.claim import accept_claim
from gates.diff import FixtureDiff
from gates.patterns import load_patterns, scan_added_lines
from gates.report import Finding
from gates.runners import StubRunner, RunTestsRunner

REPO = Path(__file__).resolve().parents[1]
PATTERNS = load_patterns(REPO / "patterns" / "anti_patterns.json")


def finding(tool, severity, file="a.py", line=3, rule_id="R1", message="m"):
    return Finding(tool=tool, severity=severity, file=file, line=line, rule_id=rule_id, message=message)


class TestTheClaimRule:
    """The bug the battery was written for: a verdict asserted with nothing run."""

    def test_a_claim_with_no_check_run_is_not_accepted(self):
        report = run_battery(Path("."), ["a.py"], [])
        ok, why = accept_claim("APPROVED", report)
        assert ok is False
        assert "no check ran" in why

    def test_claiming_tests_passed_when_no_tests_ran_is_not_accepted(self):
        report = run_battery(Path("."), ["a.py"], [StubRunner("lint", findings=[])])
        ok, why = accept_claim("APPROVED", report, claimed_checks={"tests": "passed"})
        assert ok is False
        assert "tests" in why and "did not run" in why

    def test_a_claim_that_matches_what_was_earned_is_accepted(self):
        report = run_battery(Path("."), ["a.py"], [StubRunner("lint", findings=[])])
        ok, why = accept_claim("APPROVED", report)
        assert ok is True and why == ""

    def test_a_claim_that_contradicts_the_earned_verdict_is_not_accepted(self):
        report = run_battery(Path("."), ["a.py"], [StubRunner("sast", findings=[finding("sast", "HIGH")])])
        ok, why = accept_claim("APPROVED", report)
        assert ok is False
        assert "earned" in why and "REQUEST_CHANGES" in why

    def test_a_claim_of_a_tool_that_was_never_run_is_not_accepted(self):
        report = run_battery(Path("."), ["a.py"], [StubRunner("lint", findings=[])])
        ok, why = accept_claim("APPROVED", report, claimed_checks={"sast": "clean"})
        assert ok is False
        assert "sast" in why and "never run" in why


class TestWhatCountsAsABlocker:
    def test_high_and_critical_block_low_does_not(self):
        r = run_battery(Path("."), ["a.py"], [StubRunner("sast", findings=[finding("sast", "LOW")])])
        assert r.has_blocker() is False and r.earned_verdict() == "APPROVED"
        assert run_battery(Path("."), ["a.py"], [StubRunner("sast", findings=[finding("sast", "HIGH")])]).has_blocker() is True
        assert run_battery(Path("."), ["a.py"], [StubRunner("secrets", findings=[finding("secrets", "CRITICAL")])]).has_blocker() is True

    def test_a_failed_test_run_blocks_a_test_run_that_could_not_run_does_not(self):
        r = run_battery(Path("."), ["tests/test_a.py"], [RunTestsRunner(exit_code=1, passed=4, failed=2)])
        assert r.has_blocker() is True
        assert r.test_run.exit == 1 and r.test_run.passed == 4 and r.test_run.failed == 2

        r = run_battery(Path("."), ["a.py"], [RunTestsRunner(exit_code=None, error="no test files")])
        assert r.has_blocker() is False            # fail open: nothing to run is not a failure
        assert r.test_run.ran is False and "no test files" in r.test_run.error

    def test_a_conflict_marker_in_the_added_lines_blocks(self):
        diff = FixtureDiff({"a.py": [(7, "<<<<<<< HEAD")]})
        r = run_battery(Path("."), ["a.py"], [], diff=diff)
        assert r.has_blocker() is True
        assert r.conflict_markers == ["a.py"]

    def test_scope_blocks_only_when_a_write_scope_is_configured(self):
        r = run_battery(Path("."), ["src/a.py", "docs/b.md"], [])
        assert r.has_blocker() is False and r.scope.allowed_write_configured is False

        r = run_battery(Path("."), ["src/a.py", "docs/b.md"], [], scope=[Path("src")])
        assert r.scope.allowed_write_configured is True
        assert r.scope.out_of_scope == ["docs/b.md"]
        assert r.has_blocker() is True

    def test_tools_that_cannot_produce_a_finding_fail_open_but_are_reported(self):
        r = run_battery(Path("."), ["a.py"], [StubRunner("type", status="not_installed"), StubRunner("sast", status="timeout", error="60s timeout")])
        assert r.has_blocker() is False
        assert r.is_clean() is False  # clean means every check actually ran; an unrun check is not a pass
        assert {t.tool: t.status for t in r.tool_results} == {"type": "not_installed", "sast": "timeout"}


class TestTheTwoHardParts:
    def test_only_added_lines_are_scanned_so_the_pattern_list_cannot_flag_itself(self):
        # The pattern data file itself contains the string "int(time.time())" as a regex. A scanner
        # reading whole files flags itself; a scanner reading only what this change added does not.
        diff = FixtureDiff({"patterns/anti_patterns.json": [(1, "shell=True")]})
        hits = scan_added_lines(["patterns/anti_patterns.json"], PATTERNS, diff)
        assert len(hits) == 1 and hits[0].line == 1
        # The pattern string is in the file but was not added by this change, so it is not a hit.
        assert scan_added_lines(["patterns/anti_patterns.json"], PATTERNS, FixtureDiff({})) == []

    def test_a_write_scope_outside_the_repo_switches_the_scan_root(self):
        eff, out_of_repo = resolve_root_and_mode(Path("/tmp/demo-repo"), [Path("/tmp/outside-bucket")])
        assert out_of_repo is True and eff == Path("/tmp/outside-bucket")
        r = run_battery(Path("/tmp/demo-repo"), [], [StubRunner("secrets")], scope=[Path("/tmp/outside-bucket")])
        assert r.mode == "out_of_repo"
        assert any(t.tool == "secrets" and t.status == "skipped" for t in r.tool_results)  # no diff in that mode

    def test_the_repo_own_interpreter_is_used_when_it_exists(self):
        plain = tempfile.mkdtemp()
        assert pick_interpreter(Path(plain)) == "python3"          # nothing in that repo, so the system name
        venv = tempfile.mkdtemp()
        os.makedirs(os.path.join(venv, ".venv", "bin"))
        p = os.path.join(venv, ".venv", "bin", "python")
        open(p, "w").close()
        assert pick_interpreter(Path(venv)) == p                    # the repo's own venv wins


class TestTheReportItself:
    def test_the_report_shows_the_root_as_it_was_given_not_the_resolved_path_of_the_runner(self):
        # Otherwise the sample output carries whoever ran it, which is not part of the deliverable.
        r = run_battery(Path("."), [], [])
        assert r.root == "."
        r = run_battery(Path("demo-repo"), [], [], scope=[Path("/outside/bucket")])
        assert r.root == "/outside/bucket" and r.mode == "out_of_repo"

    def test_it_renders_serialises_and_states_the_earned_verdict(self):
        r = run_battery(Path("."), ["a.py"], [StubRunner("lint", findings=[finding("lint", "HIGH")]), RunTestsRunner(exit_code=0, passed=3)])
        d = json.loads(json.dumps(r.to_dict(), default=str))
        assert d["recommended_verdict"] == "REQUEST_CHANGES"
        assert d["test_run"]["passed"] == 3
        assert "REQUEST_CHANGES" in r.render()
        assert r.short_summary().startswith("battery:")
        assert r.has_blocker() is True

    def test_a_clean_run_reports_approve(self):
        r = run_battery(Path("."), ["a.py"], [StubRunner("lint", findings=[]), RunTestsRunner(exit_code=0, passed=1)])
        assert r.has_blocker() is False and r.earned_verdict() == "APPROVED"
        assert "0 findings" in r.short_summary()
