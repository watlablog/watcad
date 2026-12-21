"""Offline Responses events through the actual client, controller and Model panel."""

import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QDialog

from test_ai_client import Network, _event
from test_ai_gui import Accounts
from watcad.ai import client
from watcad.ai.controller import ChatController
from watcad.ai.panel import ChatPanel


class Bridge(QObject):
    changed = Signal()
    finished = Signal(bool, str)
    stop_requested = Signal()
    reviewing = False
    result_summary = history_summary = ""
    tabs = ()

    def __init__(self):
        super().__init__()
        self.active = None
        self.locked = None
        self.busy = False
        self.runs = []
        self.plans = []
        self.files = []
        self.stops = 0
        self.reads = 0

    @property
    def tab_count(self):
        return len(self.tabs)

    def targets(self):
        options = [("new", "New Part")]
        if self.active:
            options.append((self.active, "secret.watPart"))
        return options

    def context(self, key):
        self.reads += 1
        if key == "new":
            return {"target": "new", "units": "mm", "tabs": self.tabs}
        if key != self.active:
            raise ValueError("Document no longer active.")
        return {"target": "current", "body": "b0", "tabs": self.tabs, "selection": {"s1": {"pad_end": "f3"}}}

    def begin(self, key):
        if self.busy:
            raise ValueError("Finish your sketch first.")
        assert self.locked is None
        self.locked = key
        self.result_summary = self.history_summary = ""
        self.changed.emit()

    def release(self):
        self.reviewing = False
        self.locked = None
        self.changed.emit()

    def stop(self):
        self.stops += 1
        self.release()

    def run(self, code, requirements, defaults, *, prompt, target, actions):
        assert self.locked is not None
        self.runs.append((code, requirements, defaults, prompt))
        self.plans.append((target, actions))
        self.review_code, self.review_target, self.review_actions = code, target, actions

    def preview(self):
        self.reviewing = True
        self.changed.emit()

    def revise(self):
        assert self.reviewing and self.locked
        self.reviewing = False
        self.changed.emit()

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


def test_default_model_review_and_exact_dispatch(panel):
    p, c = panel, panel.control
    bridge = c.bridge
    assert c.target == "new" and not bridge.reads
    assert p.mode.currentText() == "Model"
    p.mode.activated.emit(0)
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
        "propose_model", "propose_actions", "request_clarification", "request_file_action"]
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
    [call("propose_actions", target="d1", code="", actions=["fit()"], requirements=[], defaults=[])],
    [call("propose_actions", target="current", code="", actions=[], requirements=[], defaults=[])],
    [call("propose_actions", target="../other", code="", actions=["fit()"], requirements=[], defaults=[])],
    [call("propose_actions", target="new", code="", actions=["x()\ny()"], requirements=[], defaults=[])],
    [call("explain_result", answer="Not requested")],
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
    assert len(c.session.current.turns) == 3 and c.target == "new"


@pytest.mark.parametrize("change", ["revision", "selection", "summary"])
def test_fix_rechecks_the_failed_target_before_each_send(panel, monkeypatch, change):
    c = panel.control
    c.bridge.active = "private-key"
    c.bridge.changed.emit()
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
    c.bridge.changed.emit()
    monkeypatch.setattr(c.bridge, "revision", lambda: ("private-revision", "private-edge"), raising=False)
    _, reply = model_request(panel, "選択したエッジを丸めて")
    complete(reply, call(code="fillet(2)", requirements=["R2"], defaults=[]))
    c.bridge.finish(False, "Invalid radius")
    panel.fix.click()
    body = panel.requests[-1][1]
    assert c.bridge.locked == c.bridge.active and "private-" not in str(body)
    assert json.loads(body["input"][-1]["content"])["repair"]["script"] == "fillet(2)"
    panel.stop.click()


def test_new_part_fix_requires_unchanged_workspace(panel):
    c = panel.control
    _, reply = model_request(panel)
    complete(reply, call())
    c.bridge.finish(False, "Invalid dimensions")
    c.bridge.active = "unrelated"
    c.bridge.changed.emit()
    panel.fix.click()
    assert c.target == "unrelated" and not c.bridge.locked
    assert len(panel.requests) == 2 and "changed" in c.error


