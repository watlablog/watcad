"""Release policy, permissions and cross-attempt evidence, with no network."""
import base64
import importlib.util
import io
import json
from pathlib import Path
import re
from urllib.error import HTTPError

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools/ci"
spec = importlib.util.spec_from_file_location("release_artifacts", TOOLS / "release_artifacts.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
status, trace = release.status, release.trace
SHA = "a" * 40
ENV = dict(GITHUB_REPOSITORY=status.REPO, GITHUB_REF="refs/heads/main", GITHUB_EVENT_NAME="workflow_dispatch",
           GITHUB_REPOSITORY_ID="22", GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="2", MODE="publish",
           GITHUB_WORKFLOW_REF=f"{status.REPO}/{status.WORKFLOW}@refs/heads/main",
           VERSION=status.VERSION, EXPECTED_SHA=SHA, GITHUB_SHA=SHA, GITHUB_WORKFLOW_SHA=SHA,
           GITHUB_ACTOR=status.OWNER, GITHUB_TRIGGERING_ACTOR=status.OWNER)
WORKFLOW = status.TEMPLATE.read_bytes()
RUNS = f"actions/workflows/10/runs?branch=main&event=workflow_dispatch&status=success&head_sha={SHA}&per_page=100"
JOBS = "actions/runs/41/attempts/1/jobs?per_page=100"


@pytest.fixture(autouse=True)
def registered_copy(tmp_path, monkeypatch):
    # Model the developer's web PR without touching the real workflow directory.
    target = tmp_path / status.WORKFLOW
    target.parent.mkdir(parents=True)
    target.write_bytes(WORKFLOW)
    monkeypatch.setattr(status, "REGISTERED", target)
    return target


def test_reviewed_template_matches_checkout_when_registered():
    target = status.ROOT / status.WORKFLOW
    if target.exists():
        assert not target.is_symlink() and target.read_bytes() == WORKFLOW
    assert WORKFLOW.startswith(b"name: WATCAD PyPI Release\n")


@pytest.mark.parametrize("missing", [True, False])
def test_template_cannot_replace_missing_or_modified_registration(github, registered_copy, missing):
    if missing:
        registered_copy.unlink()
    else:
        registered_copy.write_bytes(WORKFLOW + b"# unreviewed\n")
        github[f"contents/{status.WORKFLOW}?ref={SHA}"]["content"] = base64.b64encode(registered_copy.read_bytes())
    with pytest.raises(ValueError, match="publish.yml"):
        status.authorize(github.__getitem__, env=ENV)
    with pytest.raises(ValueError, match="publish.yml"):
        release.config(ENV)


@pytest.fixture
def github():
    owner = {"login": status.OWNER}
    return {
        "": dict(full_name=status.REPO, visibility="public", default_branch="main", id=22,
                 permissions=dict(admin=True)),
        "actions/permissions": dict(enabled=True),
        "git/ref/heads/main": dict(object=dict(sha=SHA)),
        f"collaborators/{status.OWNER}/permission": dict(permission="admin"),
        "environments/pypi": dict(id=11, name="pypi", can_admins_bypass=False,
            deployment_branch_policy=dict(protected_branches=False, custom_branch_policies=True),
            protection_rules=[dict(type="required_reviewers", prevent_self_review=False,
                                   reviewers=[dict(type="User", reviewer=owner)])]),
        "environments/pypi/deployment-branch-policies": dict(total_count=1,
            branch_policies=[dict(name="main", type="branch")]),
        "actions/workflows?per_page=100": dict(total_count=1, workflows=[
            dict(path=status.WORKFLOW, state="active", id=10)]),
        f"contents/{status.WORKFLOW}?ref={SHA}": dict(type="file", encoding="base64",
                                                      content=base64.b64encode(WORKFLOW)),
        "actions/runs/42": dict(workflow_id=10, head_sha=SHA, head_branch="main", event="workflow_dispatch",
                                head_repository=dict(id=22), run_attempt=2, actor=owner, triggering_actor=owner),
        RUNS: dict(workflow_runs=[dict(id=41, workflow_id=10, head_sha=SHA, head_branch="main",
                    event="workflow_dispatch", head_repository=dict(id=22), run_attempt=1, actor=owner,
                    triggering_actor=owner, conclusion="success", display_title=f"WATCAD check {status.VERSION} · {SHA}")]),
        JOBS: dict(jobs=[dict(name="rehearsal", conclusion="success", steps=[
                    dict(name="Verify deployment approval without requesting OIDC", conclusion="success")])]),
    }


@pytest.mark.parametrize("problem", ["missing", "wrong-sha", "skipped", "step", "publisher"])
def test_release_requires_successful_owner_rehearsal(github, problem):
    run = github[RUNS]["workflow_runs"][0]
    if problem == "missing":
        github[RUNS]["workflow_runs"] = []
    elif problem == "wrong-sha":
        run["head_sha"] = "f"*40
    elif problem == "skipped":
        github[JOBS]["jobs"][0]["conclusion"] = "skipped"
    elif problem == "step":
        github[JOBS]["jobs"][0]["steps"] = []
    else:
        run["triggering_actor"] = {"login": "other"}
    assert status.authorize(github.__getitem__, env=dict(ENV, MODE="check")) == 11
    with pytest.raises(ValueError, match="approve rehearsal"):
        status.authorize(github.__getitem__, env=ENV)


@pytest.mark.parametrize("response", [404, 503, "redirect", "version", "yanked", "ok"])
def test_pypi_checks_are_read_only_and_fail_closed(monkeypatch, response):
    def fetch(url, **kwargs):
        assert url == "https://pypi.org/pypi/watcad/json" and kwargs["context"].check_hostname
        if isinstance(response, int):
            raise HTTPError(url, response, "error", {}, None)
        version = "other" if response == "version" else status.VERSION
        data = dict(info=dict(name="watcad"), releases={version: [
            dict(filename="wheel", digests=dict(sha256="a"*64), yanked=response == "yanked")]})
        file = io.BytesIO(json.dumps(data).encode())
        file.url = url if response != "redirect" else url + "/other"
        return file

    monkeypatch.setattr(status, "urlopen", fetch)
    if response == 404:
        assert status.pypi_files() is None
    elif response == "ok":
        assert status.pypi_files() == {"wheel": "a"*64}
    else:
        with pytest.raises(ValueError):
            status.pypi_files()


def test_setup_distinguishes_pending_and_missing_workflow(github, capsys):
    assert status.authorize(github.__getitem__, env=ENV) == 11
    github["actions/workflows?per_page=100"] = dict(total_count=0, workflows=[])
    assert status.authorize(github.__getitem__, setup=True) is None
    assert "PENDING" in capsys.readouterr().out
    with pytest.raises(ValueError, match="Missing"):
        status.authorize(github.__getitem__)


@pytest.mark.parametrize("key", ["GITHUB_SHA", "GITHUB_TRIGGERING_ACTOR", "GITHUB_ACTOR", "GITHUB_WORKFLOW_REF",
                                 "GITHUB_REF", "EXPECTED_SHA", "VERSION", "MODE", "GITHUB_EVENT_NAME"])
def test_dispatch_is_bound_to_owner_sha_and_main(github, key):
    with pytest.raises(ValueError):
        status.authorize(github.__getitem__, env={**ENV, key: "wrong"})


@pytest.mark.parametrize("change", ["self", "bypass", "disabled", "team", "other", "tag", "patch", "actor"])
def test_fail_closed_when_policy_changes(github, change):
    config = github["environments/pypi"]
    rule = config["protection_rules"][0]
    if change == "self":
        rule["prevent_self_review"] = True
    elif change == "team":
        rule["reviewers"][0]["type"] = "Team"
    elif change == "other":
        rule["reviewers"].append(rule["reviewers"][0])
    elif change == "bypass":
        config["can_admins_bypass"] = True
    elif change == "tag":
        github["environments/pypi/deployment-branch-policies"]["branch_policies"][0]["type"] = "tag"
    elif change == "disabled":
        github["actions/workflows?per_page=100"]["workflows"][0]["state"] = "disabled_manually"
    elif change == "actor":
        github["actions/runs/42"]["triggering_actor"] = {"login": "other"}
    else:
        github[f"contents/{status.WORKFLOW}?ref={SHA}"]["content"] = b""
    with pytest.raises(ValueError):
        status.authorize(github.__getitem__, env=ENV)


def test_only_explicit_publish_job_gets_oidc():
    yaml = WORKFLOW.decode()
    assert re.findall(r"uses: (.*)", yaml)
    assert all(re.search(r"@[0-9a-f]{40}( |$)", action) for action in re.findall(r"uses: (.*)", yaml))
    header, jobs = yaml.split("\njobs:\n")
    assert "workflow_dispatch:" in header and "default: check" in header
    assert not re.search(r"^  (push|pull_request|schedule|workflow_run):", header, re.M)
    publishing = jobs.split("\n  publish:\n")[1].split("\n  published:")[0]
    for token in ("id-token: write", "pypa/gh-action-pypi-publish"):
        assert yaml.count(token) == 1 and token in publishing
    assert "environment: pypi" in publishing and "inputs.mode == 'publish'" in publishing
    assert "skip-existing: false" in publishing and "release_build" not in publishing
    assert "secrets." not in yaml and "persist-credentials: true" not in yaml


def test_review_and_recovery_bind_attempt_and_hash():
    common = release.config(ENV)
    approvals = [dict(state="approved", user=dict(login=status.OWNER), environments=[dict(name="pypi", id=11)],
                      comment=release.phrase(common, 1, "abc"))]
    status.require_approval(approvals, 11, "publish 42/1 abc")
    for phrase in ("publish 42/2 abc", "check 42/1 abc", "publish 42/1 xyz"):
        with pytest.raises(ValueError):
            status.require_approval(approvals, 11, phrase)
    hashes = {"one": "x", "two": "y"}
    assert release.pending(common, 1, "abc", hashes, None, [], 11) == ["one", "two"]
    assert release.pending(common, 2, "abc", hashes, {"one": "x"}, approvals, 11) == ["two"]
    for present, digest in [(hashes, "abc"), ({"one": "x"}, "xyz"), ({"one": "wrong"}, "abc")]:
        with pytest.raises(ValueError):
            release.pending(common, 2, digest, hashes, present, approvals, 11)


def quick_report():
    rows = [dict(id=key, status="FAIL" if key == "beam-global-p1-h10" else "PASS",
                 checks=dict(quality=True, equilibrium=True, moment=True), kernel=trace.KERNEL)
            for key in sorted(release.QUICK_CASES)]
    return dict(cases=rows, status="QUICK OK", acceptance="NOT RUN")


@pytest.mark.parametrize("problem", ["incomplete", "moment", "error", "acceptance"])
def test_quick_reports_coarse_misses_but_requires_all_calculations(problem):
    data = quick_report()
    assert release.quick_summary(data) == ["beam-global-p1-h10"]
    if problem == "incomplete":
        data["cases"].pop()
    elif problem == "moment":
        data["cases"][0]["checks"]["moment"] = False
    elif problem == "error":
        data["cases"][0]["status"] = "ERROR"
    else:
        data["acceptance"] = "PASS"
    with pytest.raises(ValueError, match="Incomplete structural"):
        release.quick_summary(data)


class Evidence:
    def __init__(self, mode="publish"):
        self.common = release.config(dict(ENV, MODE=mode))
        self.jobs, self.items, self.archives = [], [], {}
        self.created = {}
        self.edited = {}
        self.refs = []
        self.approvals = []
        for stage in release.STAGES:
            parents = self.refs.copy()
            for host in release.HOSTS:
                self.add(stage, host, parents)

    def get(self, path):
        if path == "actions/runs/42/approvals":
            return self.approvals
        if "/jobs?" in path:
            return dict(total_count=len(self.jobs), jobs=self.jobs)
        assert "/artifacts?" in path
        return dict(total_count=len(self.items), artifacts=self.items)

    def archive(self, item):
        return self.archives[item["id"]].copy()

    def add(self, stage, host, parents):
        peer = next(h for h in release.HOSTS if h != host)
        origin = peer if stage == "edit" else host
        job_id = 1 + len(self.items)
        retry = stage == "check" and host == "macos"
        job = dict(id=job_id, run_attempt=2 if retry else 1, run_id=42, head_sha=SHA,
                   name=f"{stage} ({host})", status="completed", conclusion="success", runner_id=8,
                   runner_name="runner", started_at="a", completed_at="b",
                   steps=[dict(name=s, conclusion="success") for s in
                          release.STEPS | {"Build and audit native wheel"}])
        self.jobs.append(job)
        if not retry:
            self.jobs.append(dict(job, id=job_id + 100, run_attempt=2))
        item = dict(id=job_id, name=release.name(self.common, stage, host, job), digest="sha256:" + str(job_id)*64,
                    expired=False, workflow_run=dict(id=42, head_sha=SHA, head_branch="main",
                                                     repository_id=22, head_repository_id=22))
        self.items.append(item)
        report = dict(stage=stage, origin=origin, platform=host, kernel_commit=trace.KERNEL,
                      checks=["product", "simulation", "python", "markdown"])
        files = {}
        if stage == "check":
            report.update(count=4, passed=[dict(origin=host, editor=peer, model=m) for m in trace.MODELS],
                          documents=self.edited[host])
        else:
            files = {key: (stage + host + key).encode() for key in release.DOCUMENTS}
            docs = dict(product=origin, simulation=origin, sha256={k: trace.sha256(v) for k, v in files.items()})
            report.update(models={}, documents=docs)
            if stage == "create":
                files["quick.json"] = json.dumps(quick_report()).encode()
            for model in trace.MODELS:
                value = (stage + host + model).encode()
                files[f"{origin} {model} 試験.watPart"] = value
                row = dict(document_id=model, model_revision=stage, save_revision=stage,
                           definition=stage, sha256=trace.sha256(value))
                if stage == "create":
                    self.created[host, model] = row
                    files[release.wheel_name(host)] = host.encode()
                else:
                    row = dict(before=self.created[peer, model], after=row)
                    self.edited[origin] = docs
                report["models"][model] = row
        files["smoke.json"] = json.dumps(report).encode()
        manifest = trace.context(self.common, stage, host, job, "3.12.7", parents)
        manifest["files"] = release.files_for(files, stage, host)
        files["manifest.json"] = json.dumps(manifest).encode()
        self.archives[job_id] = files
        self.refs.append(dict(stage=stage, platform=host, run_attempt=job["run_attempt"], job_id=job_id,
                              artifact_id=item["id"], digest=item["digest"]))


def test_reuse_only_the_reviewed_wheels_and_eight_routes():
    api = Evidence()
    refs, wheels = release.resolve(api, api.common, 2, "gate")
    assert refs == api.refs and {r["run_attempt"] for r in refs} == {1, 2}
    assert wheels == {release.wheel_name(h): h.encode() for h in release.HOSTS}
    assert release.fingerprint(api.common, refs, {}) != release.fingerprint(api.common, refs[:-1], {})


@pytest.mark.parametrize("case", ["check", "publish", "partial", "bad-comment", "bad-digest"])
def test_gate_only_stages_authorized_bytes(github, monkeypatch, tmp_path, case):
    mode = "check" if case == "check" else "publish"
    api = Evidence(mode)
    for key, value in dict(ENV, MODE=mode, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
                           GITHUB_OUTPUT=str(tmp_path / "output")).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(status, "get", github.__getitem__)
    monkeypatch.setattr(release, "GitHub", lambda token: api)
    monkeypatch.setattr(release, "ROOT", tmp_path)
    expected = {release.wheel_name(h): h.encode() for h in release.HOSTS}
    hashes = {name: trace.sha256(data) for name, data in expected.items()}
    digest = release.fingerprint(api.common, api.refs, hashes)
    prior = dict(user=dict(login=status.OWNER), state="approved", environments=[dict(id=11, name="pypi")],
                 comment=release.phrase(api.common, 1, digest))
    api.approvals.append(prior)
    existing = None
    if case == "partial":
        key = release.wheel_name("linux")
        existing = {key: hashes[key]}
        del expected[key]
    monkeypatch.setattr(status, "pypi_files", lambda: existing)
    monkeypatch.setenv("GH_TOKEN", "mock")
    release.gate(api.common, 2, "review")
    comment = release.phrase(api.common, 2, digest)
    assert comment in (tmp_path / "summary").read_text()
    assert (tmp_path / "summary").read_text().count("Accuracy targets missed: beam-global-p1-h10") == 2
    assert (tmp_path / "output").read_text().strip() == f"digest={digest}"
    dist = tmp_path / "dist"
    assert not dist.exists()
    monkeypatch.setenv("GH_TOKEN", "mock")
    monkeypatch.setenv("REVIEWED_DIGEST", "wrong" if case == "bad-digest" else digest)
    if case != "bad-comment":
        api.approvals.append(dict(prior, comment=comment))
    if case.startswith("bad-"):
        with pytest.raises(ValueError):
            release.gate(api.common, 2, mode)
        assert not dist.exists()
    else:
        release.gate(api.common, 2, mode)
        if mode == "check":
            assert not dist.exists()
        else:
            assert {p.name: p.read_bytes() for p in dist.iterdir()} == expected


@pytest.mark.parametrize("failure", ["stale", "corrupt", "failed", "missing", "expired", "fork", "dup", "run",
                                     "mode", "route", "step", "sha", "host", "smoke"])
def test_bad_evidence_cannot_enter_publish_job(failure):
    api = Evidence()
    if failure == "stale":
        api.items[0]["digest"] = "sha256:" + "0" * 64
    elif failure == "corrupt":
        api.archives[1][release.wheel_name("linux")] = b"wrong"
    elif failure == "failed":
        api.jobs[0]["conclusion"] = "failure"
    elif failure == "missing":
        api.items.pop()
    elif failure == "expired":
        api.items[2]["expired"] = True
    elif failure == "fork":
        api.items[1]["workflow_run"]["head_repository_id"] = 100
    elif failure == "dup":
        api.items.append(dict(api.items[0], id=908))
    elif failure == "run":
        api.items[2]["workflow_run"]["id"] = 12
    elif failure == "mode":
        api.common["mode"] = "check"
    elif failure == "route":
        report = json.loads(api.archives[6]["smoke.json"])
        report["passed"].pop()
        api.archives[6]["smoke.json"] = json.dumps(report).encode()
    elif failure == "step":
        api.jobs[-1]["steps"] = []
    elif failure == "sha":
        api.common["sha"] = "b"*40
    elif failure == "host":
        api.archives[1][release.wheel_name("macos")] = b"other"
    else:
        del api.archives[1]["Bolt.watPart"]
    with pytest.raises(ValueError):
        release.resolve(api, api.common, 2, "gate")
