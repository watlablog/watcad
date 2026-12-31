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
    names = ["MVP gate", "authorize"] + [f"{s} ({p})" for s in ("create", "edit", "check") for p in ci.SYSTEMS["all"]]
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
    with pytest.raises(ValueError, match="watch --retry-infra"):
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


@pytest.mark.parametrize("merge", [False, True])
def test_checked_workflow_only_update(monkeypatch, merge):
    code, wf, main = ("a" * 40, "b" * 40, "c" * 40)
    cmds = {("git", "show", "-s", "--format=%P", wf): code + (" " + main if merge else ""),
            ("git", "diff", "--no-renames", "--name-only", code, wf): ci.WORKFLOW,
            ("git", "show", "-s", "--format=%P", code): SHA}
    monkeypatch.setattr(ci, "command", lambda *args: cmds[args])
    monkeypatch.setattr(ci, "api", {"git/ref/heads/main": {"object": {"sha": main}}}.__getitem__)
    assert ci.follows_reviewed_head(SHA, wf)
    assert not ci.follows_reviewed_head("d" * 40, wf)
    cmds["git", "diff", "--no-renames", "--name-only", code, wf] += "\ntools/ci/foo.py"
    assert not ci.follows_reviewed_head(SHA, wf)


def details(job, attempt=1, **changes):
    return dict(id=job["databaseId"], name=job["name"], run_id=123, run_attempt=attempt, head_sha=SHA,
                status="completed", conclusion=job["conclusion"], runner_id=0, runner_name="", steps=[],
                started_at=T0, created_at=T0,
                check_run_url=f"https://api.github.com/repos/{ci.REPO}/check-runs/{job['databaseId']}") | changes


@pytest.mark.parametrize("phase", ["build", "test", "artifact"])
def test_failure_classification(monkeypatch, phase):
    job = details(view()["jobs"][-1], conclusion="failure", runner_id=99)
    step = {"name": "Verify native installation and document identity", "conclusion": "failure"}
    monkeypatch.setattr(ci, "command", lambda *args: f"WATCAD_CI_PHASE=build\nWATCAD_CI_PHASE={phase}\n")
    assert ci.classify(job | {"steps": [step]}) == phase
    for name, expected in [("Check administrator, revision and reviewed workflow", "authorization"),
                           ("Recheck administrator before candidate upload", "authorization"),
                           ("Validate artifact lineage and fetch inputs", "artifact"),
                           ("Test workflow authorization with mock responses", "test"),
                           ("Require all selected jobs", "upstream")]:
        assert ci.classify(job | {"steps": [step | {"name": name}]}) == expected
    for result in ("timed_out", "cancelled"):
        assert ci.classify(job | {"conclusion": result}) == result
    assert ci.classify(job | {"status": "queued"}) == "queued"


def test_never_retry_unconfirmed_cancellations(monkeypatch):
    job = details(view()["jobs"][-1], conclusion="cancelled")
    notes = [{"annotation_level": "notice", "message": "Due to capacity constraints"}]
    monkeypatch.setattr(ci, "api", lambda _: notes)
    assert ci.classify(job) == "cancelled"
    notes.append({"annotation_level": "failure", "message": ci.ALLOCATION_ERROR})
    assert ci.classify(job) == "abandoned"
    for assigned in ({"runner_id": 99}, {"runner_name": "host"}, {"steps": [{"name": "setup"}]}):
        assert ci.classify(job | assigned) == "cancelled"
    with pytest.raises(ValueError, match="check URL"):
        ci.classify(job | {"check_run_url": "https://example.org/check-runs/123"})


class Remote:
    """Minimal gh and Jobs/Checks REST responses, with fresh job IDs per attempt."""
    def __init__(self, monkeypatch, failures=0):
        self.attempt = 1
        self.failures = failures
        self.posts, self.sleeps = [], []
        self.permissions = dict(owner="admin", operator="admin", rerunner="admin")
        self.lose_reply = False
        self.block = False
        self.mixed = False
        self.status = "completed"
        self.started = T0
        monkeypatch.setattr(ci, "api", self.api)
        monkeypatch.setattr(ci, "command", self.command)
        monkeypatch.setattr(ci, "preflight", lambda: (SHA, 5))
        monkeypatch.setattr(ci, "check_head", lambda sha: None)
        monkeypatch.setattr(ci.time, "sleep", self.sleeps.append)

    def info(self):
        result = view(attempt=self.attempt, status=self.status)
        for job in result["jobs"]:
            job["databaseId"] += 100 * self.attempt
        if self.attempt <= self.failures:
            result["conclusion"] = "failure"
            result["jobs"][0]["conclusion"] = "failure"
            result["jobs"][-1]["conclusion"] = "cancelled"
            if self.mixed:
                result["jobs"][-2]["conclusion"] = "timed_out"
        return result

    def api(self, endpoint):
        if endpoint.startswith("collaborators/"):
            return {"permission": self.permissions[endpoint.split("/")[1]]}
        if endpoint == "actions/runs/123":
            return dict(id=123, workflow_id=5, run_attempt=self.attempt, head_sha=SHA, head_branch=ci.BRANCH,
                        status=self.status, path=ci.WORKFLOW, actor={"login": "owner"}, run_started_at=self.started,
                        triggering_actor={"login": "rerunner"})
        if endpoint.startswith("actions/jobs/"):
            job = next(j for j in self.info()["jobs"] if j["databaseId"] == int(endpoint.split("/")[-1]))
            row = details(job, self.attempt)
            if job["name"] == "MVP gate":
                row.update(runner_id=42, steps=[dict(name="Require all selected jobs", conclusion="failure")])
            if job["conclusion"] == "timed_out":
                row.update(runner_id=7)
            return row
        assert endpoint == f"check-runs/{100 * self.attempt + 11}/annotations?per_page=100"
        return [{"annotation_level": "failure", "message": ci.ALLOCATION_ERROR}]

    def command(self, *args):
        if args[:3] == ("gh", "run", "view"):
            assert args[3:6] == ("123", "--repo", ci.REPO)
            return json.dumps(self.info())
        if args == ("gh", "api", "--hostname", "github.com", "user", "--jq", ".login"):
            return "operator"
        assert args[:6] == ("gh", "api", "--hostname", "github.com", "--method", "POST")
        self.posts.append(args[6])
        if not self.block:
            self.attempt += 1
        if self.lose_reply:
            raise TimeoutError("reply lost")


