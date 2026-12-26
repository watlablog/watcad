"""Tools > Verification shares the progress overlay and preserves the current tab."""

from pathlib import Path
import time

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtCore import QProcess
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from test_documents_gui import window
from test_sim_workbench import _start
from watcad.verification.gui import Settings


def test_verification_settings_and_visibility(window, tmp_path):
    menu = window.simulation_tools.verification
    assert not menu.menuAction().isVisible()
    tab = _start(window)
    assert menu.menuAction().isVisible() and menu.isEnabled()
    dialog = Settings(window, "kirsch")
    dialog.directory.setText(str(tmp_path))
    args, dest = dialog.arguments()
    assert args[0] == "kirsch" and "--quick" in args and "--levels" not in args
    assert args[-2:] == ["16", "32"] and dest == tmp_path.resolve()
    dialog.bench.setCurrentIndex(dialog.bench.findData("all"))
    dialog.mode.setCurrentIndex(1)
    assert dialog.levels.value() == 4
    args, _ = dialog.arguments()
    assert "--full" in args and args[-1] == "128"
    assert args[args.index("--stress-tolerance")+1] == "0.02"
    dialog.divisions.setText("8, 10, 32")
    dialog.accept()
    assert "multiples" in dialog.error.text()
    for order in dialog.orders.values():
        order.setChecked(False)
    dialog.accept()
    assert "order" in dialog.error.text()
    dialog.deleteLater()
    tab.leave()
    assert not menu.menuAction().isVisible()


def _until(predicate):
    limit = time.monotonic() + 60.
    while not predicate():
        assert time.monotonic() < limit
        QTest.qWait(20)


@pytest.mark.parametrize("cancel", [False, True])
def test_verification_process_while_viewing_current_model(window, monkeypatch, tmp_path, cancel):
    tab = _start(window)
    menu = window.simulation_tools.verification
    before = tab.doc.to_dict()
    old_start = QProcess.start
    options = []

    def launch(self, program, args):
        assert args[:5] == ["-u", "-m", "watcad.cli", "verify", "cantilever"]
        options.extend(args)
        # A dedicated helper keeps this integration test independent of mesher availability.
        code = """
from pathlib import Path
import sys, time
folder = Path(sys.argv[1])
marker = Path(sys.argv[2])
print("Case 1/2 · beam 10 mm")
if sys.argv[3] == "True":
    for _ in range(200):
        if marker.is_file():
            break
        time.sleep(.05)
else:
    time.sleep(.3)
folder.mkdir()
report = folder / "report.html"
report.write_text("partial" if marker.exists() else "finished")
print(f"Report: {report}")
sys.exit(130 if marker.exists() else 0)
"""
        return old_start(self, program, ["-u", "-c", code, args[args.index("--output")+1],
                                         args[args.index("--cancel-file")+1], str(cancel)])

    def accept(self):
        self.directory.setText(str(tmp_path))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QProcess, "start", launch)
    monkeypatch.setattr(Settings, "exec", accept)
    menu.actions()[0].trigger()
    try:
        assert window.busy and tab.queue and not menu.isEnabled()
        assert not tab.tree.isEnabled() and window.fit_action.isEnabled()
        window.viewport.rotate(5., 8.)
        _until(lambda: tab.progress and tab.progress.bar.maximum() == 2)
        assert "10 mm" in tab.progress.title.toolTip()
        if cancel:
            tab.progress.stop.click()
        _until(lambda: not tab.queue)
        assert not window.busy and tab.tree.isEnabled() and menu.isEnabled()
        assert tab.doc.to_dict() == before
        assert menu.latest.read_text() == ("partial" if cancel else "finished")
        assert not Path(options[options.index("--cancel-file")+1]).exists()
    finally:
        if tab.queue:
            tab.queue.stop()
            _until(lambda: not tab.queue)
