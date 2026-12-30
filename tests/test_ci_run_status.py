"""Local CI control only. No network, git mutations or live credentials."""
from argparse import Namespace
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/run_status.py"
spec = importlib.util.spec_from_file_location("run_status", SCRIPT)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)
SHA = "2" * 40
T0 = "2026-01-10T13:21:00+00:00"


def record(**changes):
    data = dict(id=123, workflow=5, mode="verify", platform="all", sha=SHA,
                retry=False, fix="", started=T0, result="failure")
    return data | changes


def view(**changes):
    names = ["MVP gate"] + [f"{s} ({p})" for s in ("create", "edit", "check") for p in ci.SYSTEMS["all"]]
    return dict(databaseId=123, workflowDatabaseId=5, headBranch=ci.BRANCH, headSha=SHA,
                event="workflow_dispatch", attempt=1, displayTitle=f"WATCAD verify all {SHA}",
                createdAt=T0, status="completed", conclusion="success",
                jobs=[dict(name=name, conclusion="success", databaseId=i+1) for i, name in enumerate(names)]) | changes


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(ci, "STATE", tmp_path / "ci/run-status.json")
    monkeypatch.setattr(ci, "command", lambda *args: pytest.fail(f"unexpected command {args}"))


def test_preflight_local_and_remote_agree(monkeypatch):
    cmds = {("gh", "--version"): "2", ("gh", "auth", "status", "--active", "--hostname", "github.com"): "",
            ("git", "remote", "get-url", "origin"): "https://github.com/watlablog/watcad.git",
            ("git", "rev-parse", "HEAD"): SHA, ("git", "branch", "--show-current"): ci.BRANCH,
            ("git", "status", "--porcelain"): "",
            ("git", "ls-tree", "HEAD:.github/workflows"): "100644 blob deadbeef\tbuild.yml"}
    remote = {f"git/ref/heads/{ci.BRANCH}": {"object": {"sha": SHA}},
              "contents/.github/workflows?ref=main": [{"name": "build.yml", "sha": "deadbeef"}],
              "actions/workflows/build.yml": {"id": 5, "state": "active", "path": ci.WORKFLOW}}
    monkeypatch.setattr(ci, "command", lambda *args: cmds[args])
    monkeypatch.setattr(ci, "api", remote.__getitem__)
    assert ci.preflight() == (SHA, 5)
    for key in ("remote", "branch", "status", "ls-tree"):
        cmd = next(k for k in cmds if k[1] == key)
        before, cmds[cmd] = cmds[cmd], "main"
        with pytest.raises(ValueError):
            ci.preflight()
        cmds[cmd] = before
    remote[f"git/ref/heads/{ci.BRANCH}"]["object"]["sha"] = "3" * 40
    with pytest.raises(ValueError, match="outside changes"):
        ci.preflight()


@pytest.mark.parametrize("field,value", [
    ("databaseId", 124), ("workflowDatabaseId", 6), ("headBranch", "main"), ("headSha", "3" * 40),
    ("event", "push"), ("attempt", 2), ("displayTitle", f"WATCAD candidate all {SHA}"),
])
def test_mismatched_result_refused(field, value):
    with pytest.raises(ValueError):
        ci.verify_run(record(), view(**{field: value}))


def test_corrections_and_transient_retries_survive_restart(monkeypatch):
    monkeypatch.setattr(ci, "command", lambda *args: SHA)
    failed = [record()]
    ci.plan_dispatch(failed, "3"*40, "verify", "all", "compile-id", False)
    ci.plan_dispatch(failed, SHA, "verify", "all", "", True)
    for args in [(SHA, "verify", "all", "", False),
                 ("3"*40, "verify", "linux", "compile-id", False),
                 (SHA, "candidate", "all", "", False),
                 (SHA, "verify", "windows", "", True)]:
        with pytest.raises(ValueError):
            ci.plan_dispatch(failed, *args)
    retries = failed + [record(retry=True), record(retry=True)]
    with pytest.raises(ValueError, match="Two retries"):
        ci.plan_dispatch(retries, SHA, "verify", "all", "", True)
    with pytest.raises(ValueError, match="Two retries"):
        ci.plan_dispatch(retries, "3"*40, "verify", "all", "compile-id", False)
    with ci.local_session():
        ci.save(failed + [record(sha=str(i)*40, fix="compile-id") for i in range(3, 6)])
    with ci.local_session() as restored:
        with pytest.raises(ValueError, match="Three unsuccessful"):
            ci.plan_dispatch(restored, "6"*40, "verify", "all", "link-test", False)
    assert "Ten" in ci.limits([record(fix=f"err-{i}", sha=f"{i:040x}") for i in range(10)])
    monkeypatch.setattr(ci, "command", lambda *args: "unknown-parent")
    with pytest.raises(ValueError, match="direct child"):
        ci.plan_dispatch(failed, "3"*40, "verify", "all", "compile-id", False)


