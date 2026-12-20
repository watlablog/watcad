"""Offline SIWC protocol tests. No browser, Keychain or network access."""

import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QNetworkReply, QNetworkRequest

from watcad.ai import client
from watcad.ai.client import Model, ResponsesClient
from watcad.ai.stream import EventStream


class Reply(QObject):
    readyRead = Signal()
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.buffer = bytearray()
        self.status = 200
        self.running = True
        self.aborted = False

    def attribute(self, key):
        assert key == QNetworkRequest.Attribute.HttpStatusCodeAttribute
        return self.status

    def error(self):
        return QNetworkReply.NetworkError.NoError

    def isRunning(self):
        return self.running

    def readAll(self):
        data = bytes(self.buffer)
        self.buffer.clear()
        return data

    def receive(self, chunk):
        self.buffer.extend(chunk)
        self.readyRead.emit()

    def end(self, chunk=b""):
        self.buffer.extend(chunk)
        self.running = False
        self.finished.emit()

    def abort(self):
        self.aborted = True
        self.end()  # QNetworkReply may signal finished synchronously.


class Network:
    def __init__(self, parent):
        self.requests = []

    def get(self, request):
        reply = Reply()
        self.requests.append((request, None, reply))
        return reply

    def post(self, request, body):
        reply = Reply()
        self.requests.append((request, json.loads(body), reply))
        return reply


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(client, "QNetworkAccessManager", Network)
    instance = ResponsesClient()
    instance.events = []
    for name in ["models_ready", "delta", "finished", "failed"]:
        getattr(instance, name).connect(lambda *args, key=name: instance.events.append((key, *args)))
    return instance


def _event(kind, **kwargs):
    payload = json.dumps({"type": kind, **kwargs}, ensure_ascii=False)
    return f"event: {kind}\r\ndata: {payload}\r\n\r\n".encode()


def _send(api):
    api.send("oauth", Model("m", "M"), [{"role": "user", "content": "質問"}], True)
    return api._network.requests[-1]


def _check_request(request, endpoint):
    assert request.url().toString() == f"https://api.openai.com/v1/{endpoint}"
    assert bytes(request.rawHeader("Authorization")) == b"Bearer oauth"
    policy = request.attribute(QNetworkRequest.Attribute.RedirectPolicyAttribute)
    assert policy == QNetworkRequest.RedirectPolicy.ManualRedirectPolicy
    assert request.transferTimeout() > 0


def test_account_scoped_models_and_minimal_input(api):
    api.list_models("oauth")
    request, body, reply = api._network.requests[-1]
    _check_request(request, "models")
    assert body is None
    catalog = {"models": [
        {"slug": "z", "display_name": "Z", "visibility": "list", "supported_reasoning_levels": [{"effort": "low"}]},
        {"slug": "y", "display_name": "Y", "visibility": "hidden"},
        {"slug": "x", "display_name": "X", "visibility": "list", "default_reasoning_level": "low"},
        {"slug": "a", "display_name": "A"},
    ]}
    serialized = json.dumps(catalog).encode()
    reply.receive(serialized[:40])
    reply.end(serialized[40:])
    assert api.events == [("models_ready", [Model("z", "Z", True), Model("x", "X")])]
    messages = [{"role": "user", "content": "質問"}, {"role": "assistant", "content": "返答"},
                {"role": "user", "content": "もう一度"}]
    api.send("oauth", api.events[0][1][0], messages, True)
    request, body, reply = api._network.requests[-1]
    _check_request(request, "responses")
    assert body == {"model": "z", "input": messages, "reasoning": {"effort": "low"}, "stream": True, "store": False}
    api.cancel()
    assert reply.aborted


def test_split_japanese_events_and_terminal_usage(api):
    _, body, reply = _send(api)
    assert "reasoning" not in body
    for c in _event("response.output_text.delta", delta="日本語"):
        reply.receive(bytes([c]))
    assert api.events == [("delta", "日本語")]
    response = {"model": "actual", "usage": {"total_tokens": 45}, "status": "completed"}
    reply.end(_event("response.output_text.delta", delta="。") + _event("response.completed", response=response))
    assert api.events == [("delta", "日本語"), ("delta", "。"), ("finished", response)]


