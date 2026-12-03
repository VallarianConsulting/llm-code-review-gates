"""Red test for the verdict gate.

The gate takes an answer from a model and turns it into an action on an issue. The rules worth
testing are the ones that stop a bad answer from becoming a wrong action: an answer that cannot
be read is never an approval, and an action that failed is never reported as done.
"""
import json
from pathlib import Path

from gates.gate import apply_verdict, parse_verdict, review
from gates.model import ConfigError, UnreachableModel, config_from_env
from gates.sink import MemorySink

ISSUE = {"id": "T-1", "title": "add the retry bound", "description": "the loop has no exit", "acceptance_criteria": "bounded retry"}


class TestAnAnswerThatCannotBeReadIsNeverAnApproval:
    def test_plain_json_is_read(self):
        verdict, reason = parse_verdict('{"verdict": "REQUEST_CHANGES", "reason": "no bound"}')
        assert verdict == "REQUEST_CHANGES" and reason == "no bound"

    def test_markdown_fences_are_not_an_answer(self):
        verdict, reason = parse_verdict('```json\n{"verdict": "APPROVE"}\n```')
        assert verdict == "ESCALATE" and "not valid JSON" in reason

    def test_an_unknown_verdict_escalates_instead_of_defaulting_to_approve(self):
        verdict, reason = parse_verdict('{"verdict": "MAYBE"}')
        assert verdict == "ESCALATE" and "unknown" in reason

    def test_a_missing_field_escalates(self):
        verdict, reason = parse_verdict('{"reason": "looks fine"}')
        assert verdict == "ESCALATE" and "no verdict" in reason

    def test_an_unreachable_model_is_inconclusive_and_changes_nothing(self):
        sink = MemorySink()
        result = review(UnreachableModel("connection refused"), ISSUE, "worked on it", sink)
        assert result["inconclusive"] is True
        assert result["verdict"] is None
        assert sink.actions == []  # nothing was written to the issue

    def test_config_needs_a_key_and_a_model_and_says_which_one_is_missing(self):
        try:
            config_from_env({"BASE_URL": "http://example.test/v1"})
        except ConfigError as exc:
            assert "API_KEY" in str(exc)
        else:
            raise AssertionError("a config with no key should not load")
        cfg = config_from_env({"API_KEY": "k", "MODEL": "m"})
        assert cfg.api_key == "k" and cfg.model == "m" and cfg.temperature == 0.0


class TestTheActionFollowsTheVerdict:
    def test_approve_moves_the_issue(self):
        sink = MemorySink()
        r = apply_verdict("APPROVE", "T-1", "", sink)
        assert r["success"] is True and r["action"] == "transition"
        assert sink.actions == [("transition", "T-1", "DONE")]

    def test_request_changes_comments_and_does_not_move_the_issue(self):
        sink = MemorySink()
        r = apply_verdict("REQUEST_CHANGES", "T-1", "no bound on the retry", sink)
        assert r["action"] == "comment"
        assert sink.actions == [("comment", "T-1", "no bound on the retry")]
        assert ("transition", "T-1", "DONE") not in sink.actions

    def test_escalate_escalates(self):
        sink = MemorySink()
        r = apply_verdict("ESCALATE", "T-1", "the run is wrong", sink)
        assert r["action"] == "escalated"
        assert sink.actions == [("escalated", "T-1", "the run is wrong")]

    def test_a_failed_action_is_reported_as_failed_not_as_done(self):
        sink = MemorySink(fail_on=("transition",))
        r = apply_verdict("APPROVE", "T-1", "", sink)
        assert r["success"] is False and r["action"] == "transition"
        assert "failed" in r["error"]
        assert sink.attempted == [("transition", "T-1", "DONE")] and sink.actions == []

    def test_an_inconclusive_answer_writes_nothing(self):
        sink = MemorySink()
        r = apply_verdict(None, "T-1", "could not read the answer", sink)
        assert r["success"] is False and r["action"] == "none" and "inconclusive" in r["error"]
        assert sink.actions == []
