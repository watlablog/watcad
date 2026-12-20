"""Offline Responses events through the actual client, controller and Model panel."""

import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from test_ai_client import Network, _event
from test_ai_gui import Accounts
from watcad.ai import client
from watcad.ai.controller import ChatController
from watcad.ai.panel import ChatPanel


class Bridge(QObject):
    changed = Signal()
    finished = Signal(bool, str)
    stop_requested = Signal()

    def __init__(self):
        super().__init__()
        self.active = None
        self.locked = None
        self.busy = False
        self.runs = []
        self.files = []
        self.stops = 0
        self.reads = 0

    def targets(self):
        options = [("new", "New Part")]
        if self.active:
            options.append((self.active, "secret.watPart"))
        return options

    def context(self, key):
        self.reads += 1
        if key == "new":
            return {"target": "new", "units": "mm"}
        if key != self.active:
            raise ValueError("Document no longer active.")
        return {"target": "current", "body": "b0", "selection": {"s1": {"pad_end": "f3"}}}

    def begin(self, key):
        if self.busy:
            raise ValueError("Finish your sketch first.")
        assert self.locked is None
        self.locked = key
        self.changed.emit()

    def release(self):
        self.locked = None
        self.changed.emit()

    def stop(self):
        self.stops += 1
        self.release()

    def run(self, code, requirements, defaults, *, prompt):
        assert self.locked is not None
        self.runs.append((code, requirements, defaults, prompt))

    def file_action(self, action, name=""):
        assert not self.locked
        self.files.append((action, name))
        self.finished.emit(True, "Saved secret.watPart")

    def finish(self, success, summary):
        self.release()
        self.finished.emit(success, summary)


def call(name="propose_model", /, **kwargs):
    args = kwargs or dict(code="plate(100,60,10)", requirements=["100×60×10"], defaults=[])
    return {"type": "function_call", "namespace": "watcad", "status": "completed",
            "name": name, "arguments": json.dumps(args, ensure_ascii=False)}


def complete(reply, *items, tokens=8):
    reply.end(_event("response.completed", response={
        "status": "completed", "output": items, "model": "test", "usage": {"total_tokens": tokens},
    }))


@pytest.fixture
def panel(monkeypatch):
    app = QApplication.instance() or QApplication(["watcad-model"])
    monkeypatch.setattr(client, "QNetworkAccessManager", Network)
    monkeypatch.setattr(ChatPanel, "_show_welcome", lambda self: None)
    c = ChatController(auth=Accounts(), bridge=Bridge())
    p = ChatPanel(controller=c)
    p.show()
    p.start()
    app.processEvents()
    p.sign_in.click()
    p.requests = c.client._network.requests
    p.requests[0][2].end(b'{"models":[{"slug":"test","display_name":"Test","visibility":"list"}]}')
    p.credits.setChecked(True)
    p.limit.setChecked(True)
    p.confirm.click()
    assert c.ready
    yield p
    p.shutdown()
    p.close()
    app.processEvents()


def model_request(p, question="100×60×10 の板"):
    if not p.control.target:
        p.mode.activated.emit(1)
    p.editor.setPlainText(question)
    p.send.click()
    return p.requests[-1][1:]


def test_compact_reference_reduces_rendered_request_bytes(panel, monkeypatch):
    """Compare the same UTF-8 POST with only the local API reference changed."""
    from watcad import cadscript_api

    sizes = []
    post = Network.post

    def capture(self, request, body):
        sizes.append(len(body))
        return post(self, request, body)

    monkeypatch.setattr(Network, "post", capture)
    prompt = "100×60×10 mm の板。四隅から 10 mm に直径 6 mm の貫通穴を 4 個。"
    compact, _ = model_request(panel, prompt)
    panel.stop.click()
    full_reference = cadscript_api.reference()
    monkeypatch.setattr(cadscript_api, "reference", lambda query: full_reference)
    full, _ = model_request(panel, prompt)
    panel.stop.click()
    assert len(sizes) == 2 and sizes[0] < sizes[1]
    assert compact == dict(full, instructions=compact["instructions"])
    assert "corner_holes(" in compact["instructions"] and "sketch(" not in compact["instructions"]
    assert full["instructions"].endswith(full_reference)
    print(f"Model request (UTF-8 bytes) compact={sizes[0]} full={sizes[1]}")