def test_job_only_retries_are_bounded_across_restarts(monkeypatch):
    remote = Remote(monkeypatch, failures=3)
    state = [record(fix="native-link")]
    with ci.local_session(), pytest.raises(ValueError, match="Two infrastructure"):
        ci.watch(state, retry_infra_enabled=True)
    assert remote.posts == [f"repos/{ci.REPO}/actions/jobs/{i}/rerun" for i in (111, 211)]
    assert remote.sleeps == [60, 180]
    with ci.local_session() as restored, pytest.raises(ValueError, match="Two infrastructure"):
        assert len(restored) == 1 and restored[0]["attempt"] == 3
        assert restored[0]["infra_only"] and len(restored[0]["reruns"]) == 2
        assert ci.retry_delay(restored[0], "check (macos)") == 60
        assert not ci.limits([record(fix="native-link"), record(fix="native-link")] + restored)
        ci.watch(restored, retry_infra_enabled=True)
    assert len(remote.posts) == 2


def test_only_retry_confirmed_infra_when_opted_in(monkeypatch):
    remote = Remote(monkeypatch, failures=1)
    state = [record()]
    with ci.local_session(), pytest.raises(ValueError, match="missing"):
        ci.watch(state)
    assert not remote.posts
    remote.mixed = True
    with ci.local_session(), pytest.raises(ValueError, match="missing"):
        ci.watch(state, retry_infra_enabled=True)
    assert not remote.posts and "timed_out" in state[0]["failures"].values()
    remote.mixed = False
    with ci.local_session():
        ci.watch(state, retry_infra_enabled=True)
    assert len(remote.posts) == 1 and state[0]["result"] == "success"
    assert state[0]["attempt"] == 2 and not state[0]["failures"]


@pytest.mark.parametrize("actor", ["owner", "operator", "rerunner"])
def test_job_rerun_denies_non_admin(monkeypatch, actor):
    remote = Remote(monkeypatch)
    remote.permissions[actor] = "write"
    with pytest.raises(ValueError, match="administrator"):
        ci.rerun([record(attempt=1, result="success")], 111)
    assert not remote.posts


@pytest.mark.parametrize("rejected", [record(attempt=1, mode="candidate"),
                                      record(attempt=1, mode="diagnostics"), record(attempt=2)])
def test_manual_rerun_must_match_authorized_run(monkeypatch, rejected):
    remote = Remote(monkeypatch)
    with pytest.raises(ValueError):
        ci.rerun([rejected], 111)
    with pytest.raises(ValueError, match="Unexpected job"):
        ci.rerun([record(attempt=1)], 999)
    assert not remote.posts


@pytest.mark.parametrize("block", [False, True])
def test_partial_rerun_lost_response_never_double_posts(monkeypatch, block):
    remote = Remote(monkeypatch)
    remote.lose_reply, remote.block = True, block
    state = [record(result="success", attempt=1)]
    with ci.local_session(), pytest.raises(TimeoutError):
        ci.rerun(state, 111)
    with ci.local_session() as restored:
        assert restored[-1]["pending"] and "result" not in restored[-1]
        with pytest.raises(ValueError, match="Watch"):
            ci.rerun(restored, 111)
        if block:
            with pytest.raises(ValueError, match="unresolved"):
                ci.watch(restored, retry_infra_enabled=True)
        else:
            ci.watch(restored)
            assert restored[-1]["result"] == "success" and restored[-1]["attempt"] == 2
    assert len(remote.posts) == 1


def test_latest_attempt_logs(monkeypatch):
    commands = []
    monkeypatch.setattr(ci, "view", lambda run: view(attempt=3))
    monkeypatch.setattr(ci, "command", lambda *args: commands.append(args) or "")
    ci.logs(record(attempt=3), None)
    assert commands[0][-3:] == ("--attempt", "3", "--log-failed")


def test_rerun_needs_actual_job_execution_and_authorized_actor(monkeypatch):
    remote = Remote(monkeypatch)
    state = [record(result="success", attempt=1)]
    with ci.local_session():
        ci.rerun(state, 111)
        remote.permissions["rerunner"] = "write"
        with pytest.raises(ValueError, match="administrator"):
            ci.watch(state)
        remote.permissions["rerunner"] = "admin"
        remote.started = "2026-01-10T13:31:00+00:00"
        with pytest.raises(ValueError, match="carried forward"):
            ci.watch(state)
    assert "result" not in state[-1] and len(remote.posts) == 1
