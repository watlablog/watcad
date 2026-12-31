"""Exercise the artifact protocol without claiming a different OS ran locally."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/compatibility.py"
spec = importlib.util.spec_from_file_location("compatibility", SCRIPT)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

PLATFORMS = ["macos", "windows", "linux"]
SHA = "1" * 40
RUN_ID = "115"


def test_plate_reopens_and_keeps_identity_through_edit_and_return(tmp_path, monkeypatch):
    monkeypatch.setattr(ci, "TOPOLOGY", {"plate": ci.TOPOLOGY["plate"]})
    stand_in = tmp_path / "source"
    stand_in.mkdir()
    edited = tmp_path / "peer"
    edited.mkdir()
    files = ci.create(stand_in, "macos")
    revision = ci.edit(stand_in, edited, "macos", files)
    ci.check(edited, "macos", revision)
    path = ci.part_path(edited, "macos", "plate")
    path.write_bytes(path.read_bytes() + b"corrupted")
    with pytest.raises(ValueError, match="Corrupt transfer"):
        ci.check(edited, "macos", revision)


@pytest.mark.parametrize("partial", [False, True])
def test_full_matrix_routes_all_models_once(tmp_path, monkeypatch, partial):
    def fake_create(output, origin):
        return {key: {"origin": origin} for key in ci.TOPOLOGY}

    def fake_edit(folder, output, origin, files):
        assert folder.name == origin
        assert files == fake_create(None, origin)
        return {key: dict(row, editor=output.name) for key, row in files.items()}

    visits = set()

    def fake_check(folder, origin, files):
        for model, identities in files.items():
            assert identities == {"origin": origin, "editor": folder.name}
            visits.add((origin, folder.name, model))

    monkeypatch.setattr(ci, "create", fake_create)
    monkeypatch.setattr(ci, "edit", fake_edit)
    monkeypatch.setattr(ci, "check", fake_check)
    previous = None
    for stage in ("create", "edit", "check"):
        for host in PLATFORMS:
            from_job = dict(schema_version=2, repository="watlablog/watcad", repository_id=15,
                            workflow=".github/workflows/build.yml", workflow_id=17, workflow_blob="e"*40,
                            mode="verify", verified=None, run_id=RUN_ID, sha=SHA, kernel_patches={"p": "0"*64},
                            platforms=sorted(PLATFORMS), kernel_commit=ci._watcad_native.kernel_commit,
                            platform=host, stage=stage, python="3.12.10", abi="cp312", job_id=PLATFORMS.index(host)+1,
                            run_attempt=2 if stage == "check" and host == "macos" else 1,
                            inputs=[] if not previous else [
                                dict(stage=previous.name, platform=p, run_attempt=1, job_id=i+1)
                                for i, p in enumerate(PLATFORMS)])
            ci.run(stage, host, PLATFORMS, SHA, RUN_ID, previous, tmp_path / stage / host,
                   from_job if partial else None)
        previous = tmp_path / stage
    assert len(visits) == 24
    for host in PLATFORMS:
        summary = json.loads((previous / host / "compatibility-summary.json").read_text())
        if partial:
            assert summary["run_attempt"] == (2 if host == "macos" else 1)
            assert summary["run_id"] == RUN_ID and len(summary["inputs"]) == 3
        assert summary["count"] == len(summary["passed"]) == 8
        assert {(row["origin"], row["editor"], row["model"]) for row in summary["passed"]} == {
            (host, editor, model) for editor in PLATFORMS if editor != host for model in ci.TOPOLOGY}


@pytest.mark.parametrize("problem", ["sha", "run_id", "kernel_commit", "stage", "platform",
                                     "partial", "missing", "model"])
def test_reject_wrong_or_incomplete_matrix_before_loading(tmp_path, problem):
    common = {"sha": SHA, "run_id": RUN_ID, "platforms": sorted(PLATFORMS), "kernel_commit": "2" * 40}
    for host in PLATFORMS:
        manifest = dict(common, stage="edit", platform=host, models={
            peer: {model: {} for model in ci.TOPOLOGY} for peer in PLATFORMS if host != peer})
        if host == "windows":
            if problem == "missing":
                continue
            if problem == "model":
                del manifest["models"]["macos"]["fillet"]
            elif problem == "partial":
                del manifest["models"]["linux"]
            else:
                manifest[problem] = "linux"
        (tmp_path / host).mkdir()
        (tmp_path / host / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        ci.manifests(tmp_path, "edit", common)