def test_model_opt_in_review_and_exact_dispatch(panel):
    p, c = panel, panel.control
    bridge = c.bridge
    assert not c.target and not bridge.reads
    p.editor.setPlainText("Normal chat draft")
    p.mode.activated.emit(1)
    assert c.target == "new" and p.review.isVisible()
    assert not p.editor.toPlainText()
    review = c.review()
    assert '"target": "new"' in review and len(p.requests) == 1
    body, reply = model_request(p)
    assert body["store"] is False and body["stream"] and body["parallel_tool_calls"] is False
    assert body["tool_choice"] == "required"
    tools, = body["tools"]
    assert tools["type"] == "namespace" and tools["name"] == "watcad"
    assert [t["name"] for t in tools["tools"]] == [
        "propose_model", "request_clarification", "request_file_action"]
    assert all(t["strict"] and not t["parameters"]["additionalProperties"] for t in tools["tools"])
    assert "WATCAD Python" in body["instructions"]
    assert bridge.locked == "new" and not p.mode.isEnabled()
    reply.receive(_event("response.output_text.delta", delta="plate(1,1,1)"))
    reply.receive(_event("response.output_item.done", item=call()))
    assert not bridge.runs
    complete(reply, call())
    assert bridge.runs == [("plate(100,60,10)", ["100×60×10"], [], "100×60×10 の板")]
    assert c.streaming and c.session.usage.total == 8
    bridge.active = "runtime-A"
    bridge.finish(True, "Pad added.")
    assert c.target == bridge.active and not c.streaming
    assert "Pad added." in p.transcript.toPlainText()
    assert p.code.isVisible() and not p.fix.isVisible()
    # Follow-up sees only summary and the selected part, not script or filename.
    follow, reply = model_request(p, "上面を3mm移動")
    raw = json.dumps(follow["input"])
    assert "pad_end" in raw and "Model updated." in raw and "Pad added." not in raw
    assert "runtime-A" not in raw and "secret.watPart" not in raw and "plate(" not in raw
    p.stop.click()
    assert not bridge.locked and bridge.stops == 1 and reply.aborted
    p.mode.activated.emit(0)
    assert p.editor.toPlainText() == "Normal chat draft"
    p.send.click()
    chat = p.requests[-1][1]
    assert "instructions" not in chat and "tools" not in chat
    assert chat["input"] == [{"role": "user", "content": "Normal chat draft"}]
    complete(p.requests[-1][2], call())
    assert len(bridge.runs) == 1


@pytest.mark.parametrize("items", [
    [], [call(), call()], [dict(call(), namespace="other")], [dict(call(), status="in_progress")],
    [dict(call(), arguments="bad")], [call("run"), {"type": "message"}],
    [call(code="x", requirements="bad", defaults=[])],
    [call(code="x", requirements=[], defaults=[], extra=True)],
    [call("request_file_action", action="delete", name="x")],
    [dict(call(), arguments='{"code":"x","code":"y","defaults":[],"requirements":[]}')],
])
def test_reject_unknown_malformed_or_multiple_tools(panel, items):
    _, reply = model_request(panel)
    complete(reply, *items)
    c = panel.control
    assert c.error and not c.bridge.locked and not c.streaming
    assert not c.bridge.runs and not c.bridge.files and len(panel.requests) == 2
    assert c.session.usage.total == 8


