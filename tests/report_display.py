"""Native GUI regression. Run explicitly on a dedicated or authorised desktop."""
import os
import sys
from tempfile import TemporaryDirectory
from time import monotonic


def check():
    from PySide6.QtCore import QEvent, Qt, qInstallMessageHandler
    from PySide6.QtQuick import QSGRendererInterface
    from PySide6.QtQuickWidgets import QQuickWidget
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from watcad.reports import preview
    from watcad.samples import SIMULATIONS
    from watcad.ui import ViewerWindow

    errors = []

    def messages(kind, ctx, message):
        if any(s in message for s in ("QRhi", "QQuickWidget", "graphics API for composition")):
            errors.append(message)
        print(message, file=sys.stderr)

    def wait_for(predicate):
        end = monotonic() + 20
        while not predicate():
            assert not errors, errors[:2]
            assert monotonic() < end, "Timed out waiting for the report or sample"
            QTest.qWait(25)

    preview.prepare_preview()
    app = QApplication(["report-display"])
    assert app.platformName() not in ("offscreen", "minimal")
    original = qInstallMessageHandler(messages)
    w = ViewerWindow()
    w.setAttribute(Qt.WA_ShowWithoutActivating)
    w.resize(1080, 760)
    w.show()
    try:
        w.files.open_paths([SIMULATIONS[0].path])
        wait_for(lambda: not w.busy and not w.files.active and w.active_simulation)
        cad = w.workspace.current
        doc = w.active_simulation.doc
        entry, = [e for e in doc.reports.items.values() if e.kind == "document"]
        editor = w.reports.open(entry.uid, owner=doc)
        wait_for(lambda: editor.preview and editor.preview.base and not editor.preview.loading)
        pane = editor.preview
        assert pane._web and len(pane.paths) == 3
        view = pane._view
        texts = []
        view.page().toPlainText(texts.append)
        wait_for(lambda: texts)
        assert "-0.775671" in texts[0]
        quick = view.findChild(QQuickWidget)
        assert quick is not None
        api = quick.quickWindow().rendererInterface().graphicsApi()
        print("Report renderer", api)
        assert api == QSGRendererInterface.GraphicsApi.Software
        base = pane.base

        def painted():
            # Inspect the test widget only. Never capture the desktop.
            image = view.grab().toImage()
            return len({image.pixel(x, y) for x in range(0, image.width(), 13)
                        for y in range(0, image.height(), 13)}) > 10

        wait_for(painted)
        tabs = w.workspace.tabs
        for iteration in range(3):
            for key in (cad, editor.page_key):
                tabs.setCurrentIndex(list(w.workspace.windows).index(key))
                QTest.qWait(450)
                assert w.workspace.current == key
                assert not errors, errors[:2]
            assert view.isVisible() and painted()
            assert pane.base == base and pane._future is None and not pane.loading
            print("CAD / Markdown round trip", iteration + 1, "OK")
        w.close_page(editor.page_key)
        QTest.qWait(200)
        assert w.workspace.current == cad
    finally:
        w.close()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
        qInstallMessageHandler(original)
    assert not errors, errors[:2]


if __name__ == "__main__":
    if sys.argv[1:] != ["--desktop"]:
        raise SystemExit("Native GUI test. Use --desktop only on an authorised desktop.")
    with TemporaryDirectory() as directory:
        os.environ.update(XDG_CACHE_HOME=directory, XDG_CONFIG_HOME=directory, XDG_DATA_HOME=directory)
        check()
