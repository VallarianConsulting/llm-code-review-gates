# llm-code-review-gates

A code-review gate that scores what a reviewer **ran**, not what it said.

It came from a real failure: a reviewer emitted a verdict with `pytest.exit: 0` while never
calling the test runner, and reported "no security concerns" without running any security tool.
Prompt-level rules degrade when the prompt is small enough to soften them. Enforcement that reads
the tool record does not degrade.

## What it is

Three pieces, and they are deliberately separate because they answer different questions:

1. **The battery** — run every check that can run over a change (lint, type, SAST, secrets, the
   test run), and produce a report with the findings, the scope, and what could not run.
2. **The claim rule** — a verdict is accepted only when the run earned it. "Approved" is not
   evidence of approval; neither is "tests passed" if no tests ran.
3. **The gate** — read a model's answer strictly. If it cannot be read, escalate. Then act on it
   through a pluggable issue-tracker sink.

No runtime dependencies. The model is any OpenAI-compatible endpoint through env; the tests use a
stubbed transport, so nothing here talks to a service.

## The hard parts, which are the point

- **Only added lines are scanned.** The pattern list lives in this repo as data. A scanner that
  reads whole files flags its own pattern list on every run, and it flags code that was there
  before the change. `scan_added_lines` only ever sees what this change introduced — `sample-run.txt`
  shows both outcomes.
- **A claim is not a verdict.** An approval is accepted only when the checks it names actually ran
  and nothing blocked. A run where a check could not run is not clean, and a claim that asserts a
  clean run is rejected.
- **Fail open, but never silent.** A tool that is not installed, timed out, or had nothing to look
  at cannot prove anything, so it does not block. It is reported, and the run is not called clean.
  A CRITICAL or HIGH finding does block; a LOW one does not.
- **The right root and the right interpreter.** When the write scope points outside the repo, the
  scan root switches and the diff-based checks stop, because there is no diff against a directory.
  When the repo carries its own interpreter, that one is used.
- **An unreadable answer is never an approval.** Markdown fences, a missing field, an unknown
  verdict: all of them escalate. The absence of a problem is not a statement that there is none.
- **A failed write is not done.** A tracker call that fails returns an error. The gate does not
  report success with a note attached, and it keeps *attempted* separate from *written*.

Exit codes: `0` clean, `1` failure, `2` inconclusive (nothing ran, or a declared check could not run).

## Install and run

```bash
pip install -r requirements.txt      # pytest only; the package itself has no dependencies
pytest                               # 39 tests, no network, no key
python scripts/demo.py               # the five labelled runs, deterministic
python -m gates.cli --root . --git --claim APPROVED   # against a real change, with real tools installed
```

`sample-run.txt` is the literal output of `python scripts/demo.py`: a clean run, a red run, a run
where nothing ran, an answer that could not be read, and a write that failed.

## Test results, as they actually ran

From a clean clone, nothing but `python3 -m venv .venv`, `pip install -r requirements.txt` and `pytest`
(Python 3.14.4, pytest 9.2.0):

```
tests/test_battery.py ................      [41%]
tests/test_cli.py ...                     [48%]
tests/test_gate.py ...........            [76%]
tests/test_model.py ....                  [87%]
tests/test_sink.py .....                  [100%]
39 passed in 1.12s
```

Same in the working tree. The battery rules (16), the CLI exit codes (3), the gate (11), the model
adapter (4), the sink (5).

The internal-name and ticket-id scan is run off-repo before publish — it cannot live in a public
repo, because naming those words in a test would publish them. On the tree as published it returned
nothing. `gitleaks detect --no-git -s .` → `no leaks found`. Trufflehog is not installed on either
box I can reach, so it was not run here; whoever publishes should run it, since the checklist asks
for it. Compiled `__pycache__` artifacts are not part of the deliverable and are gitignored.

## Layout

```
gates/report.py     the findings, the blocker rules, the report and its one-line summary
gates/battery.py    runs the checks; the root and interpreter rules live here
gates/runners.py    the runner protocol, the parsers, the stub, the config loader
gates/patterns.py   the pattern data file and the added-lines-only scan
gates/claim.py      the claim rule
gates/gate.py       read an answer strictly, then act on it
gates/model.py      one OpenAI-compatible endpoint through env, transport injectable
gates/sink.py       pluggable issue tracker; failures are errors, not successes
gates/cli.py        run a battery, check the claim, exit with the honest code
patterns/           the patterns as data
config/             the check runners as data
scripts/demo.py     the deterministic sample run
tests/              39 tests, all offline
conftest.py         makes the package importable from a clone without installing it
```

## What it does not do

- It does not judge answer quality. This measures behaviour — what ran, what was claimed, what was
  written — not whether the code is good.
- The parsers are per-tool shapes. A tool that changes its output format needs its own parser; the
  shape is stated in `runners.py` rather than hidden in a shell pipeline.
- No storage, no historical comparison, no scheduler. The battery reports one run.
- Runners are not sandboxed: a real check runs as a normal subprocess with the permissions of the
  user running it.

MIT licensed. The fixtures are synthetic — no real repository, customer, ticket or key appears anywhere in this repo.
