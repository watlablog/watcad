"""Regenerate the solved gallery example with the gui and sim extras installed.

Run .venv/bin/python tools/beam_simulation_sample.py from the repository.
Pass --reuse-solution to refresh only the script and plot from the existing studies.
The existing Cantilever Beam Part stays unchanged.
"""
import argparse
from math import isclose
from pathlib import Path
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import perf_counter
from uuid import uuid4

from PySide6.QtCore import QCoreApplication

from watcad import partfile
from watcad.pyscript.figures import read_figures
from watcad.pyscript.records import Reference
from watcad.pyscript.snapshot import Snapshot, plot_bytes, read_report
from watcad.sim import SimulationDocument, StaticStudy
from watcad.sim.compute import ComputeQueue
from watcad.sim.storage import read_sim, write_sim


BASICS = Path(__file__).resolve().parents[1] / "src/watcad/assets/samples/basics"
PART = BASICS / "Cantilever Beam.watPart"
OUTPUT = BASICS / "Cantilever Bending.watSim"
PLOT = Path(__file__).resolve().parents[1] / "docs/assets/tutorials/analysis-cantilever/python-comparison.png"
SCRIPT = Path(__file__).with_name("beam_deflection_comparison.py")
TITLE = "Beam Deflection Comparison"


def add_comparison(doc, history):
    """Run only the checked-in example, never the contents of an opened document."""
    source = SCRIPT.read_text(encoding="utf-8")
    refs = (Reference("beam", "body:0", history.session.document_id),
            Reference("study_100", "case:" + doc.cases[0]["id"], numerical=True),
            Reference("study_50", "case:" + doc.cases[1]["id"], numerical=True))
    inputs = Snapshot.capture(doc, refs, history=history)
    with TemporaryDirectory(prefix="watcad-beam-") as tmp:
        folder = Path(tmp)
        inputs.prepare(folder)
        start = perf_counter()
        run = subprocess.run([sys.executable, "-I", "-u", "-X", "utf8", "-m",
                              "watcad.pyscript.worker", str(folder)],
                             input=source, cwd=folder, stdout=subprocess.PIPE, encoding="utf-8", check=True)
        elapsed = perf_counter() - start
        print(run.stdout, end="")
        image, = read_figures(folder)
        saved = inputs.saved(source, read_report(folder), run.stdout, plot_bytes([image]), elapsed)
    if len(saved.values) != 6:
        raise RuntimeError("Expected two tip displacement comparisons.")
    existing = next((s for s in doc.scripts.items.values() if s.kind == "script" and s.name == TITLE), None)
    if existing:
        uid = existing.uid
        doc.scripts.edit(uid, source=source, references=refs, keep_results=True, result=saved)
    else:
        uid = doc.scripts.add_script(doc.scripts.add_folder(), TITLE, source,
                                     "Compare centerline Uz with Euler–Bernoulli theory for both loads.",
                                     references=refs, keep_results=True, result=saved)
    doc.commit()
    return uid, image


def solve(history):
    app = QCoreApplication([])
    doc = SimulationDocument(history)
    for name, x in (("Fixed end", 0.), ("Free end", 200.)):
        face, = [f for f in doc.part.faces if isclose(f.center_mm[0], x, abs_tol=1e-6)]
        doc.part.define_group(name, [face])
    for load in (100, 50):
        study = StaticStudy(doc.part, f"Beam · {load} N")
        study.mesh.set_global(size_mm=5., order=2, geometry="straight")
        study.clamp("Fixed end")
        study.force("Free end", [0., 0., -load])
        case = doc.import_study(study.to_dict())
        case["loads"][0]["name"] = "Distributed Force.1"
    doc.active_id = doc.cases[0]["id"]
    doc.commit()
    doc.view.update(mode="results", field="Displacement [mm]", reference=True, camera=dict(
        position=[350., 260., 255.], up=[-.40824829, -.40824829, .81649658],
        focal_point=[100., 10., 5.], rotation_center=[100., 10., 5.], parallel_scale=96.))

    queue = ComputeQueue()
    queue.progress.connect(lambda index, total, stage: print(f"{index}/{total}  {stage}"))
    queue.finished.connect(app.quit)
    queue.start(doc, history, [case["id"] for case in doc.cases])
    app.exec()
    if doc.errors or len(doc.results) != 2:
        raise RuntimeError(f"Beam calculation failed. {doc.errors}")
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse-solution", action="store_true")
    history, _ = partfile.load_history(PART)
    if parser.parse_args().reuse_solution:
        doc, source = read_sim(OUTPUT)
        if source != PART or doc.bind(history):
            raise RuntimeError("The sample no longer matches its reference Part.")
    else:
        doc = solve(history)
    uid, image = add_comparison(doc, history)

    # Stage in the destination directory to preserve the relative Part link.
    with (NamedTemporaryFile(dir=BASICS, suffix=".watSim", delete_on_close=False) as tmp,
          NamedTemporaryFile(dir=PLOT.parent, suffix=".png", delete_on_close=False) as plot):
        tmp.close()
        plot.close()
        path = Path(tmp.name)
        write_sim(path, doc, PART, doc.source, doc.document_id or str(uuid4()))
        saved, source = read_sim(path)
        if source != PART or saved.bind(history) or len(saved.meshes) != 1:
            raise RuntimeError("Unexpected Part or mesh in the saved sample.")
        for case, load in zip(saved.cases, (100, 50), strict=True):
            result = saved.results[case["id"]]
            reaction = result.arrays["reaction_N"].sum(axis=0)[2]
            if saved.status(case) != "Up to date" or not isclose(reaction, load, rel_tol=1e-6):
                raise RuntimeError(f"Check the saved inputs and reactions for {case['name']}.")
        script = saved.scripts.items[uid]
        snapshot = Snapshot.capture(saved, script.references, history=history, numerical=False)
        if snapshot.status(script.source, script.result) != "Up to date" or not image.save(plot.name):
            raise RuntimeError("Check the script bindings and saved comparison plot.")
        path.chmod(0o644)
        Path(plot.name).chmod(0o644)
        path.replace(OUTPUT)
        Path(plot.name).replace(PLOT)


if __name__ == "__main__":
    main()