def test_sse_line_terminators_comments_and_multiple_data_fields():
    sse = EventStream()
    data = '\ufeff: heartbeat\n\ndata: {"type":\rdata:"one"}\r\ndata:\r\n\r\ndata:{"type":"two"}\n\n'.encode()
    assert [event for c in data for event in sse.feed(bytes([c]))] == [{"type": "one"}, {"type": "two"}]


def test_cancel_ignores_late_data_and_reentrant_finished(api):
    _, _, old = _send(api)
    api.cancel()
    assert old.aborted
    _, _, new = _send(api)
    old.receive(_event("response.output_text.delta", delta="discard"))
    old.end(_event("response.failed", response={}))
    new.receive(_event("response.output_text.delta", delta="visible"))
    new.receive(_event("response.completed", response={"status": "completed"}) * 2)
    new.end()
    assert api.events == [("delta", "visible"), ("finished", {"status": "completed"})]


@pytest.mark.parametrize("data", [
    b"data: [DONE]\n\n", b"data: {\n\n", b"data: \xff\n\n", b"data: []\n\n",
    _event("response.completed"), _event("response.incomplete", response={}),
    _event("response.output_text.delta", delta=42),
])
def test_invalid_stream_never_completes(api, data):
    _, _, reply = _send(api)
    reply.end(data)
    assert len(api.events) == 1 and api.events[0][:2] == ("failed", "other")


@pytest.mark.parametrize("status,category", [
    (None, "other"), (307, "other"), (401, "auth"), (403, "denied"), (429, "limit"), (503, "unavailable"),
])
def test_http_errors_are_safe_and_never_retried(api, status, category):
    _, _, reply = _send(api)
    reply.status = status
    reply.end(b'{"detail":"secret"}')
    assert len(api.events) == 1 and api.events[0][:2] == ("failed", category)
    assert "secret" not in repr(api.events)
    assert len(api._network.requests) == 1


@pytest.mark.parametrize("code,category", [
    ("subscription_sharing_usage_limit_exceeded", "limit"),
    ("subscription_sharing_usage_unavailable", "unavailable"),
    ("subscription_sharing_user_not_eligible", "denied"),
    ("subscription_sharing_invalid_user", "auth"),
])
def test_http_200_can_still_fail_with_recorded_usage(api, code, category):
    _, _, reply = _send(api)
    response = {"error": {"code": code, "message": "private"}, "usage": {"total_tokens": 5}}
    reply.receive(_event("response.failed", response=response))
    reply.end()
    assert len(api.events) == 1
    kind, actual, message, info = api.events[0]
    assert (kind, actual) == ("failed", category)
    assert "private" not in repr(api.events)
    assert info["usage"] == response["usage"]


def test_unexpected_or_missing_model_catalog(api):
    api.list_models("oauth")
    api._network.requests[-1][2].end(b'{"data": [{"id": "generic"}]}')
    assert api.events[-1][:2] == ("failed", "other")
    api.list_models("oauth")
    api._network.requests[-1][2].end(b'{"models": []}')
    assert api.events[-1] == ("models_ready", [])


def test_explicit_sse_error_and_malformed_terminal_data(api):
    _, _, reply = _send(api)
    reply.end(_event("error", code="subscription_sharing_usage_limit_exceeded"))
    assert api.events[-1][:2] == ("failed", "limit")
    _, _, reply = _send(api)
    reply.end(_event("response.failed", response="private"))
    assert api.events[-1][:2] == ("failed", "other")
    assert api.events[-1][3] is None


def test_plain_text_only_and_no_key_fallback(api, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "never-consult")
    for token in ("", "sk-test", "bad\r\ntoken"):
        api.list_models(token)
        assert api.events[-1][:2] == ("failed", "auth")
    for item in ({"role": "user", "content": [], "image_url": "test"},
                 {"role": "system", "content": "test"}, {"role": "user", "content": ["test"]}):
        with pytest.raises(ValueError):
            api.send("oauth", Model("m", "M"), [item])
    assert not api._network.requests
