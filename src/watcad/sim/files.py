"""File-menu integration for one-way Simulation → Part links."""
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox

from .. import samples
from ..document import History, PartDocument
from ..fileui import BUTTON, PART_FILTER, SIM_FILTER, _capture_view, _restore_view, _save_path
from ..session import mark_saved
from ..storage import inspect_path
from .pair import inspect_sim, open_sim, save_pair
from .workspace import SimulationTab


def _pick(files, path, suffix, title, file_filter):
    name, _ = QFileDialog.getSaveFileName(files.window, title, str(path), file_filter,
                                         options=QFileDialog.Option.DontConfirmOverwrite)
    if not name:
        return None
    target = _save_path(Path(name).absolute(), None, suffix)
    if samples.bundled(target):
        raise ValueError("Choose a location outside the bundled samples.")
    if files._existing(target) is not None:
        raise ValueError(f"{target.name} is already open. Choose a new file for the independent copy.")
    return target


def save_analysis(files, ws, save_as, after, suggested_name, done):
    w, history, tab = files.window, ws.history, ws.simulation
    doc = tab.doc
    files._script_done = done
    current = history.session.path
    part, sim = current, doc.path
    try:
        if tab.missing:
            raise ValueError("Relink the Part before saving.")
        if save_as or not part:
            suggested = current or Path(history.document.name + ".watPart")
            if suggested_name:
                suggested = suggested.with_name(suggested_name)
            part = _pick(files, suggested, ".watPart", "Save Part and Simulation — Part", PART_FILTER)
            if not part:
                files._finish()
                return
        if save_as or not sim:
            sim = _pick(files, part.with_suffix(".watSim"), ".watSim",
                        "Save Part and Simulation — Simulation", SIM_FILTER)
            if not sim:
                files._finish()
                return
        notices = doc.bind(history)
    except (ValueError, OSError) as exc:
        files._error(exc)
        return
    files._begin("Save", f"Saving {part.name} and {sim.name}…")
    view = _capture_view(ws)
    doc.view["camera"] = {k: view[k] for k in (
        "position", "focal_point", "up", "parallel_scale", "rotation_center")}

    def inspect():
        return (history.session.stamp if current == part else inspect_path(part),
                doc.stamp if doc.path == sim else inspect_sim(sim))

    def publish(stamps):
        for path, previous, stamp in zip((part, sim), (current, doc.path), stamps):
            if previous != path and stamp is not None and not files.confirm_replace(path):
                files._finish()
                return
        files._run(saved, save_pair, history, doc, part, sim, view, *stamps)

    def saved(result):
        record, part_stamp, source, stamp = result
        mark_saved(history, part, record, part_stamp)
        doc.path, doc.stamp, doc.document_id = sim, stamp, stamp.document_id
        doc.save_revision = stamp.save_revision
        doc.source = source
        doc.bind(history)
        doc.mark_saved()
        ws.items["part", None].setText(0, history.document.name)
        ws.tree.schedule_mask()
        if not current:
            files._first_save(history)
        if tab.active:
            tab.tree.rebuild()
        w.update_title()
        files._finish(f"Saved {part.name} and {sim.name}", success=True)
        if notices:
            tab.warning("\n".join(notices[:3]))
        if after:
            after()

    files._run(publish, inspect)


def _load(path):
    try:
        return open_sim(path), None
    except (OSError, ValueError, RuntimeError) as exc:
        return None, str(exc)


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
                    if old.doc.dirty:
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
                ws.simulation.enter(restore=True)
            except (OSError, ValueError, RuntimeError) as exc:
                if ws.simulation and not ws.simulation.active:
                    ws.simulation.dispose()
                    ws.simulation = None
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
            w.remove_documents([ws.key])
            w.activate_document(existing)
            target = w.documents[existing]
            target.simulation = SimulationTab(target, doc)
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
