"""The CLI end to end, on a machine with none of the real tools installed.

This is the honest version of the test: nothing can run, so the run cannot be called clean, and
the exit code says so. The pattern scan is code, not a tool, so a real hit still comes through.
"""
import json
from pathlib import Path

from gates.cli import main

REPO = Path(__file__).resolve().parents[1]


def fixture(tmp_path, entries):
    path = tmp_path / "diff.json"
    path.write_text(json.dumps(entries))
    return str(path)


def test_a_real_hit_exits_one_even_though_no_tool_was_installed(tmp_path, capsys):
    code = main(["--root", str(tmp_path), "--diff-json", fixture(tmp_path, {"src/a.py": [[3, "while True:"]]}), "--claim", "APPROVED"])
    out = capsys.readouterr().out
    assert code == 1
    assert "anti-pattern src/a.py:3 unbounded-retry" in out
    assert "verdict=REQUEST_CHANGES" in out
    assert "REJECTED" in out and "the run earned REQUEST_CHANGES" in out


def test_a_run_where_nothing_can_run_is_inconclusive_not_clean(tmp_path, capsys):
    code = main(["--root", str(tmp_path), "--diff-json", fixture(tmp_path, {"src/a.py": [[3, "for attempt in range(3):"]]}), "--claim", "APPROVED"])
    out = capsys.readouterr().out
    assert code == 2
    assert "not_installed" in out          # the runners said what they could not do
    assert "verdict=APPROVED" in out       # nothing blocked
    assert "REJECTED" in out               # but an approval with nothing run is not a pass


def test_scope_and_a_write_outside_it_exit_one(tmp_path, capsys):
    code = main(["--root", str(tmp_path), "--diff-json", fixture(tmp_path, {"docs/b.md": [[1, "hello"]]}), "--scope", str(tmp_path / "src")])
    out = capsys.readouterr().out
    assert code == 1
    assert "out of scope: docs/b.md" in out
