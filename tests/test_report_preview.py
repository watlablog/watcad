"""No display, web renderer, external process or native file dialog."""
from time import monotonic

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.reports import preview
from watcad.reports.images import png_rgba
from watcad.reports.render import Resolved


def test_preview_security_flags_are_available():
    from PySide6.QtWebEngineCore import QWebEngineSettings

    for name in preview._BLOCKED:
        assert hasattr(QWebEngineSettings.WebAttribute, name)


def test_offline_page_without_window():
    calls = []

    def load():
        calls.append("image")
        return png_rgba(2, 3, bytes(2 * 3 * 4))

    base, html, paths = preview._page(
        '![beam](asset://id) {{ test }}', lambda *args: Resolved(image=load), True, lambda: False)
    assert calls == []
    assert "asset://id" not in html and '<body class="dark">' in html
    assert base.startswith("watcad-report://") and len(paths) == 2
    for path, loader in paths.items():
        assert path.startswith(base) and path in html
        assert preview._bitmap(loader).width == 2
    assert calls == ["image", "image"]
    assert "script-src 'none'" in html
    assert "img-src watcad-report:" in html


def test_offscreen_preview_refresh_and_zoom():
    app = QApplication.instance() or QApplication(["test-preview", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    page = preview.Preview()
    page.setAttribute(Qt.WA_DontShowOnScreen)
    assert not page._web and not page.isVisible()
    try:
        page.refresh("# Old", None)
        page.refresh("# 片持ち梁\n\n$L$\n\n![plot](asset://id)",
                     lambda *args: Resolved(image=lambda: png_rgba(3, 2, bytes(24))))
        timeout = monotonic() + 5
        while page._future is not None:
            QTest.qWait(10)
            assert monotonic() < timeout
        assert not page.isVisible()
        assert "片持ち梁" in page._view.toPlainText() and "Old" not in page.html
        assert page._view.loadResource(2, QUrl(next(iter(page.paths)))).width() == 3
        assert page._view.loadResource(2, QUrl("file:///unknown")) is None
        svg = next(iter(page._view.equations))
        assert not page._view.loadResource(2, QUrl(svg)).isNull()
        page.set_zoom(1.5)
        assert page._view.document().defaultFont().pointSizeF() == 18
        page.set_scroll(2.0)
        assert page.fraction <= 1
    finally:
        page.deleteLater()


def test_refresh_reuses_the_page_until_rendered_inputs_change():
    from test_report_references import _book
    from watcad.reports.references import Resolver

    app = QApplication.instance() or QApplication(["test-preview", "-platform", "offscreen"])
    assert app.platformName() == "offscreen"
    page = preview.Preview()
    scripts, book, script, report = _book()
    entry = book.items[report]

    def refresh(dark=False, state="Up to date"):
        resolve = Resolver(book, entry, scripts, {script: state})
        page.refresh(entry.source, resolve, dark)

    def finish():
        end = monotonic() + 5
        while page._future is not None:
            QTest.qWait(10)
            assert monotonic() < end
        return page.base

    try:
        refresh()
        first = page._future
        refresh()
        assert first is not None and page._future is first
        original = finish()
        assert "-2.687" in page.html
        refresh()
        assert page._future is None and page.base == original
        refresh(dark=True)
        dark = finish()
        assert dark != original and '<body class="dark">' in page.html
        refresh(dark=True, state="Update Required")
        assert finish() != dark and "Update Required" in page.html
        scripts.edit(script, result=None)
        refresh(dark=True, state="Update Required")
        assert finish() and "Not Executed" in page.html
        page._loaded(False)
        refresh(dark=True, state="Update Required")
        assert page._future is not None
        finish()
    finally:
        page.deleteLater()
