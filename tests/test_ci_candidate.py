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
    info = dict(sha="a" * 40, kernel_commit=build.KERNEL, run_id="123-1", platform="macos")
    routes = [dict(origin="macos", editor=editor, model=model)
              for editor in ("windows", "linux") for model in ("plate", "fillet", "boolean", "pattern")]
    report = dict(info, stage="check", platforms=["linux", "macos", "windows"], count=8, passed=routes)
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
    digests = (directory / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert digests == [f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}"
                       for name in sorted(expected)]


@pytest.mark.parametrize("field", ["platform", "platforms", "stage", "sha", "kernel_commit", "run_id",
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
