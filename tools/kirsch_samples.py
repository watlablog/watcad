"""Build and verify solved, independently editable Kirsch gallery documents.

Run .venv/bin/python tools/kirsch_samples.py with the gui and sim extras.
Pass --rebuild-parts to regenerate the two matching native CAD histories too.
Then run tools/sample_assets.py --kirsch-only to capture the four thumbnails.
"""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import numpy as np
from PySide6.QtCore import QCoreApplication

from watcad import partfile
from watcad.sim import SimulationDocument
from watcad.sim.compute import ComputeQueue
from watcad.sim.evaluations import evaluate
from watcad.sim.storage import read_sim, write_sim
from watcad.verification.models import PLATES, build_plate, camera, plate


def _inspections(quarter):
    def item(kind, name, field, **params):
        return dict(id=str(uuid4()), type=kind, name=name, field=field,
                    visible=False, axes=None, **params)

    arc = dict(shape="arc", start_deg=0., end_deg=90.) if quarter else dict(shape="circle")
    return [
        item("probe", "Probe.1", "stress_xx", point=[0., 10., 0.]),
        item("path", "Path A · Hole", "hoop_stress", **arc, center=[0., 0., 0.],
             normal=[0., 0., 1.], radius=5., samples=91 if quarter else 361, surface=True),
        item("path", "Path B · Y", "stress_xx", shape="line", start=[0., 5., 0.],
             end=[0., 50., 0.], samples=101),
        item("path", "Path C · X", "stress_yy", shape="line", start=[5., 0., 0.],
             end=[100., 0., 0.], samples=101),
    ]


def _solve(app, source, quarter):
    history, _ = partfile.load_history(source)
    doc = SimulationDocument(history)
    for exact in ([False, True] if quarter else [False]):
        study = plate(doc.part, quarter, exact=exact, size=6., divisions=32)
        case = doc.import_study(study.to_dict())
        case["evaluations"] = _inspections(quarter)
    if quarter:
        doc.delete_mesh(doc.cases[1]["mesh_id"], replacement=doc.cases[0]["mesh_id"])
    doc.active_id = doc.cases[0]["id"]
    doc.commit()
    doc.view.update(mode="results", field="Von Mises [MPa]", scale=1., reference=False,
                    camera=camera(quarter))
    queue = ComputeQueue()
    queue.progress.connect(lambda index, total, stage: print(f"{index}/{total}  {stage}", flush=True))
    queue.finished.connect(app.quit)
    queue.start(doc, history, [case["id"] for case in doc.cases])
    app.exec()
    if doc.errors or len(doc.results) != len(doc.cases):
        raise RuntimeError(f"Kirsch calculation failed. {doc.errors}")
    return history, doc


def generate(app, directory, quarter, rebuild):
    # Keep the sibling reference relative, including after relocation.
    part = PLATES[quarter]
    source = build_plate(directory, quarter) if rebuild else part
    history, doc = _solve(app, source, quarter)
    output = part.with_name("Kirsch Tension Quarter.watSim" if quarter else "Kirsch Tension.watSim")
    path = Path(directory) / output.name if rebuild else output
    with TemporaryDirectory(dir=directory) as check:
        # Stage siblings as a pair and test them before publishing either file.
        folder = Path(check)
        linked = folder / source.name
        linked.write_bytes(source.read_bytes())
        staged = folder / output.name
        write_sim(staged, doc, linked, doc.source, str(uuid4()))
        saved, ref = read_sim(staged)
        if ref != linked or saved.bind(history) or len(saved.meshes) != 1:
            raise RuntimeError("Unexpected Part or mesh in the saved sample.")
        for case in saved.cases:
            result = saved.results[case["id"]]
            vals = evaluate(result, case["evaluations"][1])
            if (saved.status(case) != "Up to date" or not vals["valid"].all()
                    or not np.all(np.isfinite(vals["hoop_stress"]))):
                raise RuntimeError(f"Check the saved result of {case['name']}.")
            print(case["name"], result.metrics["dofs"], "DOFs, peak hoop stress",
                  float(vals["hoop_stress"].max()), "MPa")
        staged.chmod(0o644)
        staged.replace(path)
    if rebuild:
        source.chmod(0o644)
        source.replace(part)
        path.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild-parts", action="store_true")
    args = parser.parse_args()
    app = QCoreApplication([])
    for quarter in (False, True):
        with TemporaryDirectory(dir=PLATES[quarter].parent) as staging:
            generate(app, Path(staging), quarter, args.rebuild_parts)


if __name__ == "__main__":
    main()
