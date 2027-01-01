"""File-menu integration for one-way Simulation → Part or Product links."""
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import samples
from ..document import History, PartDocument
from ..fileui import BUTTON, PART_FILTER, _restore_view
from .pair import open_sim
from .workspace import SimulationTab


def _load(path):
    try:
        return open_sim(path), None
    except (OSError, ValueError, RuntimeError) as exc:
        return None, str(exc)


def _reveal_lesson(tree, path):
    """Show the completed work on first open without starting an editor or a run."""
    target = {samples.BEAM_PYTHON.path: "script_output",
              samples.BEAM_REPORT.path: "markdown_document"}.get(path.resolve())
    if not target:
        return
    for key, row in tree.rows.items():
        if key[0] == target:
            parent = row.parent()
            while parent:
                parent.setExpanded(True)
                parent = parent.parent()
            tree.setCurrentItem(row)
            tree.scrollToItem(row)
            break


def open_analysis(files, path, next_file, errors):
    w = files.window
    bundled = samples.bundled(path)

    def fail(reason):
        errors.append(f"{path.name} — {reason}")
        next_file()

    def loaded(result):
        pair, error = result
        if error:
            fail(error)
            return
        doc, source = pair
        if getattr(doc, "is_motion", False):
            from .mechanism.files import open_motion
            open_motion(files, doc, source, next_file, fail)
            return
        sample_part = samples.bundled(source)
        if bundled and not sample_part:
            fail("The sample must reference a bundled Part.")
            return

        def attach(ws, missing=False):
            old = ws.simulation
            try:
                if not missing and ws.history.session.document_id != doc.source["document_id"]:
                    offline()
                    return
                if old:
                    if old.doc.dirty or any(owner is old.doc for owner in ws.pending_scripts):
                        choice = QMessageBox.question(w, "Switch Simulation",
                            f"Save changes to {old.name} before opening {path.name}?",
                            BUTTON.Save | BUTTON.Discard | BUTTON.Cancel, BUTTON.Save)
                        if choice == BUTTON.Cancel:
                            next_file()
                            return
                        if choice == BUTTON.Save:
                            done = files._script_done
                            files._script_done = None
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
                    if old.active:
                        old.leave()
                    old.dispose()
                ws.simulation = SimulationTab(ws, doc, missing=missing)
                # Only an active worker survives replacement, detached from the old analysis.
                if old and (scripts := vars(w).get("scripts")):
                    scripts.sync()
                if missing:
                    ws.simulation.missing_path = source
                ws.simulation.enter(restore=True)
                if bundled:
                    _reveal_lesson(ws.simulation.tree, path)
            except (OSError, ValueError, RuntimeError) as exc:
                if ws.simulation and not ws.simulation.active:
                    ws.simulation.dispose()
                    ws.simulation = None
                    if scripts := vars(w).get("scripts"):
                        scripts.sync()
                fail(exc)
                return
            next_file()

        def offline():
            if bundled:
                fail(f"Cannot open the matching sample Part {source.name}.")
                return
            # Use an empty viewport host. There is no fabricated source on disk
            # and no editing or Part commands until the correct ID is relinked.
            blank = PartDocument(name=Path(doc.source["name"]).stem)

            def ready(snapshot, error):
                if error:
                    fail(error)
                    return
                key = w.add_document(History(blank, snapshot))
                attach(w.documents[key], missing=True)
            w.kernel.submit(blank, ready)

        def opened(result, error):
            if error or not result or result[0].session.document_id != doc.source["document_id"]:
                offline()
                return
            history, view = result
            if sample_part:
                samples.detach_simulation(doc, history)
            key = w.add_document(history, view)
            attach(w.documents[key])

        key = None if sample_part else files._existing(source)
        if key is not None:
            w.activate_document(key)
            attach(w.documents[key])
        elif not source.is_file() or source.is_symlink():
            offline()
        else:
            w.kernel.open_part(source, opened)

    files._run(loaded, _load, path)


def relink(tab):
    w, doc, ws = tab.w, tab.doc, tab.ws
    path, _ = QFileDialog.getOpenFileName(w, "Relink Part", str(doc.path.parent), PART_FILTER)
    if not path:
        return
    path = Path(path).absolute()
    existing = w.files._existing(path)
    if existing is not None and w.documents[existing].simulation:
        tab.warning("This Part already has an open simulation.", error=True)
        return
    w.files._begin("Open", "Relinking reference Part…")

    def complete(result, error):
        if error or not result or result[0].session.document_id != doc.source["document_id"]:
            w.files._error(error or "Choose the original Part. The document IDs do not match.")
            return
        history, view = result
        try:
            if samples.bundled(path):
                samples.detach_simulation(doc, history)
            doc.bind(history, relink=True)
        except ValueError as exc:
            w.files._error(exc)
            return
        if existing is not None:
            target = w.documents[existing]
            # Relink moves the same live analysis. Keep it discoverable by
            # the script editor across removal of the temporary host tab.
            target.simulation = SimulationTab(target, doc)
            w.remove_documents([ws.key])
            w.activate_document(existing)
            target.simulation.enter(restore=True)
        else:
            tab.scene.clear()
            tab.active = False
            tab.tree.hide()
            tab.missing = False
            ws.history = history
            ws.sketch_display.restore_visibility(view["visible_sketches"])
            w._show_document()
            _restore_view(w, view)
            tab.enter(restore=True)
        w.files._finish("Reference Part reconnected.", success=True)

    if existing is not None:
        complete((w.documents[existing].history, None), None)
    else:
        w.kernel.open_part(path, complete)
