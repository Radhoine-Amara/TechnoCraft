"""Minimal Ollama client (local only, standard library, no new dependency)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


def complete_sentences(text: str) -> str:
    """``text`` cut after its last complete sentence (an answer stopped by the length limit)."""
    ends = [text.rfind(mark) for mark in (". ", ".\n", "! ", "? ", "\n")]
    end = max(ends)
    if text.rstrip().endswith((".", "!", "?")):
        return text.rstrip()
    return text[: end + 1].rstrip() if end > 0 else text.rstrip()


class LlmUnavailable(RuntimeError):
    """The local model server is down, too slow, or does not have the model (API: 503)."""


class LlmFailed(RuntimeError):
    """The server is up but this generation failed, e.g. "token repeat limit reached".

    Reported to the user as a refusal to retry, not as an outage."""


class OllamaClient:
    def __init__(
        self,
        url: str,
        model: str,
        options: dict,
        timeout: float,
        health: dict,
        keep_alive: str = "30m",
    ):
        self.url = url.rstrip("/")
        self.keep_alive = keep_alive  # keep the model loaded between questions
        self.model = model
        self.options = options
        self.timeout = timeout
        self._health_timeout = float(health["timeout"])
        self._health_ttl = float(health["cache"])
        self._health: tuple[float, bool] | None = None

    def _post(self, path: str, payload: dict, timeout: float) -> dict:
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (local URL from config)
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:  # the server answered with an error
            if exc.code == 404:  # model not downloaded
                raise LlmUnavailable(f"model {self.model} not found") from exc
            raise LlmFailed(f"HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as exc:
            raise LlmUnavailable(str(exc)) from exc

    def chat(self, messages: list[dict], tools: list[dict]) -> dict[str, Any]:
        body = self._post(
            "/api/chat",
            {
                "model": self.model,
                "messages": messages,
                "tools": tools,
                "stream": False,
                "keep_alive": self.keep_alive,
                "options": self.options,
            },
            self.timeout,
        )
        if "message" not in body:
            raise LlmUnavailable(str(body.get("error", "no message in reply")))
        message = body["message"]
        if body.get("done_reason") == "length" and message.get("content"):
            message = {**message, "content": complete_sentences(message["content"])}
        return message

    def warm_up(self) -> bool:
        """Load the model now (and keep it loaded), so the first question does not wait for it.
        Never raises: the assistant simply stays slower on its first answer."""
        try:
            self._post(
                "/api/generate", {"model": self.model, "keep_alive": self.keep_alive}, self.timeout
            )
        except (LlmUnavailable, LlmFailed):
            return False
        return True

    def available(self) -> bool:
        """The server answers and has the model (cached briefly)."""
        now = time.monotonic()
        if self._health and now - self._health[0] < self._health_ttl:
            return self._health[1]
        try:
            with urllib.request.urlopen(  # noqa: S310
                self.url + "/api/tags", timeout=self._health_timeout
            ) as resp:
                names = {m.get("name") for m in json.loads(resp.read()).get("models", [])}
            ok = self.model in names
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
            ok = False
        self._health = (now, ok)
        return ok
