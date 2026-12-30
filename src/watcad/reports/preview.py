"""Offline preview. The browser only receives the generated, inert report."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import escape
import re
from secrets import token_hex
from threading import Event

from PySide6.QtCore import QBuffer, QIODevice, QTimer, QUrl, Qt, Signal
from PySide6.QtWidgets import QApplication, QTextBrowser, QVBoxLayout, QWidget

from .render import FOOTER, header, image_tag, render, segments

_SCHEME = b"watcad-report"
_READY = False
_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="Report preview")
_BLOCKED = (
    "JavascriptEnabled", "JavascriptCanOpenWindows", "LocalStorageEnabled",
    "LocalContentCanAccessRemoteUrls", "LocalContentCanAccessFileUrls", "PluginsEnabled",
    "WebGLEnabled", "AutoLoadIconsForPage", "DnsPrefetchEnabled", "HyperlinkAuditingEnabled",
    "NavigateOnDropEnabled", "ErrorPageEnabled", "FocusOnNavigationEnabled",
)


def prepare_preview():
    """Configure Qt Quick and the private scheme before QApplication."""
    global _READY
    if _READY or QApplication.instance() is not None:
        return
    # A QWebEngineView embeds a QQuickWidget. In the MDI window the CAD
    # viewport already uses OpenGL, including while its tab is hidden. Don't
    # introduce a second graphics API (Metal on macOS) into that backing store.
    # Only the Quick scene graph uses software. VTK keeps its OpenGL context.
    from PySide6.QtQuick import QQuickWindow, QSGRendererInterface
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    from PySide6.QtWebEngineCore import QWebEngineUrlScheme

    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    scheme = QWebEngineUrlScheme(_SCHEME)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme)
    QWebEngineUrlScheme.registerScheme(scheme)
    _READY = True


def _page(source, resolver, dark, cancelled):
    if cancelled():
        raise InterruptedError
    report = render(source, resolver, cancelled=cancelled)
    # Never expose asset IDs, lookup tables or filesystem paths to the browser.
    base = "watcad-report://p" + token_hex(16) + "/"
    body, paths = [header(preview=True, dark=dark)], {}
    for piece in segments(report):
        if isinstance(piece, str):
            body.append(piece)
        else:
            path = f"{base}image/{len(paths)}"
            paths[path] = piece.load
            body.append(image_tag(piece, path))
    body.append(FOOTER)
    return base, "".join(body), paths


def _bitmap(load):
    from .images import compress
    # Cap decoded image memory in the browser even for original, very large scans.
    return compress(load(), "High Quality", level=3)


def _reply(job, mime, data):
    stream = QBuffer(job)
    stream.setData(data)
    stream.open(QIODevice.ReadOnly)
    job.reply(mime, stream)


def _web_page(parent, container):
    """Use the same private page for the view and the windowless integration check."""
    from PySide6.QtWebEngineCore import (
        QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
        QWebEngineUrlRequestJob, QWebEngineUrlSchemeHandler,
    )

    class Filter(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):
            if info.requestUrl().scheme() != "watcad-report" or info.requestMethod() != b"GET":
                info.block(True)

    class Resources(QWebEngineUrlSchemeHandler):
        def requestStarted(self, job):
            key = job.requestUrl().toString()
            if key == parent.base:
                _reply(job, b"text/html", parent.html.encode("utf-8"))
                return
            if key not in parent.paths:
                job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
                return
            future = _POOL.submit(_bitmap, parent.paths[key])
            timer = QTimer(job)
            job.destroyed.connect(lambda: future.cancel())

            def poll():
                if not future.done():
                    return
                timer.stop()
                try:
                    img = future.result()
                except (ValueError, OSError, TypeError, OverflowError):
                    # A fixed inert placeholder, never SVG from the document.
                    _reply(job, b"image/svg+xml", (
                        b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="35">'
                        b'<text x="5" y="24" fill="#bd2437">Error: Invalid image</text></svg>'))
                else:
                    _reply(job, img.mime.encode(), img.data)

            timer.timeout.connect(poll)
            timer.start(30)

    class Page(QWebEnginePage):
        def acceptNavigationRequest(self, url, navigation_type, main):
            return main and url.toString().partition("#")[0] == parent.base

        def createWindow(self, kind):
            return None

    profile = QWebEngineProfile(parent)
    profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
    interceptor, handler = Filter(profile), Resources(profile)
    profile.setUrlRequestInterceptor(interceptor)
    profile.installUrlSchemeHandler(_SCHEME, handler)
    profile.downloadRequested.connect(lambda request: request.cancel())
    page = Page(profile, container)
    # The parent destroys the container (and page) before the private profile.
    container._resources = (profile, interceptor, handler, page)
    settings = page.settings()
    settings.setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
    for name in _BLOCKED:
        settings.setAttribute(getattr(QWebEngineSettings.WebAttribute, name), False)
    return page


def _web_view(parent):
    from PySide6.QtWebEngineWidgets import QWebEngineView

    view = QWebEngineView(parent)
    view.setPage(_web_page(parent, view))
    view.setContextMenuPolicy(Qt.NoContextMenu)
    view.setAcceptDrops(False)
    return view


class _TextView(QTextBrowser):
    """Screenless embedding and Qt hosts that constructed QApplication themselves."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setAcceptDrops(False)
        self.paths = {}
        self.equations = {}

    def show_report(self, html, paths, base):
        # QTextDocument cannot display inline SVG directly. Only the static,
        # sanitised SVG generated from the bundled MathJax runtime reaches here.
        self.paths = paths
        self.equations.clear()

        def replace_svg(match):
            key = f"{base}equation/{len(self.equations)}"
            self.equations[key] = match[0]
            return f'<img src="{key}">'

        self.setHtml(re.sub(r"<svg [^>]*>.*?</svg>", replace_svg, html, flags=re.S))

    def loadResource(self, kind, url):
        from PySide6.QtGui import QImage, QPainter
        if svg := self.equations.get(url.toString()):
            from PySide6.QtSvg import QSvgRenderer
            renderer = QSvgRenderer(svg.encode())
            view = renderer.viewBoxF()
            if renderer.isValid() and view.isValid():
                scale = min(.018, 2000 / view.width(), 1000 / view.height())
                image = QImage(max(1, round(scale * view.width())), max(1, round(scale * view.height())),
                               QImage.Format_ARGB32_Premultiplied)
                image.fill(Qt.transparent)
                with QPainter(image) as painter:
                    renderer.render(painter)
                return image
            return None
        load = self.paths.get(url.toString())
        if load:
            try:
                img = _bitmap(load)
                return QImage.fromData(img.data, img.format)
            except (ValueError, OSError, TypeError, OverflowError):
                pass
        return None


