"""Run explicitly in a separate process. No WebEngine view or desktop windows."""
import os
from tempfile import TemporaryDirectory


def check():
    from PySide6.QtCore import QEvent, QEventLoop, QObject, QTimer, QUrl, Qt
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtWidgets import QApplication, QMenu, QWidget

    from watcad.mdi import MdiWorkspace
    from watcad.reports import preview
    from watcad.reports.references import Resolver
    from watcad.samples import SIMULATIONS
    from watcad.sim.storage import read_sim

    preview.prepare_preview()
    assert QQuickWindow.sceneGraphBackend() == "software"
    app = QApplication(["report-check", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    shell = QWidget()
    shell.setAttribute(Qt.WA_DontShowOnScreen)
    workspace = MdiWorkspace(shell, QMenu(shell))
    doc, _ = read_sim(SIMULATIONS[0].path)
    report, = [e for e in doc.reports.items.values() if e.kind == "document"]
    resolve = Resolver(doc.reports, report, doc.scripts)
    for i, windowed in enumerate((False, True, False)):
        workspace.set_windowed(windowed)
        owner = QWidget()
        workspace.add_document(i, owner, "Report", "")
        workspace.activate(i)
        # A page with no view still exercises real QWebEngineUrlRequestJob
        # construction and delivery, which the text fallback cannot cover.
        container = QObject(owner)
        page = preview._web_page(owner, container)
        loop = QEventLoop()
        timer = QTimer(loop, singleShot=True)
        timer.timeout.connect(loop.quit)
        loaded = []
        page.loadFinished.connect(loaded.append)
        page.loadFinished.connect(loop.quit)

        def receive_text(text):
            texts.append(text)
            loop.quit()

        for iteration in range(2):
            owner.base, owner.html, owner.paths = preview._page(
                report.source, resolve, bool(iteration), lambda: False)
            assert len(owner.paths) == 3
            requested = []

            def track(fn, name):
                def read():
                    requested.append(name)
                    return fn()
                return read

            owner.paths = {name: track(fn, name) for name, fn in owner.paths.items()}
            loaded.clear()
            timer.start(10000)
            page.setUrl(QUrl(owner.base))
            loop.exec()
            assert loaded == [True], loaded
            assert set(requested) == owner.paths.keys(), requested
            texts = []
            page.toPlainText(receive_text)
            loop.exec()
            timer.stop()
            assert texts and "-0.775671" in texts[0], "Missing beam result"
            assert not any(w.isVisible() for w in app.topLevelWidgets())
            print("Windowed" if windowed else "Tabbed", iteration, "loaded", len(requested), "images")
        workspace.remove_document(i)
        app.sendPostedEvents(None, QEvent.DeferredDelete)
    shell.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        os.environ.update(QT_QPA_PLATFORM="offscreen", XDG_CACHE_HOME=directory,
                          XDG_CONFIG_HOME=directory, XDG_DATA_HOME=directory)
        check()
