"""Time Extract, Join and Fill with and without upstream fillets."""

from math import isclose
from pathlib import Path
from statistics import median
from time import perf_counter

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from watcad.document import sample_document
from watcad.partfile import _decode
from watcad.storage import read_part
from watcad.ui import ViewerWindow


def wait_until(done, window):
    until = perf_counter() + 90
    while not done():
        if perf_counter() > until or (window.panel and window.panel.error.text()):
            raise RuntimeError(window.statusBar().currentMessage() or "Preview timed out.")
        QTest.qWait(2)
    QApplication.processEvents()


def run_tool(window, kind, inputs, field, expected, repeats=5, *, tangent=False):
    previews, commits = [], []
    for n in range(repeats):
        for key in inputs:
            window.part_selection.pick(key, toggle=True)
        window.start_geometry(kind)
        command = window.geometry_command
        if tangent:
            method = window.panel.method
            method.setCurrentIndex(method.findData("multiple"))
            propagation = window.panel.fields["propagation"]
            propagation.setCurrentIndex(propagation.findData("tangent"))
        start = perf_counter()
        wait_until(lambda: command.preview is not None, window)
        preview = perf_counter()
        window.panel.ok.click()
        wait_until(lambda: window.panel is None and not window.busy, window)
        end = perf_counter()
        item = window.history.document.geometry_features[-1]
        result = window.history.snapshot["geometries"][item["id"]]
        tolerance = 1.e-4 if kind == "Extract" else 1.e-6
        if item["kind"] != kind or not isclose(result[field], expected, abs_tol=tolerance):
            raise RuntimeError(f"Expected {kind} {field} {expected}, got {item['kind']} {result.get(field)}.")
        previews.append(1000 * (preview - start))
        commits.append(1000 * (end - preview))
        if n + 1 < repeats:
            # Keep the original generation in the adjacent Undo entry.
            window.undo()
    label = kind + (" (Tangent continuity)" if tangent else "")
    print(f"{label}   preview {median(previews):.1f} ms   OK {median(commits):.1f} ms   n={repeats}", flush=True)
    return "geometry", item["id"]


def main():
    app = QApplication(["watcad-shape-benchmark"])
    window = ViewerWindow()
    window.show()
    path = Path(__file__).resolve().parents[1] / "docs/m24/Plate R1.watPart"
    try:
        for name, doc in [("Four-hole sample", sample_document()), (path.name, _decode(read_part(path)[0]))]:
            print(name, flush=True)
            corners = [[0, 0, 14], [100, 0, 14], [100, 60, 14], [0, 60, 14]]
            lines = [("geometry", doc.add_geometry("Line", method="two_points", points=[a, b])["id"])
                     for a, b in zip(corners, corners[1:] + corners[:1])]
            window._reset(doc)
            wait_until(lambda: not window.busy, window)
            window.viewport.fit()
            # Both fixtures have a single solid. Rounding changes face indices
            # and the remaining planar area, including the four inner rims.
            faces = window.history.snapshot["bodies"][0]["measure_items"]["face"]
            top = max((i for i, face in enumerate(faces)
                       if face.get("kind") == "plane" and face["normal"][2] > .99),
                      key=lambda i: faces[i]["area"])
            run_tool(window, "Extract", [("face", top)], "area", faces[top]["area"])
            window.undo()
            if name == path.name:
                # All 35 faces on this rounded sample belong to one tangent chain.
                total = sum(face["area"] for face in faces)
                run_tool(window, "Extract", [("face", top)], "area", total, tangent=True)
                window.undo()
            joined = run_tool(window, "Join", lines, "length", 320)
            run_tool(window, "Fill", [joined], "area", 6000)
            window.undo()
            window.undo()
    finally:
        # This benchmark owns only disposable, in-memory drafts.
        window.confirm_discard = lambda: True
        window.files.confirm_modified = lambda keys: []
        window.close()
        app.processEvents()


if __name__ == "__main__":
    main()
