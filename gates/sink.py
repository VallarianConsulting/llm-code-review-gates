"""Where a verdict lands: an issue tracker, through a small interface.

Nothing here knows a vendor. A sink takes a verdict and writes it, or raises. A call that fails
is an error, not a success with a note attached — that is the rule this module exists to keep.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Mapping


class SinkError(Exception):
    pass


class ConfigErrorMissing(Exception):
    pass


class Sink:
    def transition(self, issue_id: str, state: str) -> None:
        raise NotImplementedError

    def comment(self, issue_id: str, text: str) -> None:
        raise NotImplementedError

    def escalate(self, issue_id: str, reason: str) -> None:
        raise NotImplementedError



@dataclass
class MemorySink:
    """A sink that records instead of writing. `fail_on` makes one kind of call fail, so the
    failure path can be tested."""

    fail_on: tuple[str, ...] = ()
    actions: list[tuple] = field(default_factory=list)
    attempted: list[tuple] = field(default_factory=list)

    def _call(self, kind: str, issue_id: str, value: str) -> None:
        self.attempted.append((kind, issue_id, value))
        if kind in self.fail_on:
            raise SinkError(f"{kind} failed for {issue_id}")
        self.actions.append((kind, issue_id, value))

    def transition(self, issue_id: str, state: str) -> None:
        self._call("transition", issue_id, state)

    def comment(self, issue_id: str, text: str) -> None:
        self._call("comment", issue_id, text)

    def escalate(self, issue_id: str, reason: str) -> None:
        self._call("escalated", issue_id, reason)


@dataclass
class HttpSink(Sink):
    """A generic REST sink: base url + token from env. Shapes stated in .env.example.

    The state is written as a JSON body; nothing here assumes a particular tracker's fields.
    """

    base_url: str
    token: str | None = None
    timeout: int = 30
    opener: Callable | None = None  # injectable so the failure path can be tested without a network

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "HttpSink":
        env = env if env is not None else os.environ
        if not env.get("TRACKER_BASE_URL"):
            raise ConfigErrorMissing("TRACKER_BASE_URL is not set")
        return cls(base_url=env["TRACKER_BASE_URL"], token=env.get("TRACKER_TOKEN"), timeout=int(env.get("TIMEOUT", "30")))

    def transition(self, issue_id: str, state: str) -> None:
        self._post(f"/issues/{issue_id}", {"state": state})

    def comment(self, issue_id: str, text: str) -> None:
        self._post(f"/issues/{issue_id}/comments", {"body": text})

    def escalate(self, issue_id: str, reason: str) -> None:
        self._post(f"/issues/{issue_id}/escalations", {"reason": reason})

    def _post(self, path: str, body: dict) -> None:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(self.base_url.rstrip("/") + path, data=json.dumps(body).encode(), headers=headers)
        open_request = self.opener or urllib.request.urlopen
        try:
            response = open_request(request, timeout=self.timeout)
        except urllib.error.URLError as exc:
            raise SinkError(f"{path} failed: {exc}") from exc
        status = getattr(response, "status", 200)
        if status >= 300:
            raise SinkError(f"{path} answered {status}")
