"""Candidate assembly checks run without GitHub or a real publication."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_build", ROOT / "tools/ci/build.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.fixture
def candidate(tmp_path):
    wheel = tmp_path / "trial.whl"
    wheel.write_bytes(b"wheel")
    common = dict(schema_version=2, repository="watlablog/watcad", repository_id=17,
                  workflow=".github/workflows/build.yml", workflow_id=2, workflow_blob="b"*40,
                  mode="candidate", verified={"run_id": "120", "run_attempt": 2},
                  sha="a"*40, kernel_commit=build.KERNEL, kernel_patches={"FilletSpan.cmake": "3"*64},
                  run_id="123", platform="macos", architecture="arm64", python="3.12.10", abi="cp312",
                  platforms=["linux", "macos", "windows"])
    inputs = [dict(stage="check", platform=host, run_attempt=1 if host == "macos" else 2, job_id=i,
                   artifact_id=800+i, digest="sha256:" + str(i)*64) for i, host in enumerate(common["platforms"], 1)]
    info = dict(common, stage="candidate", run_attempt=2, job_id=5, inputs=inputs)
    routes = [dict(origin="macos", editor=editor, model=model)
              for editor in ("windows", "linux") for model in ("plate", "fillet", "boolean", "pattern")]
    report = dict(common, stage="check", run_attempt=1, job_id=2, count=8, passed=routes)
    (tmp_path / "input").mkdir()
    (tmp_path / "private.log").write_text("not included")
    return wheel, info, report


def package(wheel, info, report):
    path = wheel.parent / "input/compatibility-summary.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    build.package_candidate(wheel.parent, wheel, info, {"passed": 123})


def test_allowlisted_files_and_digests(candidate):
    package(*candidate)
    directory = candidate[0].parent / "candidate"
    expected = {"trial.whl", "THIRD_PARTY_NOTICES.md", "EXPERIMENTAL.txt", "test-summary.json",
                "build-info.json", "compatibility-summary.json"}
    assert {p.name for p in directory.iterdir()} == expected | {"SHA256SUMS"}
    assert (directory / "compatibility-summary.json").read_bytes() == (
        directory.parent / "input/compatibility-summary.json").read_bytes()
    digests = (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert digests == [f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}"
                       for name in sorted(expected)]


@pytest.mark.parametrize("field", ["platform", "platforms", "stage", "sha", "kernel_commit", "run_id",
                                   "run_attempt", "job_id", "architecture", "abi", "kernel_patches",
                                   "count", "duplicate", "missing", "extra"])
def test_candidate_rejects_mismatched_or_incomplete_routes(candidate, field):
    wheel, info, report = candidate
    if field == "duplicate":
        report["passed"][0] = report["passed"][1]
    elif field == "missing":
        report["passed"].pop()
    elif field == "extra":
        report["passed"].append(report["passed"][0])
    else:
        report[field] = "unexpected"
    with pytest.raises(RuntimeError, match="Incomplete round trip report for this candidate"):
        package(wheel, info, report)
    assert not (wheel.parent / "candidate").exists()


def test_candidate_requires_all_producers(candidate):
    wheel, info, report = candidate
    info["inputs"].pop()
    with pytest.raises(RuntimeError, match="Incomplete round trip"):
        package(wheel, info, report)
