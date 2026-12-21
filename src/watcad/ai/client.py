"""Asynchronous ChatGPT plan traffic. Only explicit Model turns expose CAD tools."""

from dataclasses import dataclass
import json

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .stream import EventStream


@dataclass(frozen=True)
class Model:
    slug: str
    name: str
    low: bool = False


def _models(data):
    # SIWC /models returns a different schema from the API-key catalog.
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise ValueError("Invalid model catalog")
    result = []
    for item in data["models"]:
        if not isinstance(item, dict) or item.get("visibility") != "list":
            continue
        slug, name = item.get("slug"), item.get("display_name")
        if not all(isinstance(v, str) and v.strip() for v in (slug, name)):
            continue
        levels = item.get("supported_reasoning_levels")
        low = isinstance(levels, list) and any(
            isinstance(level, dict) and level.get("effort") == "low" for level in levels
        )
        result.append(Model(slug, name, low))
    return result


def _failure(status, body):
    """Classify error codes without disclosing request/response text or headers."""
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        error = body if isinstance(body, dict) else {}
    code = error.get("code")
    if status == 429 or code == "subscription_sharing_usage_limit_exceeded":
        return "limit", "Usage limit reached. Check Manage usage before sending again."
    if status == 401 or code == "subscription_sharing_invalid_user":
        return "auth", "Check your ChatGPT sign-in and plan permission."
    if status == 403 or code in ("subscription_sharing_user_not_eligible",
                                 "subscription_sharing_route_not_supported",
                                 "chatpass_v2_scope_not_authorized",
                                 "chatpass_v2_invalid_authorization_context"):
        return "denied", "ChatGPT plan access was denied for this account or workspace."
    if status >= 500 or code in ("subscription_sharing_usage_unavailable",
                                  "subscription_sharing_user_unavailable"):
        return "unavailable", "ChatGPT plan availability could not be verified. Try again later."
    if code == "subscription_sharing_unsupported_capability":
        return "other", "This request is unsupported. Check your model selection."
    if not status:
        return "other", "Could not connect to ChatGPT. Check your network."
    return "other", "ChatGPT could not complete this request."


class ResponsesClient(QObject):
    """One active request. Cancel invalidates the reply before abort can signal."""

    models_ready = Signal(object)
    delta = Signal(str)
    finished = Signal(object)
    failed = Signal(str, str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._reply = None
        self._stream = None

    def list_models(self, token: str):
        self._request(token, "models")

    def send(self, token: str, model: Model, messages: list[dict[str, str]], low: bool = False,
             *, model_instructions: str | None = None, with_result=False):
        if not messages or not all(
            isinstance(item, dict) and item.keys() == {"role", "content"}
            and item["role"] in ("user", "assistant") and isinstance(item["content"], str)
            for item in messages
        ):
            raise ValueError("Only user and assistant text can be sent.")
        body = {"model": model.slug, "input": messages, "store": False, "stream": True}
        if model_instructions:
            from .modeling import RESULT_TOOLS, TOOLS
            body.update(instructions=model_instructions, tools=RESULT_TOOLS if with_result else TOOLS, tool_choice="required",
                        parallel_tool_calls=False)
        if low and model.low:
            body["reasoning"] = {"effort": "low"}
        self._request(token, "responses", body)

    def _request(self, token, endpoint, body=None):
        if self._reply is not None:
            raise RuntimeError("A ChatGPT request is already active.")
        if (not token or not token.isascii() or not token.isprintable()
                or " " in token or token.startswith("sk-")):
            self.failed.emit("auth", "Sign in with ChatGPT to continue.", None)
            return
        request = QNetworkRequest(QUrl(f"https://api.openai.com/v1/{endpoint}"))
        request.setTransferTimeout(120_000)
        attr = QNetworkRequest.Attribute
        request.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        for control in (attr.CookieLoadControlAttribute, attr.CookieSaveControlAttribute,
                        attr.AuthenticationReuseAttribute):
            request.setAttribute(control, QNetworkRequest.LoadControl.Manual)
        request.setRawHeader(b"Authorization", b"Bearer " + token.encode("ascii"))
        if body is None:
            request.setRawHeader(b"Accept", b"application/json")
            reply = self._network.get(request)
        else:
            request.setRawHeader(b"Content-Type", b"application/json")
            request.setRawHeader(b"Accept", b"text/event-stream")
            self._stream = EventStream()
            reply = self._network.post(request, json.dumps(body, ensure_ascii=False).encode("utf-8"))
        self._reply = reply
        reply.readyRead.connect(lambda: self._read(reply))
        reply.finished.connect(lambda: self._read(reply, final=True))

    def cancel(self):
        reply, self._reply = self._reply, None
        self._stream = None
        if reply is not None:
            if reply.isRunning():
                reply.abort()
            reply.deleteLater()

    def _fail(self, category, message, response=None):
        # Only usage data is meaningful to the controller on failure.
        usage = None
        if isinstance(response, dict):
            usage = {key: response[key] for key in ("model", "usage") if key in response} or None
        self.cancel()
        self.failed.emit(category, message, usage)

    def _read(self, reply, final=False):
        if reply is not self._reply:
            return
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        if status != 200:
            if final:
                try:
                    body = json.loads(bytes(reply.readAll()))
                except (ValueError, RecursionError):
                    body = None
                self._fail(*_failure(status, body), body)
            return
        if self._stream is None:
            if not final:
                return
            if reply.error() != QNetworkReply.NetworkError.NoError:
                self._fail("other", "The model list was interrupted.")
                return
            try:
                models = _models(json.loads(bytes(reply.readAll())))
            except (ValueError, RecursionError):
                self._fail("other", "Could not read the ChatGPT model list.")
                return
            self.cancel()
            self.models_ready.emit(models)
            return

        try:
            for event in self._stream.feed(bytes(reply.readAll())):
                self._event(event)
                if self._reply is not reply:
                    return
        except (ValueError, RecursionError):
            self._fail("other", "Could not read the ChatGPT stream.")
            return
        if final:
            self._fail("other", "The reply ended before ChatGPT confirmed completion.")

    def _event(self, event):
        kind = event["type"]
        response = event.get("response")
        if kind in ("response.output_text.delta", "response.refusal.delta"):
            text = event.get("delta")
            if not isinstance(text, str):
                raise ValueError("Invalid text delta")
            self.delta.emit(text)
        elif kind == "response.completed":
            if not isinstance(response, dict) or response.get("status", "completed") != "completed":
                raise ValueError("Invalid completion")
            if response.get("error"):
                self._fail(*_failure(200, response), response)
                return
            self.cancel()
            self.finished.emit(response)
        elif kind in ("response.failed", "error"):
            self._fail(*_failure(200, response or event), response)
        elif kind in ("response.incomplete", "response.cancelled"):
            self._fail("other", "ChatGPT returned an incomplete reply.", response)