def test_japanese_face_move_supplies_edit_signatures(panel):
    panel.control.bridge.active = "part"
    panel.control.bridge.changed.emit()
    body, _ = model_request(panel, "この面を3 mm外に出して")
    assert "set_parameter(feature, length=" in body["instructions"]
    assert "sketch(" not in body["instructions"]
    panel.stop.click()


def test_file_dialog_and_shared_draft_across_documents(panel):
    p, c = panel, panel.control
    c.bridge.active = "key-a"
    c.bridge.changed.emit()
    _, reply = model_request(p, "別名保存")
    complete(reply, call("request_file_action", action="save_as", name="Bracket"))
    assert c.bridge.files == [("save_as", "Bracket")] and not c.streaming
    assert not c.session.current.context()
    p.editor.setPlainText("Part A only")
    c.bridge.active = "key-b"
    c.bridge.changed.emit()
    assert c.target == "key-b" and p.editor.toPlainText() == "Part A only"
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
    assert not p.editor.toPlainText()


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


def test_model_history_shared_across_tabs_but_isolated_by_account(panel):
    p, c = panel, panel.control
    c.bridge.active = "part-a"
    c.bridge.changed.emit()
    _, reply = model_request(p)
    complete(reply, call("request_clarification", question="Private question"))
    p.editor.setPlainText("Private draft")
    c.sign_in("other")
    assert c.target == "part-a" and not c.session.current.turns and not c.session.current.draft
    c.select_target("part-a")
    assert not c.session.current.turns and not c.session.current.draft
    c.bridge.active = "part-b"
    c.bridge.changed.emit()
    c.sign_in("me")
    assert c.target == "part-b" and c.session.current.draft == "Private draft"
    c.bridge.active = "part-a"
    c.bridge.changed.emit()
    assert c.session.current.draft == "Private draft" and "Private question" in p.transcript.toPlainText()


def test_no_repair_offer_for_dismissed_preview(panel):
    _, reply = model_request(panel)
    complete(reply, call())
    panel.control.bridge.finish(False, "Preview canceled. The Part was not changed.")
    assert not panel.control.can_fix and not panel.control.streaming
    assert not panel.control.session.current.context()


def test_model_revise_preview_keeps_target_actions_and_task(panel):
    p, c = panel, panel.control
    bridge = c.bridge
    bridge.active = "runtime-1"
    bridge.tabs = [{"id": "d1", "name": "Plate"}, {"id": "d2", "name": "Bolt"}]
    bridge.changed.emit()
    assert "All tabs (2)" in p.model_notice.text() and "Bolt" in c.review()
    body, reply = model_request(p, "Boltに別Bodyを追加")
    assert "runtime-1" not in json.dumps(body)
    complete(reply, call("propose_actions", target="d2", code="new_body('pin')",
                         actions=["view('iso')"], requirements=[], defaults=[]))
    assert bridge.plans[-1] == ("d2", ["view('iso')"])
    bridge.preview()
    assert c.reviewing and c.streaming and p.send.text() == "Revise" and p.review.isEnabled()
    assert not p.mode.isEnabled() and not p.target.isEnabled()
    bridge.review_code = "new_body('corrected')"
    assert "corrected" in c.review()
    body, reply = model_request(p, "更にBodyを追加")
    proposal = json.loads(body["input"][-1]["content"])["preview"]
    assert proposal == dict(script="new_body('corrected')", actions=["view('iso')"],
                            target="d2", request="Boltに別Bodyを追加")
    assert not c.reviewing and c.streaming and bridge.locked == "runtime-1"
    complete(reply, call(code="new_body('pin')\nnew_body('holder')", requirements=[], defaults=[]))
    assert bridge.plans[-1] == ("d2", ["view('iso')"])
    bridge.preview()
    bridge.active = "runtime-2"
    bridge.history_summary = "Created b1 and b2."
    bridge.finish(True, "Applied")
    assert c.target == "runtime-2" and not c.streaming
    assert "Task · 2 requests · 16 tokens" in p.transcript.toPlainText()
    assert "Created b1 and b2." in c.review()
    assert "corrected" not in c.review() and "new_body(" not in c.review()


