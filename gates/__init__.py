"""A code-review gate that scores what a reviewer actually ran, not what it said.

Parts: the check battery (runners + the blocker rules), the claim rule (a verdict must be
earned), the verdict gate (parse, and an unparseable answer is never an approval), and a
pluggable issue-tracker sink. No runtime dependencies; the model is any OpenAI-compatible
endpoint through env.
"""
