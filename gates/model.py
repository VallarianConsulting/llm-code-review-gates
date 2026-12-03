"""The model side: one OpenAI-compatible endpoint, read from env, nothing else.

No SDK, so there is nothing to install and nothing to pin. The transport is a function, which is
what lets the tests prove the inconclusive rule without a network: an endpoint that cannot be
reached proves nothing, and proving nothing is never a pass.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Mapping

DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"


class ConfigError(Exception):
    pass


class ModelUnavailable(Exception):
    """The endpoint could not be reached, or answered with an error. Nothing was proved."""


@dataclass
class ModelConfig:
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    model: str | None = None
    temperature: float = 0.0
    timeout: int = 60


def config_from_env(env: Mapping[str, str] | None = None) -> ModelConfig:
    env = env if env is not None else os.environ
    missing = [name for name in ("API_KEY", "MODEL") if not env.get(name)]
    if missing:
        raise ConfigError(f"missing config: {', '.join(missing)} (see .env.example)")
    temperature = env.get("TEMPERATURE", "0")
    try:
        temp = float(temperature)
    except ValueError as exc:
        raise ConfigError(f"TEMPERATURE must be a number, got {temperature!r}") from exc
    return ModelConfig(
        base_url=env.get("BASE_URL", DEFAULT_BASE_URL),
        api_key=env["API_KEY"],
        model=env["MODEL"],
        temperature=temp,
        timeout=int(env.get("TIMEOUT", "60")),
    )


Transport = Callable[[dict], dict]


def http_transport(cfg: ModelConfig) -> Transport:
    def call(payload: dict) -> dict:
        request = urllib.request.Request(
            f"{cfg.base_url.rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {cfg.api_key}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=cfg.timeout) as response:
                return json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ModelUnavailable(f"{cfg.base_url}: {exc}") from exc

    return call


@dataclass
class Model:
    cfg: ModelConfig
    transport: Transport | None = None

    def complete(self, system: str, user: str) -> str:
        transport = self.transport or http_transport(self.cfg)
        payload = {
            "model": self.cfg.model,
            "temperature": self.cfg.temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        data = transport(payload)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelUnavailable(f"answer in a shape we did not expect: {exc}") from exc


@dataclass
class StubModel:
    """A model that returns a fixed answer. Used by the tests and the sample run."""

    answer: str

    def complete(self, system: str, user: str) -> str:
        return self.answer


@dataclass
class UnreachableModel:
    """A model that cannot be reached. It proves nothing, so it must not be read as approval."""

    reason: str

    def complete(self, system: str, user: str) -> str:
        raise ModelUnavailable(self.reason)