def test_clarification_then_explicit_fix_and_totals(panel):
    p, c = panel, panel.control
    _, reply = model_request(p, "板を作成")
    complete(reply, call("request_clarification", question="寸法は？"))
    assert not c.bridge.locked and "寸法は？" in p.transcript.toPlainText()
    _, reply = model_request(p, "100×60×10")
    complete(reply, call(), tokens=12)
    assert c.bridge.runs[-1][-1] == "板を作成\n100×60×10"
    c.bridge.finish(False, "Line 1 invalid dimensions\nFile /private/model.watPart")
    assert p.fix.isVisible() and p.fix.isEnabled() and len(p.requests) == 3
    p.editor.setPlainText("Do not send my next draft")
    p.fix.click()
    body, reply = p.requests[-1][1:]
    assert len(p.requests) == 4 and "private" not in str(body) and "my next draft" not in str(body)
    assert "invalid dimensions" in str(body)
    complete(reply, call(), tokens=13)
    c.bridge.active = "part"
    c.bridge.finish(True, "Plate complete.")
    assert c.session.usage.total == 33 and "Task · 3 requests · 33 tokens" in p.transcript.toPlainText()
    assert p.editor.toPlainText() == "Do not send my next draft"
    assert not p.fix.isVisible()
    p.target.activated.emit(0)
    assert not c.session.current.turns and c.target == "new"


@pytest.mark.parametrize("change", ["revision", "selection", "summary"])
def test_fix_rechecks_the_failed_target_before_each_send(panel, monkeypatch, change):
    c = panel.control
    c.bridge.active = "private-key"
    revision = ["private-revision", ("edge-1", "edge-2")]
    context = c.bridge.context(c.bridge.active)
    monkeypatch.setattr(c.bridge, "context", lambda key: context)
    if change != "summary":
        monkeypatch.setattr(c.bridge, "revision", lambda: tuple(revision), raising=False)
    body, reply = model_request(panel, "選択したエッジを丸めて")
    assert "private-" not in str(body)
    complete(reply, call(code="fillet(2)", requirements=["R2"], defaults=[]))
    c.bridge.finish(False, "Invalid radius")
    old_review = c.review(fix=True)
    assert "fillet(2)" in old_review and "private-" not in old_review
    panel.editor.setPlainText("新しい依頼")
    if change == "revision":
        revision[0] = "private-revision-2"
    elif change == "selection":
        revision[1] = ("edge-2", "edge-1")
    else:
        # Even a bridge with no local revision must detect an altered summary.
        context["selection"]["s1"]["pad_end"] = "f7"
    reviews = []
    monkeypatch.setattr(panel, "_show_text", lambda title, text: reviews.append(text))
    panel.review.click()
    assert "新しい依頼" in reviews[0] and "selection has changed" in reviews[0]
    assert "fillet(2)" not in reviews[0] and "private-" not in reviews[0]
    panel.fix.click()
    assert len(panel.requests) == 2 and not c.streaming and not c.bridge.locked
    assert "selection has changed" in c.error and c.session.usage.total == 8
    assert panel.editor.toPlainText() == "新しい依頼"
    panel.send.click()
    assert len(panel.requests) == 3
    assert "repair" not in json.loads(panel.requests[-1][1]["input"][-1]["content"])
    panel.stop.click()


def test_unchanged_target_allows_fix_without_sending_local_identity(panel, monkeypatch):
    c = panel.control
    c.bridge.active = "private-key"
    monkeypatch.setattr(c.bridge, "revision", lambda: ("private-revision", "private-edge"), raising=False)
    _, reply = model_request(panel, "選択したエッジを丸めて")
    complete(reply, call(code="fillet(2)", requirements=["R2"], defaults=[]))
    c.bridge.finish(False, "Invalid radius")
    panel.fix.click()
    body = panel.requests[-1][1]
    assert c.bridge.locked == c.bridge.active and "private-" not in str(body)
    assert json.loads(body["input"][-1]["content"])["repair"]["script"] == "fillet(2)"
    panel.stop.click()


def test_new_part_fix_does_not_depend_on_active_document_revision(panel, monkeypatch):
    c = panel.control
    monkeypatch.setattr(c.bridge, "revision", lambda: pytest.fail("Unrelated Part read"), raising=False)
    _, reply = model_request(panel)
    complete(reply, call())
    c.bridge.finish(False, "Invalid dimensions")
    c.bridge.active = "unrelated"
    c.bridge.changed.emit()
    panel.fix.click()
    assert c.bridge.locked == "new"
    assert "repair" in json.loads(panel.requests[-1][1]["input"][-1]["content"])
    panel.stop.click()


