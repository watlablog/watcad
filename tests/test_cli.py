import sys
from types import SimpleNamespace

import pytest

from watcad.cli import main


def test_view_dispatch_defaults_and_validation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    holes = []
    monkeypatch.setitem(sys.modules, "watcad.ui", SimpleNamespace(run=lambda count: holes.append(count) or 0))
    assert main(["view"]) == 0
    assert main(["view", "--holes", "4"]) == 0
    assert holes == [None, 4]
    with pytest.raises(SystemExit) as error:
        main(["view", "--holes", "2"])
    assert error.value.code == 2


def test_gui_dependency_error_has_install_command(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "watcad.ui", None)
    assert main(["view"]) == 1
    message = capsys.readouterr().err
    assert "uv sync --locked --extra gui" in message
    assert "python -m pip check" in message and "Launch: watcad view" in message


@pytest.mark.parametrize("system", ["linux", "darwin", "win32"])
def test_runtime_files_stay_out_of_project(monkeypatch, tmp_path, system):
    from watcad import runtime_paths as paths
    folder = tmp_path / "project"
    folder.mkdir()
    monkeypatch.chdir(folder)
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform=system))
    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path)
    for name in ("MPLCONFIGDIR", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", "relative-path")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    paths.configure_cache()
    paths.log_modeling_error("Synthetic failure")
    assert not list(folder.iterdir())
    cache = paths.Path(paths.os.environ["MPLCONFIGDIR"])
    assert cache.is_relative_to(tmp_path) and cache.name == "matplotlib"
    log, = tmp_path.rglob("modeling-errors.log")
    assert log.read_text() == "Synthetic failure\n"
    if system == "linux":
        assert log.parent == tmp_path / "state/watcad"
        assert cache.parent == tmp_path / ".cache/watcad"
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "custom"))
    paths.configure_cache()
    assert paths.os.environ["MPLCONFIGDIR"] == str(tmp_path / "custom")


def test_read_only_log_directory_preserves_original_error(tmp_path, monkeypatch):
    from watcad import runtime_paths as paths
    file = tmp_path / "unavailable"
    file.touch()
    monkeypatch.setattr(paths, "_directory", lambda **kw: file)
    paths.log_modeling_error("Not writable")
    assert not file.read_bytes()