class Preview(QWidget):
    scrolled = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.base, self.html, self.paths = "", "", {}
        self.fraction = 0.
        self.loading = False
        self._future = None
        self._inputs = None
        self._web = _READY and QApplication.platformName() not in ("offscreen", "minimal")
        self._poll = QTimer(self)
        self._poll.timeout.connect(self._finish)
        self._view = _web_view(self) if self._web else _TextView(self)
        if self._web:
            page = self._view.page()
            page.scrollPositionChanged.connect(self._web_scrolled)
            page.loadFinished.connect(self._loaded)
        else:
            bar = self._view.verticalScrollBar()
            bar.valueChanged.connect(lambda y: self._scrolled(y, bar.maximum()))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

    def refresh(self, source, resolver, dark=False):
        # Showing a tab or synchronising the document tree also calls refresh.
        # A new URL discards the visible page, even for identical content.
        inputs = (source, dark, resolver.preview_inputs() if hasattr(resolver, "preview_inputs") else resolver)
        if inputs == self._inputs:
            return
        self._inputs = inputs
        if self._future:
            self._stop.set()
            self._future.cancel()
        self._stop = Event()
        self._future = _POOL.submit(_page, source, resolver, dark, self._stop.is_set)
        self._poll.start(40)

    def _finish(self):
        if not self._future.done():
            return
        self._poll.stop()
        try:
            self.base, self.html, self.paths = self._future.result()
        except Exception as exc:
            self._inputs = None
            self.base, self.paths = "watcad-report://p" + token_hex(16) + "/", {}
            self.html = (header(preview=True) + '<span class="error">Error · '
                         + escape(str(exc)) + "</span>" + FOOTER)
        self._future = None
        self.loading = True
        if self._web:
            self._view.setUrl(QUrl(self.base))
        else:
            self._view.show_report(self.html, self.paths, self.base)
            self._loaded(True)

    def _loaded(self, ok):
        self.loading = False
        if ok:
            self.set_scroll(self.fraction)
        else:
            self._inputs = None

    def set_zoom(self, factor):
        if self._web:
            self._view.setZoomFactor(factor)
        else:
            font = self._view.document().defaultFont()
            font.setPointSizeF(12 * factor)
            self._view.document().setDefaultFont(font)

    def set_scroll(self, fraction):
        self.fraction = max(0., min(float(fraction), 1.))
        if self.loading:
            return
        if self._web:
            # Only a bounded number is passed to a trusted, isolated Qt world.
            from PySide6.QtWebEngineCore import QWebEngineScript
            self._view.page().runJavaScript(
                f"window.scrollTo(0, {self.fraction} * (document.documentElement.scrollHeight-innerHeight))",
                QWebEngineScript.ScriptWorldId.ApplicationWorld,
            )
        else:
            bar = self._view.verticalScrollBar()
            bar.setValue(round(self.fraction * bar.maximum()))

    def _web_scrolled(self, point):
        height = self._view.page().contentsSize().height() - self._view.height() / self._view.zoomFactor()
        self._scrolled(point.y(), height)

    def _scrolled(self, y, maximum):
        if self.loading or maximum <= 0:
            return
        self.fraction = min(1., max(0., y / maximum))
        self.scrolled.emit(self.fraction)