def test_japanese_face_move_supplies_edit_signatures(panel):
    panel.control.bridge.active = "part"
    body, _ = model_request(panel, "この面を3 mm外に出して")
    assert "set_parameter(feature, length=" in body["instructions"]
    assert "sketch(" not in body["instructions"]
    panel.stop.click()


def test_file_dialog_and_no_leak_across_documents(panel):
    p, c = panel, panel.control
    c.bridge.active = "key-a"
    _, reply = model_request(p, "別名保存")
    complete(reply, call("request_file_action", action="save_as", name="Bracket"))
    assert c.bridge.files == [("save_as", "Bracket")] and not c.streaming
    assert not c.session.current.context()
    p.editor.setPlainText("Part A only")
    c.bridge.active = "key-b"
    c.bridge.changed.emit()
    assert c.target == "key-b" and not p.editor.toPlainText()
    body, reply = model_request(p, "フィレット")
    assert "Part A" not in str(body) and "key-b" not in str(body)
    complete(reply, call())
    c.bridge.stop_requested.emit()
    assert not c.streaming and not c.bridge.locked and c.bridge.stops == 1
    assert c.session.usage.total == 16
    c.bridge.finished.emit(True, "stale")
    assert "stale" not in p.transcript.toPlainText()
    c.bridge.active = "key-a"
    c.bridge.changed.emit()
    assert p.editor.toPlainText() == "Part A only"


def test_busy_and_plan_limits_block_actions(panel):
    p, c = panel, panel.control
    c.bridge.busy = True
    model_request(p)
    assert "sketch" in c.error and not c.streaming and len(p.requests) == 1
    assert p.editor.toPlainText()
    c.bridge.busy = False
    _, reply = model_request(p)
    reply.end(_event("response.failed", response={
        "error": {"code": "subscription_sharing_usage_limit_exceeded"}}))
    assert not c.bridge.locked and not c.confirmed and not c.ready and c.blocked == "limit"
    assert not c.bridge.runs and len(p.requests) == 2


def test_cancel_and_end_chat_during_modeling(panel):
    p, c = panel, panel.control
    _, reply = model_request(p)
    c.bridge.stop_requested.emit()
    assert reply.aborted and not c.streaming and not c.bridge.locked
    complete(reply, call())
    assert not c.bridge.runs and c.session.usage.missing == 1
    assert "partial" in p.transcript.toPlainText()
    _, reply = model_request(p)
    complete(reply, call())
    assert c.streaming and c.session.usage.total == 8
    p.end.click()
    assert c.bridge.stops == 2 and not c.streaming and not c.session.current.turns
    c.bridge.finished.emit(True, "ignored")
    assert not c.session.current.turns
    c.select_chat(0)
    assert c.session.current.turns[-1].status == "Stopped"
    assert c.session.usage.total == 8 and c.session.usage.missing == 1


def test_model_history_and_drafts_isolated_by_account_and_document(panel):
    p, c = panel, panel.control
    c.bridge.active = "part-a"
    _, reply = model_request(p)
    complete(reply, call("request_clarification", question="Private question"))
    p.editor.setPlainText("Private draft")
    c.sign_in("other")
    assert c.target is None and not c.session.current.turns and not c.session.current.draft
    c.select_target("part-a")
    assert not c.session.current.turns and not c.session.current.draft
    c.bridge.active = "part-b"
    c.bridge.changed.emit()
    c.sign_in("me")
    assert c.target == "part-b" and not c.session.current.turns and not c.session.current.draft
    c.bridge.active = "part-a"
    c.bridge.changed.emit()
    assert c.session.current.draft == "Private draft" and "Private question" in p.transcript.toPlainText()


def test_no_repair_offer_for_dismissed_preview(panel):
    _, reply = model_request(panel)
    complete(reply, call())
    panel.control.bridge.finish(False, "Preview canceled. The Part was not changed.")
    assert not panel.control.can_fix and not panel.control.streaming
    assert not panel.control.session.current.context()