def test_bad_revision_cannot_change_destination(panel):
    p, c = panel, panel.control
    c.bridge.tabs = [{"id": "d1"}, {"id": "d2"}]
    _, reply = model_request(p)
    complete(reply, call("propose_actions", target="d2", code="plate(100,60,10)",
                         actions=[], requirements=[], defaults=[]))
    c.bridge.preview()
    _, reply = model_request(p, "板厚を倍に")
    complete(reply, call("propose_actions", target="d1", code="plate(100,60,20)",
                         actions=[], requirements=[], defaults=[]))
    assert len(c.bridge.runs) == 1 and not c.bridge.locked and not c.streaming
    assert "original Part" in c.error


def test_local_result_is_sent_only_after_review_and_confirmation(panel):
    p, c = panel, panel.control
    _, reply = model_request(p, "穴径を測る")
    complete(reply, call(code="measure_item('s1')", requirements=[], defaults=[]))
    c.bridge.result_summary = "Radius 3.125 mm"
    c.bridge.finish(True, "Radius 3.125 mm · private label")
    assert not c.streaming and p.with_result.isVisible() and len(p.requests) == 2
    p.editor.setPlainText("この値を解説して")
    assert "3.125" not in c.review() and "3.125" in c.review(with_result=True)
    assert "private label" not in c.review(with_result=True)
    p.with_result.click()
    next(d for d in p.findChildren(QDialog) if d.isVisible()).reject()
    assert len(p.requests) == 2
    p.with_result.click()
    next(d for d in p.findChildren(QDialog) if d.isVisible()).accept()
    body, reply = p.requests[-1][1:]
    assert json.loads(body["input"][-1]["content"])["result"] == "Radius 3.125 mm"
    assert "explain_result" in [tool["name"] for tool in body["tools"][0]["tools"]]
    complete(reply, call("explain_result", answer="直径6.25 mm"))
    assert "直径6.25 mm" in p.transcript.toPlainText()
    assert not c.streaming and not c.bridge.locked and len(c.bridge.runs) == 1
    assert "3.125" not in c.review() and "6.25" not in c.review()


def test_fix_keeps_explicit_tab_and_actions_without_repeating_a_canceled_save(panel):
    p, c = panel, panel.control
    bridge = c.bridge
    bridge.active = "runtime-A"
    bridge.tabs = [{"id": "d1", "name": "Plate"}]
    bridge.changed.emit()
    c.select_target("new")
    _, reply = model_request(p, "Plateに新しいBodyを作り、保存")
    actions = ["view('fit')", "file('save')"]
    complete(reply, call("propose_actions", target="d1", code="new_body('pin')",
                         actions=actions, requirements=[], defaults=[]))
    bridge.finish(False, "The alias is already used.")
    p.fix.click()
    body, reply = p.requests[-1][1:]
    request = json.loads(body["input"][-1]["content"])
    assert request["repair"]["actions"] == actions and request["repair"]["target"] == "d1"
    complete(reply, call(code="new_body('another')", requirements=[], defaults=[]))
    assert bridge.plans[-1] == ("d1", actions)
    bridge.preview()
    bridge.finish(True, "File operation canceled or failed. The approved model was kept.")
    assert c.target == "runtime-A" and not c.can_fix and len(bridge.runs) == 2
    _, reply = model_request(p, "保存")
    complete(reply, call("propose_actions", target="d1", code="", actions=["file('save')"],
                         requirements=[], defaults=[]))
    bridge.finish(False, "File operation canceled or failed. Check the workbench for details.")
    assert not c.can_fix and not c.streaming and len(p.requests) == 4


def test_preview_clarification_then_switch_target_drops_proposal(panel):
    p, c = panel, panel.control
    bridge = c.bridge
    bridge.active = "runtime-A"
    bridge.changed.emit()
    _, reply = model_request(p)
    complete(reply, call())
    bridge.preview()
    _, reply = model_request(p, "板厚を変えて")
    complete(reply, call("request_clarification", question="厚さは？"))
    assert not c.streaming and not bridge.locked and "plate(" in c.review()
    bridge.active = "runtime-B"
    bridge.changed.emit()
    body, _ = model_request(p, "別の板を作成")
    assert "preview" not in json.loads(body["input"][-1]["content"])
    assert c.streaming and bridge.locked == "runtime-B"
    p.stop.click()
