"""Local protocol checks. Only the actual release jobs establish cross-OS compatibility."""

import importlib.util
import json
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/release_smoke.py"
spec = importlib.util.spec_from_file_location("release_smoke", SCRIPT)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def test_solved_beam_and_assembly_survive_edit_and_return(tmp_path, monkeypatch):
    # Use one real Part here. Every release job uses the full frozen topology set.
    monkeypatch.setattr(smoke.parts, "TOPOLOGY", {"plate": smoke.parts.TOPOLOGY["plate"]})
    created, edited, checked = (tmp_path / stage for stage in ("create", "edit", "check"))
    smoke.run("create", "macos", created)
    before = json.loads((created / "smoke.json").read_text(encoding="utf-8"))
    assert before["checks"] == ["product", "simulation", "python", "markdown"]

    # Imported documents must be read purely as data, even during re-save.
    monkeypatch.setattr(smoke, "run_example", lambda *_: pytest.fail("Executed a peer script"))
    smoke.run("edit", "linux", edited, created)
    smoke.run("check", "macos", checked, edited)
    result = json.loads((checked / "smoke.json").read_text(encoding="utf-8"))
    assert result["passed"] == [dict(origin="macos", editor="linux", model="plate")]
    assert result["count"] == 1
    for key in ("product", "simulation"):
        assert before["documents"][key] == result["documents"][key]
    for name in (smoke.PRODUCT, smoke.SIM):
        assert before["documents"]["sha256"][name] != result["documents"]["sha256"][name]
    assert smoke.documents(created, "macos", edited=False) == before["documents"]

    with pytest.raises(ValueError, match="peer"):
        smoke.run("check", "linux", tmp_path / "wrong-os", edited)
    with pytest.raises(ValueError, match="peer"):
        smoke.run("check", "macos", tmp_path / "wrong-stage", created)
    summary = edited / "smoke.json"
    original = summary.read_bytes()
    forged = json.loads(original)
    forged["documents"]["simulation"]["retained_sha256"] = "0" * 64
    summary.write_text(json.dumps(forged), encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected peer documents"):
        smoke.run("check", "macos", tmp_path / "wrong-results", edited)
    summary.write_bytes(original)
    (edited / smoke.SIM).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Corrupt peer documents"):
        smoke.run("check", "macos", tmp_path / "tampered", edited)
    (edited / smoke.BEAM).unlink()
    with pytest.raises(ValueError, match="Missing input"):
        smoke.run("check", "macos", tmp_path / "missing", edited)


def test_both_directions_require_four_distinct_part_checks(tmp_path, monkeypatch):
    assert set(smoke.parts.TOPOLOGY) == {"plate", "fillet", "boolean", "pattern"}
    visited = []

    def check(folder, origin, files):
        assert folder.name == smoke.PEER[origin]
        assert set(files) == set(smoke.parts.TOPOLOGY)
        visited.extend((origin, folder.name, name) for name in files)

    monkeypatch.setattr(smoke.parts, "check", check)
    monkeypatch.setattr(smoke, "previous", lambda *_: {"models": smoke.parts.TOPOLOGY, "documents": {}})
    passed = []
    for host, peer in (("macos", "linux"), ("linux", "macos")):
        out = tmp_path / "check" / host
        smoke.run("check", host, out, tmp_path / "edit" / peer)
        report = json.loads((out / "smoke.json").read_text(encoding="utf-8"))
        assert report["count"] == 4 and report["origin"] == report["platform"] == host
        passed.extend((row["origin"], row["editor"], row["model"]) for row in report["passed"])
    assert visited == passed and len(set(passed)) == 8


def test_only_the_reviewed_example_is_executable(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(smoke.subprocess, "run", lambda *_: pytest.fail("Unexpected execution"))
    with pytest.raises(ValueError, match="Unexpected Python sample"):
        smoke.run_example(None, SimpleNamespace(source="print('document')"))


def test_refuse_to_overwrite_input_or_mix_stages(tmp_path):
    (tmp_path / "example").write_text("existing data")
    with pytest.raises(ValueError, match="empty output"):
        smoke.run("create", "macos", tmp_path)
    with pytest.raises(ValueError, match="peer input"):
        smoke.run("create", "macos", tmp_path / "output", tmp_path)
    assert (tmp_path / "example").read_text() == "existing data"
