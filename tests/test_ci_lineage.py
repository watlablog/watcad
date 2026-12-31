"""Replay Actions' copied job rows and immutable uploads without GitHub or wheels."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/lineage.py"
spec = importlib.util.spec_from_file_location("lineage", SCRIPT)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

ENV = dict(GITHUB_REPOSITORY=ci.REPO, GITHUB_REF="refs/heads/" + ci.BRANCH,
           GITHUB_WORKFLOW_REF=f"{ci.REPO}/{ci.WORKFLOW}@refs/heads/{ci.BRANCH}",
           GITHUB_SHA="a" * 40, WORKFLOW_BLOB="b" * 40, GITHUB_REPOSITORY_ID="5",
           GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1", WORKFLOW_ID="10",
           MODE="candidate", PLATFORMS="macos,linux,windows", VERIFIED="101", VERIFIED_ATTEMPT="2")
MODELS = ("plate", "boolean", "fillet", "pattern")
SUMMARY = "compatibility-summary.json"
MANIFEST = "manifest.json"


def encoded(data):
    return json.dumps(data).encode()


def trial_files(info, summary):
    tests = dict(stage="candidate", wheel="watcad.whl", passed=20, narrow_passed=4,
                 smoke=dict(plate_holes=[0, 1, 4], parts=["a", "b", "c"]))
    files = {"watcad.whl": b"wheel", "build-info.json": encoded(dict(info, system="test")),
             "test-summary.json": encoded(tests), SUMMARY: summary,
             "EXPERIMENTAL.txt": b"trial", "THIRD_PARTY_NOTICES.md": b"notices"}
    files["SHA256SUMS"] = "".join(
        f"{ci.sha256(files[name])}  {name}\n" for name in sorted(files)).encode()
    return files


class Run:
    """The job listing duplicates inherited jobs with fresh IDs but unchanged execution times."""

    def __init__(self, mode="candidate"):
        self.common = ci.configuration(dict(ENV, MODE=mode) if mode == "candidate"
                                       else dict(ENV, MODE=mode, VERIFIED="", VERIFIED_ATTEMPT=""))
        self.jobs, self.artifacts, self.files = [], [], {}
        self.active, self.refs = {}, {}
        self.attempt = 0

    def get(self, path):
        field = {"actions/runs/123/jobs?filter=all&per_page=100&page=1": "jobs",
                 "actions/runs/123/artifacts?per_page=100&page=1": "artifacts"}[path]
        items = getattr(self, field)
        return {field: items[::-1], "total_count": len(items)}

    def archive(self, item):
        return self.files[item["id"]]

    def output(self, stage, host):
        return self.files[self.refs[stage, host]["artifact_id"]]

    def gate(self):
        return ci.resolve(self, self.common, self.attempt, "gate")

    def attempt_from(self, start="create", target=None, *, stop_after=None):
        self.attempt += 1
        for stage in ci.STAGES:
            earlier = ci.STAGES.index(stage) < ci.STAGES.index(start)
            for host in self.common["platforms"]:
                job_id = 100 + len(self.jobs)
                if earlier or (stage == start and target and host != target):
                    job = dict(self.active[stage, host], id=job_id, run_attempt=self.attempt)
                    self.jobs.append(job)
                else:
                    job = self.execute(stage, host, job_id)
                self.active[stage, host] = job
            if stage == stop_after or (stage == "check" and self.common["mode"] == "verify"):
                return

    def execute(self, stage, host, job_id):
        job = dict(name=f"{stage} ({host})", run_id=123, run_attempt=self.attempt, id=job_id,
                   head_sha=ENV["GITHUB_SHA"], runner_id=job_id, runner_name=f"Runner {job_id}",
                   status="in_progress", started_at=f"start-{job_id}", completed_at=None)
        self.jobs.append(job)
        info, name, inputs, _ = ci.resolve(self, self.common, self.attempt, stage, host, python="3.12.10")
        previous = ci.STAGES[ci.STAGES.index(stage) - 1]
        hosts = self.common["platforms"]
        expected = [] if stage == "create" else [self.refs[previous, h] for h in hosts]
        assert info["inputs"] == expected and info["job_id"] == job_id
        assert info["run_attempt"] == self.attempt and info["run_id"] == "123"
        assert not any(item["name"] == name for item in self.artifacts)
        if stage == "candidate":
            assert inputs == {host: self.output("check", host)}
            files = trial_files(info, inputs[host][SUMMARY])
            steps = [ci.TRIAL, ci.RECHECK]
        else:
            assert inputs == ({} if stage == "create" else {h: self.output(previous, h) for h in hosts})
            files = self.exchange(info, host, stage, inputs)
            steps = [ci.UPLOAD]
        job.update(status="completed", conclusion="success", completed_at=f"end-{job_id}",
                   steps=[dict(name=s, conclusion="success") for s in [ci.AUTH, ci.FETCH, ci.BUILD, *steps]])
        item = dict(name=name, id=job_id + 900, expired=False, digest="sha256:" + ci.sha256(name.encode()),
                    workflow_run=dict(id=123, head_sha=job["head_sha"], head_branch=ci.BRANCH,
                                      repository_id=5, head_repository_id=5))
        self.artifacts.append(item)
        self.files[item["id"]] = files
        self.refs[stage, host] = dict(stage=stage, platform=host, run_attempt=self.attempt,
                                      job_id=job_id, artifact_id=item["id"], digest=item["digest"])
        return job

    @staticmethod
    def exchange(info, host, stage, inputs):
        peers = sorted(set(info["platforms"]) - {host})
        if stage == "check":
            routes = [dict(origin=host, editor=peer, model=m) for peer in peers for m in MODELS]
            return {SUMMARY: encoded(dict(info, count=len(routes), passed=routes))}
        files, models = {}, {}
        for origin in peers if stage == "edit" else [host]:
            models[origin] = {}
            for model in MODELS:
                name = f"{origin} {model} 試験.watPart"
                revision = str(info["job_id"])
                files[name] = (name + revision).encode()
                record = dict(document_id=name, model_revision=revision, save_revision=revision,
                              definition=revision, sha256=ci.sha256(files[name]))
                if stage == "edit":
                    before = json.loads(inputs[origin][MANIFEST])["models"][origin][model]
                    record = dict(before=before, after=record)
                models[origin][model] = record
        files[MANIFEST] = encoded(dict(info, models=models))
        return files


@pytest.fixture
def run():
    result = Run()
    result.attempt_from()
    assert result.gate() == list(result.refs.values())
    return result


@pytest.mark.parametrize("start", ci.STAGES)
def test_partial_job_rerun_keeps_only_effective_successes(run, start):
    old = run.refs.copy()
    run.attempt_from(start, "macos")
    assert run.gate() == list(run.refs.values())
    for (level, host), ref in run.refs.items():
        rebuilt = ci.STAGES.index(level) > ci.STAGES.index(start) or (level, host) == (start, "macos")
        assert ref["run_attempt"] == (2 if rebuilt else 1)
        assert (ref != old[level, host]) == rebuilt
        if not rebuilt:
            assert run.active[level, host]["id"] != ref["job_id"]


def test_abandoned_macos_then_candidate_with_mixed_check_attempts():
    run = Run()
    run.attempt_from(stop_after="check")
    run.active["check", "macos"].update(conclusion="cancelled", steps=[], runner_id=0, runner_name="")
    run.artifacts[:] = [a for a in run.artifacts if a["id"] != run.refs["check", "macos"]["artifact_id"]]
    run.attempt_from("check", "macos")
    checks = [ref for ref in run.gate() if ref["stage"] == "check"]
    assert [(r["platform"], r["run_attempt"]) for r in checks] == [("linux", 1), ("macos", 2), ("windows", 1)]
    assert sum(json.loads(run.output("check", h)[SUMMARY])["count"] for h in ci.MACHINES) == 24
    for h in ci.MACHINES:
        assert json.loads(run.output("candidate", h)["build-info.json"])["inputs"] == checks
    run.attempt_from("candidate", "windows")
    assert [ref for ref in run.gate() if ref["stage"] == "check"] == checks


def test_verify_gate_needs_no_trial_upload():
    run = Run(mode="verify")
    run.attempt_from()
    assert len(run.gate()) == 9
    run.attempt_from("check", "macos")
    assert run.gate() == list(run.refs.values())


@pytest.mark.parametrize("field", [
    "run_id", "run_attempt", "job_id", "sha", "kernel_commit", "kernel_patches", "platforms",
    "platform", "architecture", "abi", "python", "workflow", "workflow_id", "workflow_blob",
    "repository", "repository_id", "schema_version", "mode", "verified", "stage", "inputs",
])
def test_foreign_or_tampered_manifest_refused(run, field):
    files = run.output("edit", "linux")
    files[MANIFEST] = encoded(json.loads(files[MANIFEST]) | {field: "wrong"})
    with pytest.raises(ValueError, match=r"Rerun edit \(linux\)"):
        run.gate()


@pytest.mark.parametrize("stage,downstream", [("create", "edit"), ("edit", "check"), ("check", "candidate")])
def test_stale_downstream_refused_when_upstream_replaced(run, stage, downstream):
    # Inherit all jobs except the target, even those that should have been rerun.
    run.attempt_from(stage, "macos", stop_after=stage)
    for (level, host), job in run.active.items():
        if job["run_attempt"] == 1:
            run.jobs.append(dict(job, run_attempt=2, id=len(run.jobs) + 100))
    with pytest.raises(ValueError, match=f"Rerun {downstream} .*stale"):
        run.gate()


@pytest.mark.parametrize("bad", ["missing", "duplicate", "expired", "other_run", "other_sha", "corrupt",
                                 "failure", "cancelled", "skipped", "incomplete", "ambiguous_job"])
def test_refuse_bad_effective_upload_even_when_old_one_is_valid(run, bad):
    run.attempt_from("create", "macos")
    artifact = next(a for a in run.artifacts if a["id"] == run.refs["create", "macos"]["artifact_id"])
    job = run.active["create", "macos"]
    if bad == "missing":
        run.artifacts.remove(artifact)
    elif bad == "duplicate":
        run.artifacts.append(dict(artifact, id=9999))
    elif bad == "expired":
        artifact["expired"] = True
    elif bad == "other_run":
        artifact["workflow_run"]["id"] = 101
    elif bad == "other_sha":
        artifact["workflow_run"]["head_sha"] = "0" * 40
    elif bad == "corrupt":
        run.output("create", "macos")["macos plate 試験.watPart"] = b"changed"
    elif bad == "incomplete":
        job["steps"].pop()
    elif bad == "ambiguous_job":
        run.jobs.append(dict(job, id=7777))
    else:
        job["conclusion"] = bad
    with pytest.raises(ValueError, match=r"Rerun create \(macos\)"):
        run.gate()


def test_earlier_original_job_must_also_have_passed(run):
    original = run.active["create", "macos"]
    run.attempt_from("check", "macos")
    original["conclusion"] = "failure"
    with pytest.raises(ValueError, match="producer"):
        run.gate()


def test_never_prefer_newer_upload_named_after_inherited_job(run):
    run.attempt_from("check", "macos")
    copy = run.active["edit", "macos"]
    newer_name = ci.artifact_name(run.common, "edit", "macos", copy)
    run.artifacts.append(dict(run.artifacts[0], id=9999, name=newer_name))
    assert run.gate() == list(run.refs.values())


@pytest.mark.parametrize("field,value", [("VERIFIED", "123"), ("VERIFIED_ATTEMPT", "0"),
                                         ("PLATFORMS", "macos,linux"), ("WORKFLOW_BLOB", "other")])
def test_candidate_requires_separate_approval_and_full_scope(field, value):
    with pytest.raises(ValueError):
        ci.configuration(ENV | {field: value})


def test_reject_missing_admin_recheck_before_upload(run):
    steps = run.active["candidate", "windows"]["steps"]
    next(s for s in steps if s["name"] == ci.RECHECK)["conclusion"] = "skipped"
    with pytest.raises(ValueError, match=r"Rerun candidate \(windows\)"):
        run.gate()


@pytest.mark.parametrize("stage", ["check", "candidate"])
def test_missing_route_or_inconsistent_trial_refused(run, stage):
    files = run.output(stage, "windows")
    report = json.loads(files[SUMMARY])
    report["passed"][0] = report["passed"][1]
    files[SUMMARY] = encoded(report)
    with pytest.raises(ValueError, match=f"Rerun {stage} "):
        run.gate()


def test_workflow_preparation_writes_only_verified_inputs(tmp_path, monkeypatch):
    """Exercise the isolated build handoff with the same data as the workflow."""
    import sys
    from types import SimpleNamespace

    run = Run(mode="verify")
    run.attempt_from(stop_after="edit")
    run.jobs.append(dict(name="check (macos)", run_id=123, run_attempt=1, id=888,
                         head_sha=ENV["GITHUB_SHA"], runner_id=11, status="in_progress"))
    env = dict(ENV, MODE="verify", VERIFIED="", VERIFIED_ATTEMPT="", GITHUB_JOB="check",
               RUNNER_TEMP=str(tmp_path), GITHUB_OUTPUT=str(tmp_path / "output"),
               GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), GH_TOKEN="mock-token")
    monkeypatch.setattr(ci.os, "environ", env)
    monkeypatch.setattr(ci.platform, "python_version", lambda: "3.12.10")
    monkeypatch.setattr(sys, "argv", ["lineage.py", "--host", "macos"])
    monkeypatch.setattr(sys, "path", sys.path[:])
    monkeypatch.setitem(sys.modules, "artifact_io", SimpleNamespace(GitHub=lambda token: run))
    ci.main()
    assert "GH_TOKEN" not in env
    assert (tmp_path / "output").read_text().strip() == "artifact_name=check-macos-123-a1-j888"
    context = json.loads((tmp_path / "watcad-context.json").read_bytes())
    assert context["job_id"] == 888 and context["run_id"] == "123"
    for peer in run.common["platforms"]:
        files = tmp_path / "watcad/input" / peer
        assert {p.name: p.read_bytes() for p in files.iterdir()} == run.output("edit", peer)
        ref = run.refs["edit", peer]
        assert ref in context["inputs"]
        assert ref["digest"] in (tmp_path / "summary").read_text()


def test_pagination_and_incomplete_metadata():
    rows = [{"id": i} for i in range(101)]

    class Paged:
        @staticmethod
        def get(path):
            assert "filter=all&per_page=100&page=" in path
            page = int(path.split("=")[-1])
            return {"jobs": rows[100*(page-1):100*page], "total_count": 101}

    assert ci.pages(Paged(), "jobs?filter=all", "jobs") == rows
    rows[100] = rows[0]
    with pytest.raises(ValueError, match="Duplicate"):
        ci.pages(Paged(), "jobs?filter=all", "jobs")
    rows.pop()
    with pytest.raises(ValueError, match="Incomplete"):
        ci.pages(Paged(), "jobs?filter=all", "jobs")
