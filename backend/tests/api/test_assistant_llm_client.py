"""The real Ollama client against a stub HTTP server: errors map to the right exception."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from satim.api.assistant.llm import LlmFailed, LlmUnavailable, OllamaClient

HEALTH = {"timeout": 1.0, "cache": 30}


class _Stub(BaseHTTPRequestHandler):
    reply: tuple[int, dict] = (200, {})
    tags: list[str] = []
    seen: list[dict] = []

    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        type(self).seen.append(json.loads(self.rfile.read(length)))
        self._send(*type(self).reply)

    def do_GET(self):
        self._send(200, {"models": [{"name": n} for n in type(self).tags]})


@pytest.fixture
def server():
    _Stub.seen = []
    httpd = HTTPServer(("127.0.0.1", 0), _Stub)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}", _Stub
    httpd.shutdown()


def _client(url: str, **kw) -> OllamaClient:
    return OllamaClient(url, "m:1", {"temperature": 0}, timeout=5, health=HEALTH, **kw)


def test_chat_sends_model_tools_and_keep_alive(server):
    url, stub = server
    stub.reply = (200, {"message": {"role": "assistant", "content": "ok"}})
    msg = _client(url, keep_alive="30m").chat([{"role": "user", "content": "hi"}], [{"x": 1}])
    assert msg["content"] == "ok"
    sent = stub.seen[0]
    assert sent["model"] == "m:1" and sent["tools"] == [{"x": 1}] and sent["stream"] is False
    assert sent["keep_alive"] == "30m" and sent["options"] == {"temperature": 0}


def test_generation_error_is_llm_failed_not_outage(server):
    url, stub = server
    stub.reply = (500, {"error": "prediction aborted, token repeat limit reached"})
    with pytest.raises(LlmFailed):
        _client(url).chat([], [])


def test_missing_model_is_unavailable(server):
    url, stub = server
    stub.reply = (404, {"error": "model not found"})
    with pytest.raises(LlmUnavailable):
        _client(url).chat([], [])


def test_reply_without_message_is_unavailable(server):
    url, stub = server
    stub.reply = (200, {"error": "something odd"})
    with pytest.raises(LlmUnavailable):
        _client(url).chat([], [])


def test_nothing_listening_is_unavailable():
    with pytest.raises(LlmUnavailable):
        _client("http://127.0.0.1:9").chat([], [])
    assert _client("http://127.0.0.1:9").available() is False


def test_available_needs_the_model_and_is_cached(server):
    url, stub = server
    stub.tags = ["other:1"]
    client = _client(url)
    assert client.available() is False
    stub.tags = ["m:1"]
    assert client.available() is False  # cached for health_cache_seconds
    assert _client(url).available() is True


def test_warm_up_loads_the_model_and_keeps_it(server):
    url, stub = server
    stub.reply = (200, {"done": True})
    assert _client(url, keep_alive="24h").warm_up() is True
    assert stub.seen[-1] == {"model": "m:1", "keep_alive": "24h"}


def test_warm_up_never_fails_the_app():
    assert _client("http://127.0.0.1:9").warm_up() is False


def test_an_answer_cut_by_the_length_limit_ends_at_a_full_sentence(server):
    url, stub = server
    stub.reply = (
        200,
        {"message": {"content": "First point. Second point. Thir"}, "done_reason": "length"},
    )
    assert _client(url).chat([], [])["content"] == "First point. Second point."
    stub.reply = (200, {"message": {"content": "Complete answer. Done."}, "done_reason": "stop"})
    assert _client(url).chat([], [])["content"] == "Complete answer. Done."
