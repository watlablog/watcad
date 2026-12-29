"""Data-only tests for code provenance and file locations."""

from pathlib import Path

import pytest

from watcad.pyscript.environment import WorkingFolder, read_script
from watcad.pyscript.security import MAX_SOURCE_BYTES, RunPolicy


def test_trust_is_local_and_applies_only_to_handwritten_buffers():
    policy = RunPolicy()
    assert policy.needs_confirmation
    policy.explained = True
    assert not policy.needs_confirmation
    policy.mark_external()
    assert policy.needs_confirmation
    policy.new_buffer(imported=True)
    assert policy.needs_confirmation
    policy.new_buffer()
    assert not policy.needs_confirmation and RunPolicy().needs_confirmation


def test_import_is_inert_and_rejects_non_python_and_binary_files(tmp_path):
    script = tmp_path / "部品.py"
    script.write_text("raise AssertionError('not run')", encoding="utf-8-sig")
    assert read_script(script) == "raise AssertionError('not run')"
    for data in (b"\xff", b"code\0", b"x" * (MAX_SOURCE_BYTES + 1)):
        script.write_bytes(data)
        with pytest.raises(ValueError):
            read_script(script)
    product = tmp_path / "Assembly.watProduct"
    product.write_text("pass")
    with pytest.raises(ValueError):
        read_script(product)


def test_auto_manual_and_export_of_temporary_results(tmp_path):
    folders = WorkingFolder()
    original = Path.cwd()
    try:
        assert folders.current(None) == folders.temporary
        assert not folders.has_outputs()
        for name in ("Design.watPart", "Assembly.watProduct", "Case.watSim"):
            assert folders.current(tmp_path / name) == tmp_path
        folders.manual = tmp_path / "override"
        assert folders.current(None) == folders.current(tmp_path / "Case.watSim") == folders.manual
        out = folders.temporary / "case" / "result.csv"
        out.parent.mkdir()
        out.write_text("1,2,3")
        assert folders.has_outputs()
        for target in (folders.temporary, out.parent):
            with pytest.raises(ValueError, match="outside"):
                folders.copy_outputs(target)
        alias = tmp_path / "alias"
        alias.symlink_to(out.parent)
        with pytest.raises(ValueError, match="outside"):
            folders.copy_outputs(alias)
        saved = folders.copy_outputs(tmp_path)
        assert folders.copy_outputs(tmp_path) != saved
        (out.parent / "bad").symlink_to(tmp_path)
        with pytest.raises(ValueError, match="regular"):
            folders.copy_outputs(tmp_path)
    finally:
        folders.cleanup()
    assert not folders.temporary.exists()
    assert (saved / "case" / "result.csv").read_text() == "1,2,3"
    assert Path.cwd() == original


def test_replaced_working_folder_is_never_deleted(tmp_path):
    folders = WorkingFolder()
    folders.temporary.rmdir()
    folders.temporary.symlink_to(tmp_path)
    try:
        with pytest.raises(ValueError, match="replaced"):
            folders.cleanup()
        assert tmp_path.is_dir()
    finally:
        folders.temporary.unlink()
