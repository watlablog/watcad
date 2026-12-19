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
    assert "uv sync --locked --extra gui" in capsys.readouterr().err