def test_recover_uncertain_dispatch_and_require_all_jobs(monkeypatch):
    args = Namespace(mode="verify", platform="all", fix="", retry=False)
    monkeypatch.setattr(ci, "preflight", lambda: (SHA, 5))

    def lose_reply(endpoint, *fields):
        assert endpoint == "actions/workflows/build.yml/dispatches"
        assert f"ref={ci.BRANCH}" in fields and f"inputs[expected_sha]={SHA}" in fields
        raise TimeoutError()

    monkeypatch.setattr(ci, "api", lose_reply)
    with ci.local_session() as state, pytest.raises(TimeoutError):
        ci.dispatch(state, args)
    result = view(createdAt=state[-1]["started"])
    monkeypatch.setattr(ci, "check_head", lambda sha: None)
    monkeypatch.setattr(ci, "command", lambda *args: json.dumps(result))
    with ci.local_session() as state:
        with pytest.raises(ValueError, match="Unfinished"):
            ci.dispatch(state, args)
        with pytest.raises(ValueError, match="Unexpected"):
            ci.watch(state, recover=124)
        result["createdAt"] = "2001-01-01T00:00:00Z"
        with pytest.raises(ValueError, match="predates"):
            ci.watch(state, recover=123)
        result["createdAt"] = state[-1]["started"]
        assert "id" not in state[-1]
        ci.watch(state, recover=123)
    with ci.local_session() as state:
        assert state[-1]["result"] == "success"
        result["jobs"][-1]["conclusion"] = "skipped"
        with pytest.raises(ValueError, match="missing"):
            ci.watch(state)
        assert state[-1]["result"] == "failure"


def test_dispatch_version_branch_and_id_persisted(monkeypatch):
    cmds = []

    def respond(*args):
        cmds.append(args)
        return json.dumps({"workflow_run_id": 123,
                           "html_url": "https://github.com/watlablog/watcad/actions/runs/123"})

    monkeypatch.setattr(ci, "command", respond)
    monkeypatch.setattr(ci, "preflight", lambda: (SHA, 5))
    with ci.local_session() as state:
        ci.dispatch(state, Namespace(mode="verify", platform="macos-linux", fix="", retry=False))
    assert len(cmds) == 1
    assert cmds[0][:2] == ("gh", "api")
    assert {"X-GitHub-Api-Version: 2026-03-10", f"repos/{ci.REPO}/actions/workflows/build.yml/dispatches",
            f"ref={ci.BRANCH}", "inputs[mode]=verify", "inputs[platform]=macos-linux",
            f"inputs[expected_sha]={SHA}"} <= set(cmds[0])
    with ci.local_session() as saved:
        assert saved[0]["id"] == 123 and saved[0]["sha"] == SHA
        assert saved[0]["url"].endswith("/runs/123")


def test_status_polls_and_checks_both_ends(monkeypatch):
    run = record()
    checked = []
    events = [view(status="in_progress", conclusion=None), view()]
    monkeypatch.setattr(ci, "check_head", checked.append)
    monkeypatch.setattr(ci, "command", lambda *args: json.dumps(events.pop(0)))
    monkeypatch.setattr(ci.time, "sleep", lambda _: None)
    with ci.local_session():
        ci.watch([run])
    assert checked == [SHA, SHA] and run["result"] == "success"


def test_logs_are_scoped_and_terminal_safe(monkeypatch, capsys):
    monkeypatch.setattr(ci, "view", lambda run: view())
    monkeypatch.setattr(ci, "command", lambda *args: "✗ bad\033[2J ghp_dummy mail@example.org TOKEN=sample")
    with pytest.raises(ValueError, match="outside"):
        ci.logs(record(), 99)
    ci.logs(record(), 3)
    text = capsys.readouterr().out
    assert "bad" in text and "\033" not in text and text.count("[redacted]") == 3
