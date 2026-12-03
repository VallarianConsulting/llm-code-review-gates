"""The sink, tested without a network.

The rule: a call that fails is an error, not a success with a note. A 5xx from the tracker is a
failure; so is a connection that never happened.
"""
import urllib.error

from gates.sink import ConfigErrorMissing, HttpSink, MemorySink, SinkError


class FakeResponse:
    def __init__(self, status):
        self.status = status


def test_the_writes_go_to_the_shape_described_in_env_example():
    calls = []

    def opener(request, timeout=0):
        calls.append((request.full_url, request.headers.get("Authorization")))
        return FakeResponse(201)

    sink = HttpSink("https://tracker.example", token="t", opener=opener)
    sink.comment("T-1", "no bound on the retry")
    sink.escalate("T-1", "the run is wrong")
    assert calls == [
        ("https://tracker.example/issues/T-1/comments", "Bearer t"),
        ("https://tracker.example/issues/T-1/escalations", "Bearer t"),
    ]


def test_a_bad_status_is_a_failure_not_a_success():
    sink = HttpSink("https://tracker.example", opener=lambda request, timeout=0: FakeResponse(500))
    try:
        sink.transition("T-1", "DONE")
    except SinkError as exc:
        assert "500" in str(exc)
    else:
        raise AssertionError("a 500 must not read as a successful write")


def test_a_connection_that_never_happened_is_a_failure():
    def opener(request, timeout=0):
        raise urllib.error.URLError("connection refused")

    sink = HttpSink("https://tracker.example", opener=opener)
    try:
        sink.comment("T-1", "hello")
    except SinkError as exc:
        assert "connection refused" in str(exc)
    else:
        raise AssertionError("an unreachable tracker must not read as a successful write")


def test_a_missing_tracker_url_names_the_piece_that_is_missing():
    try:
        HttpSink.from_env({"TRACKER_TOKEN": "t"})
    except ConfigErrorMissing as exc:
        assert "TRACKER_BASE_URL" in str(exc)
    else:
        raise AssertionError("a sink with no base url should not load")


def test_the_recording_sink_keeps_attempted_separate_from_written():
    sink = MemorySink(fail_on=("comment",))
    try:
        sink.comment("T-1", "x")
    except SinkError:
        pass
    sink.transition("T-1", "DONE")
    assert sink.attempted == [("comment", "T-1", "x"), ("transition", "T-1", "DONE")]
    assert sink.actions == [("transition", "T-1", "DONE")]
