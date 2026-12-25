"""Regenerate the solved gallery example with the gui and sim extras installed.

Run .venv/bin/python tools/beam_simulation_sample.py from the repository.
The existing Cantilever Beam Part stays unchanged.
"""
from math import isclose
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

from PySide6.QtCore import QCoreApplication

from watcad import partfile
from watcad.sim import SimulationDocument, StaticStudy
from watcad.sim.compute import ComputeQueue
from watcad.sim.storage import read_sim, write_sim


BASICS = Path(__file__).resolve().parents[1] / "src/watcad/assets/samples/basics"
PART = BASICS / "Cantilever Beam.watPart"
OUTPUT = BASICS / "Cantilever Bending.watSim"


def main():
    app = QCoreApplication([])
    history, _ = partfile.load_history(PART)
    doc = SimulationDocument(history)
    for name, x in (("Fixed end", 0.), ("Free end", 200.)):
        face, = [f for f in doc.part.faces if isclose(f.center_mm[0], x, abs_tol=1e-6)]
        doc.part.define_group(name, [face])
    for load in (100, 50):
        study = StaticStudy(doc.part, f"Beam · {load} N")
        study.set_mesh(5.)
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

    # Stage in the destination directory to preserve the relative Part link.
    with NamedTemporaryFile(dir=BASICS, suffix=".watSim", delete_on_close=False) as tmp:
        tmp.close()
        path = Path(tmp.name)
        write_sim(path, doc, PART, doc.source, str(uuid4()))
        saved, source = read_sim(path)
        if source != PART or saved.bind(history) or len(saved.meshes) != 1:
            raise RuntimeError("Unexpected Part or mesh in the saved sample.")
        for case, load in zip(saved.cases, (100, 50), strict=True):
            result = saved.results[case["id"]]
            reaction = result.arrays["reaction_N"].sum(axis=0)[2]
            if saved.status(case) != "Up to date" or not isclose(reaction, load, rel_tol=1e-6):
                raise RuntimeError(f"Check the saved inputs and reactions for {case['name']}.")
        path.chmod(0o644)
        path.replace(OUTPUT)


if __name__ == "__main__":
    main()
