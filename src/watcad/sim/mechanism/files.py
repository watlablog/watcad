"""Reopen a .watSim in its Product workspace. Never substitute by display name."""
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from ... import samples
from ...fileui import BUTTON, PRODUCT_FILTER, _restore_view
from ...product import ProductDocument, ProductHistory
from ...productlinks import Catalog
from ...sampleui import reveal_lesson
from .product import ProductSource
from .workbench import MotionTab


def _resolve(files, doc, path, ready, fail):
    w = files.window

    def check(ws):
        if ws.history.session.document_id != doc.source["document_id"]:
            fail("Choose the original Product. The document IDs do not match.")
        else:
            ready(ws)

    def opened(result, error):
        if error or not result:
            fail(error or "Cannot load the reference Product.")
            return
        loaded, failed = result
        product = loaded.pop(str(path), None)
        if not product or product.history.session.document_id != doc.source["document_id"]:
            fail(failed.get(str(path), "The original Product is missing or has a different ID."))
            return
        catalog = Catalog()
        catalog.accept(loaded, failed)
        try:
            catalog.resolve(product.history.document, product.history.session.document_id)
        except ValueError as exc:
            fail(str(exc))
            return
        key = w.add_document(product.history, product.view, catalog)
        ready(w.documents[key])

    if path.is_symlink() or not path.is_file() or path.suffix.lower() != ".watproduct":
        fail("Choose the original .watProduct file.")
    elif (key := files._existing(path)) is not None:
        check(w.documents[key])
    else:
        w.kernel.read_components([path], {}, opened)


def _attach(ws, doc, missing_path=None):
    w = ws.window
    w.activate_document(ws.key)
    ws.activated()
    source, warning = None, ""
    if not missing_path:
        try:
            source = ProductSource.from_workspace(ws)
        except ValueError as exc:
            warning = str(exc)
    old = ws.motion
    if old:
        old.leave()
        old.dispose()
    doc.missing = missing_path is not None
    tab = ws.motion = MotionTab(ws, source, doc)
    tab.missing_path = missing_path
    tab.enter(source)
    if camera := doc.view.get("camera"):
        _restore_view(w, camera)
    if warning:
        ws.error(warning)
    return tab


def _open_sample(files, doc, product, next_file, fail):
    """Always load fresh components, even if the user opened this example twice."""
    w = files.window

    def opened(result, error):
        if error or not result:
            fail(error or "Cannot load the sample Product.")
            return
        try:
            copy, history, view, catalog = samples.detach_motion(doc, product, *result)
            key = w.add_document(history, view, catalog)
            tab = _attach(w.documents[key], copy)
            uid = tab.session.active_id
            row = tab.tree.rows.get(("results", uid, uid))
            if not reveal_lesson(tab.tree, tab.tree.rows, doc.path) and row:
                tab.tree.setCurrentItem(row)
                tab.tree.scrollToItem(row)
        except (KeyError, ValueError, OSError, RuntimeError) as exc:
            fail(str(exc))
            return
        next_file()

    if not samples.bundled(product) or product.is_symlink() or not product.is_file():
        fail("The sample must reference a bundled Product.")
        return
    w.kernel.read_components([product], {}, opened)


def open_motion(files, doc, product, next_file, fail):
    if samples.bundled(doc.path) or samples.bundled(product):
        _open_sample(files, doc, product, next_file, fail)
        return
    w = files.window

    def offline(reason):
        # No editable dummy Product. Only the original link may replace this host.
        host = ProductHistory(ProductDocument(name=doc.source["name"]))
        ws = w.documents[w.add_document(host)]
        _attach(ws, doc, product)
        ws.error(f"{reason} Use Relink Product to reconnect the assembly.")
        next_file()

    def attach(ws):
        w.activate_document(ws.key)
        old = ws.motion
        if old and (old.doc.dirty or any(owner is old.doc for owner in ws.pending_scripts)):
            answer = QMessageBox.question(w, "Switch Simulation",
                f"Save changes to {old.name} before opening {doc.path.name}?",
                BUTTON.Save | BUTTON.Discard | BUTTON.Cancel, BUTTON.Save)
            if answer == BUTTON.Cancel:
                next_file()
                return
            if answer == BUTTON.Save:
                done, files._script_done = files._script_done, None
                files._finish()

                def resume(ok):
                    files._script_done = done
                    files._begin("Open", "Opening simulation…")
                    if ok:
                        attach(ws)
                    else:
                        next_file()
                files.save(done=resume)
                return
        try:
            _attach(ws, doc)
        except (ValueError, OSError, RuntimeError) as exc:
            fail(exc)
            return
        next_file()

    _resolve(files, doc, product, attach, offline)


def relink(tab):
    w, doc = tab.w, tab.doc
    name, _ = QFileDialog.getOpenFileName(w, "Relink Product", str(doc.path.parent), PRODUCT_FILTER)
    if not name:
        return
    w.files._begin("Open", "Relinking reference Product…")
    if samples.bundled(name):
        w.files._error("Choose the original Product outside the bundled samples.")
        return

    def complete(ws):
        if ws.motion:
            w.files._error("This Product already has an open simulation.")
            return
        _attach(ws, doc)
        doc.relinked = True
        w.remove_documents([tab.ws.key])
        w.activate_document(ws.key)
        w.update_title()
        w.files._finish("Reference Product reconnected.", success=True)

    _resolve(w.files, doc, Path(name).absolute(), complete, w.files._error)
