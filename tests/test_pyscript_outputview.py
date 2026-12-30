"""Exercise the integrated gallery and Console with Qt offscreen only."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtWidgets import QApplication

from watcad.pyscript.outputview import OutputView
from watcad.pyscript.records import SavedResult


@pytest.fixture
def output():
    app = QApplication.instance() or QApplication(["output-view", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    view = OutputView()
    view.setAttribute(Qt.WA_DontShowOnScreen)
    view.resize(1100, 740)
    view.show()
    app.processEvents()
    yield view
    view.hide()
    view.deleteLater()


def _process_layout():
    for _ in range(3):
        QApplication.processEvents()


def _saved():
    return SavedResult('{"time":"2026-01-01T12:34:56+00:00"}', "successful\n", (("v", 5., "N"),),
                       ((2, 1, b"\xFF\x00\x00\xFF\x00\x00\xFF\x70"),))


def test_ten_figures_scroll_zoom_fit_and_fold(output):
    plot = output.plots
    img = QImage(840, 650, QImage.Format_RGBA8888)
    img.fill(Qt.GlobalColor.blue)
    output.begin(False)
    output.finish("Completed", [img] * 10, ())
    _process_layout()
    assert len(plot.canvases) == 10 and plot.index == 0
    assert plot.canvas.width() * .99 < plot.canvas.scale * img.width() <= plot.canvas.width()
    upper, lower = output.split.sizes()
    assert 2.8 < upper / lower < 3.2
    bar = plot.scroll.verticalScrollBar()
    assert bar.maximum() > 8 * plot.canvas.height()

    def wheel(modifier):
        pos = QPoint(15, 20)
        event = QWheelEvent(QPointF(pos), QPointF(plot.canvas.mapToGlobal(pos)),
                            QPoint(), QPoint(0, -120), Qt.NoButton, modifier,
                            Qt.ScrollUpdate, False)
        QApplication.sendEvent(plot.canvas, event)

    scale = plot.canvas.scale
    wheel(Qt.NoModifier)
    assert bar.value() > 0 and plot.canvas.scale == scale
    for _ in range(4):
        plot.next.click()
    assert plot.index == 4
    output.resize(700, 740)
    _process_layout()
    assert plot.index == 4
    middle = bar.value() + plot.scroll.viewport().height() // 2
    assert plot.canvas.y() <= middle <= plot.canvas.geometry().bottom()
    output.resize(1100, 740)
    _process_layout()
    bar.setValue(bar.maximum())
    assert plot.index == 9 and plot.caption.text() == "Figure 10 / 10"
    plot.prev.click()
    assert plot.index == 8 and plot.labels[8].isChecked()
    wheel(Qt.ControlModifier)
    assert plot.canvas.scale < scale
    plot.fit.click()
    _process_layout()
    assert plot.index == 8
    assert bar.value() <= plot.canvas.y()
    assert plot.canvas.geometry().bottom() < bar.value() + plot.scroll.viewport().height()
    assert plot.canvas.height() < plot.scroll.viewport().height()
    assert plot.canvas.scale == plot.canvas.height() / img.height()
    plot.width_fit.click()
    _process_layout()
    assert plot.canvas.scale == pytest.approx(scale)
    plot.full.click()
    assert plot.canvas.scale == 1.
    output.toggle.click()
    _process_layout()
    assert output.pages.isHidden() and output.split.sizes()[0] > upper
    assert output.tabs.isVisible() and output.toggle.text() == "Show"
    output.toggle.click()
    _process_layout()
    assert output.pages.isVisible() and output.split.sizes() == [upper, lower]


def test_fold_keeps_panel_header_selection_and_split_position(output):
    output.display_saved(_saved())
    _process_layout()
    output.split.setSizes([420, 260])
    _process_layout()
    sizes = output.split.sizes()
    assert output.values.isVisible() and output.toggle.text() == "Collapse"
    assert output.toggle.parent() is output.panel
    assert output.toggle.geometry().right() == output.panel.width() - 1
    output.toggle.click()
    _process_layout()
    assert output.toggle.isVisible() and output.toggle.text() == "Show"
    assert output.tabs.isVisible() and output.tabs.currentIndex() == 1
    assert not output.values.isVisible() and not output.console.isVisible()
    assert output.panel.height() == max(output.tabs.height(), output.toggle.height())
    output.toggle.click()
    _process_layout()
    assert output.split.sizes() == sizes and output.toggle.text() == "Collapse"
    assert output.values.isVisible() and output.values.item(0, 2).text() == "N"
    output.tabs.setCurrentIndex(0)
    assert output.console.isVisible() and output.console.toPlainText() == "successful\n"


def test_folded_output_reopens_for_text_only_results_and_errors(output):
    output.display_saved(_saved())
    output.toggle.click()
    output.begin(True)
    output.write("new log")
    output.finish("Completed", [], ())
    _process_layout()
    assert output.console.isVisible() and output.toggle.isHidden()
    output.show_full()
    _process_layout()
    assert output.toggle.text() == "Show" and not output.pages.isVisible()
    output.begin(False)
    output.write("error", True)
    output.finish("Failed", [], ())
    _process_layout()
    assert output.toggle.text() == "Collapse" and output.console.isVisible()
    assert output.console.toPlainText() == "error"


def test_fit_selected_figure_after_scrolling_and_panning(output):
    view = output.plots
    tall = QImage(180, 1200, QImage.Format_RGBA8888)
    wide = QImage(1100, 100, QImage.Format_RGBA8888)
    output.begin(False)
    output.finish("Completed", [wide, tall, wide, wide], ())
    _process_layout()
    bar = view.scroll.verticalScrollBar()
    bar.setValue(view.canvases[1].y() + 3400)
    assert view.index == 1
    view.canvas.zoom(2)
    view.canvas.offset += QPointF(80, 160)
    view.fit_figure()
    _process_layout()
    assert view.index == 1 and view.labels[1].isChecked()
    assert view.canvas.offset.x() > 0
    assert view.canvas.offset.y() == pytest.approx(0)
    assert bar.value() <= view.canvas.y()
    assert view.canvas.geometry().bottom() < bar.value() + view.scroll.viewport().height()
    assert view.canvas.scale == pytest.approx(view.canvas.height() / tall.height())
    view.labels[0].click()
    view.fit_figure()
    _process_layout()
    assert view.index == 0 and not view.prev.isEnabled()
    assert view.canvas.scale == pytest.approx(view.canvas.width() / wide.width())
    assert view.canvases[1].fit and not view.canvases[1].fit_width


def test_temporary_workspace_is_not_a_png_destination(output, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    output.begin(False)
    output.finish("Completed", [QImage(2, 1, QImage.Format_RGBA8888)], ())
    output.plots.is_temporary = lambda path: path == tmp_path
    png = tmp_path / "test.png"
    warnings = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **kw: (str(png), ""))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a))
    output.plots.save.click()
    assert warnings and not png.exists()


def test_live_output_error_and_restored_full_result(output):
    saved = _saved()
    output.display_saved(saved)
    output.set_freshness("Update Required")
    assert output.status.text() == "Update Required"
    assert output.stamp.text() and output.console.toPlainText() == "successful\n"
    assert output.values.item(0, 2).text() == "N"
    assert output.plots.canvas.image.pixelColor(1, 0).getRgb() == (0, 0, 255, 112)
    output.begin(False)
    assert not output.plots.previous_run.isHidden()
    assert output.tabs.currentIndex() == 0 and not output.values.rowCount()
    output.write("running\n")
    assert output.console.toPlainText() == "running\n"
    output.show_full()
    output.write("failed\n", True)
    assert output.console.toPlainText() == "successful\n"
    output.finish("Failed", [], ())
    assert output.status.text() == "Failed"
    assert output.console.toPlainText() == "running\nfailed\n"
    assert not output.plots.previous_run.isHidden()
    output.show_full(saved)
    assert output.status.text() == "Update Required"
    assert output.values.item(0, 0).text() == "v"
    assert output.console.toPlainText() == saved.output
    assert output.plots.previous_run.isHidden()
    output.display_saved(None)
    assert not output.plots.images and output.plots.isHidden()
    assert not output.console.toPlainText() and output.values.rowCount() == 0


def test_temporary_results_are_not_mixed_with_full_run(output):
    saved = _saved()
    output.display_saved(saved)
    output.begin(True)
    output.write("selected")
    image = QImage(3, 2, QImage.Format_RGBA8888)
    image.fill(Qt.GlobalColor.green)
    output.finish("Completed", [image], (("selection", 0.1, "mm"),))
    assert output.choice.currentIndex() == 1
    assert output.console.toPlainText() == "selected"
    assert output.plots.images == [image]
    assert output.values.item(0, 0).text() == "selection"
    output.show_full()
    assert output.console.toPlainText() == saved.output
    assert output.values.item(0, 0).text() == "v"
    assert output.plots.canvas.image.width() == 2
    output.choice.setCurrentIndex(1)
    output.begin(False)
    output.finish("Cancelled", [], ())
    assert output.plots.canvas.image.width() == 2
    assert not output.plots.previous_run.isHidden()
    output.choice.setCurrentIndex(1)
    assert output.plots.images == [image]
    output.show_full()
    assert output.plots.canvas.image.width() == 2


@pytest.mark.parametrize("selected", [False, True])
def test_first_run_does_not_inherit_plots_of_the_other_execution_mode(output, selected):
    output.begin(selected)
    image = QImage(10, 10, QImage.Format_RGBA8888)
    output.finish("Completed", [image], ())
    output.begin(not selected)
    assert not output.plots.images
    output.finish("Completed", [], ())
    assert output.plots.isHidden()


def test_text_only_shows_details_without_graph_and_does_not_switch_parent(output):
    output.show_full()
    output.begin(False)
    output.write("hello\n")
    output.finish("Completed", [], ())
    _process_layout()
    assert output.plots.isHidden() and output.toggle.isHidden()
    assert output.tabs.isVisible() and output.tabs.currentIndex() == 0
    assert output.console.toPlainText() == "hello\n"
    output.begin(False)
    output.finish("Completed", [], (("published", 5., "mm"),))
    assert output.tabs.currentIndex() == 1
    assert output.values.item(0, 1).text() == "5"
