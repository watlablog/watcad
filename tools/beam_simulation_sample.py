"""Build the three successive beam tutorials with the gui and sim extras installed.

Run .venv/bin/python tools/beam_simulation_sample.py from the repository.
Pass --reuse-solution to reuse both solved cases from Cantilever Bending.
The existing Cantilever Beam Part stays unchanged.
"""
import argparse
from contextlib import ExitStack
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
from watcad.pyscript.library import ScriptLibrary
from watcad.pyscript.records import Reference
from watcad.pyscript.snapshot import Snapshot, plot_bytes, read_report
from watcad.reports.library import Binding, Library
from watcad.reports.references import Resolver
from watcad.samples import BEAM_PYTHON, BEAM_REPORT, BEAM_SIMULATION
from watcad.sim import SimulationDocument, StaticStudy
from watcad.sim.compute import ComputeQueue
from watcad.sim.evaluations import evaluate
from watcad.sim.storage import read_sim, write_sim


OUTPUT = BEAM_SIMULATION.path
PART = OUTPUT.with_name("Cantilever Beam.watPart")
PLOT = Path(__file__).resolve().parents[1] / "docs/assets/tutorials/analysis-cantilever/python-comparison.png"
SCRIPT = Path(__file__).with_name("beam_deflection_comparison.py")
TITLE = BEAM_PYTHON.title
REPORT = BEAM_REPORT.title
MARKDOWN = r"""# 片持ち梁の静解析

**検討項目**　高さ 10 mm の梁は、100 N の荷重でたわみの条件を満たすか。

この例では、100 N を加えたときの自由端中央のたわみの大きさ
$|u_z(L)|$ が 0.5 mm 以下であることを仮の設計条件とする。
50 N のケースは、荷重とたわみの比例関係を確かめるために用いる。

## 解析モデルと境界条件

左端面を完全固定し、右端面に負の Z 方向の分布力を加えた。
初期モデルは長さ 200 mm、幅 20 mm、高さ 10 mm の SS400 製の角棒である。
比較する 2 ケースの初期荷重は 100 N と 50 N とした。

{{ captures["boundary_conditions"] }}{width=88% align=center alt="固定端と荷重端" caption="図 1　固定条件と分布力の向き（ケース A）"}

## 梁理論による見積り

梁の長さを $L$、幅を $b$、高さを $h$、ヤング率を $E$ とする。
断面二次モーメント $I$ と自由端の変位 $u_z(L)$ は次式で求める。
荷重成分 $F_z$ は負で、下向きのたわみも負となる。

$$
I = \frac{bh^3}{12}, \qquad u_z(L)=\frac{F_z L^3}{3 E I}
$$

## 有限要素法との比較

{{ captures["displacement_z"] }}{width=90% align=center alt="変位の Z 成分" caption="図 2　Z 方向変位の分布（ケース A）"}

自由端の中央で変位の Z 成分を比較した。差は理論値に対する相対誤差の絶対値である。

| ケース（初期荷重） | 梁理論 [mm] | FEM [mm] | 差 [%] |
|:---|---:|---:|---:|
| A（100 N） | {{ beam.values.theory_100N:.6f }} | {{ beam.values.fem_100N:.6f }} | {{ beam.values.error_100N:.3f }} |
| B（50 N） | {{ beam.values.theory_50N:.6f }} | {{ beam.values.fem_50N:.6f }} | {{ beam.values.error_50N:.3f }} |

## たわみ分布と考察

{{ beam.figures["deflection"] }}{width=95% align=center alt="たわみ曲線" caption="図 3　中心線上 101 点の比較。実線は梁理論、記号は 5 点ごとの FEM 値。"}

線形静解析では、ほかの条件を保って荷重を半分にすると変位も半分になる。
初期モデルでは両ケースとも理論値と FEM 値の差が 1% 未満だった。

## 設計判断と次の案

**高さ 10 mm は不採用。** 100 N でのたわみの大きさは FEM で約 0.776 mm となり、
仮の上限 0.5 mm を超えた。50 N では上限を下回るが、必要な荷重は 100 N である。

長さ・幅・材料を保ち、高さを 20 mm にする案を次に検討する。
断面二次モーメントは 8 倍となり、梁理論ではたわみの大きさが 1/8 になる。
質量も 2 倍になるため、再解析でたわみを確認し、質量の増加も考慮して採否を決める。
"""


def prepare_simulation(doc):
    """S01 ends with two studies, one shared mesh and a probe and path on the first study."""
    doc.scripts = ScriptLibrary()
    doc.reports = Library()
    first, second = doc.cases
    doc.active_id = first["id"]
    first["evaluations"] = [
        dict(id=str(uuid4()), type="probe", name="Probe.1", field="displacement_z", axes=None,
             point=[200., 10., 5.], visible=False),
        dict(id=str(uuid4()), type="path", name="Path.1", field="displacement_z", axes=None,
             shape="line", start=[0., 10., 5.], end=[200., 10., 5.], samples=101, visible=False),
    ]
    second["evaluations"] = []
    # Importing independent studies can create separate definitions for the same mesh.
    shared = doc.specs[0]
    for duplicate in doc.specs[1:]:
        if duplicate["settings"] != shared["settings"]:
            raise RuntimeError("The two beam studies must use the same mesh settings.")
        doc.delete_mesh(duplicate["id"], replacement=shared["id"])
    doc.commit()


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
    uid = doc.scripts.add_script(doc.scripts.add_folder(), TITLE, source,
                                 "Compare centerline Uz with Euler–Bernoulli theory for both loads.",
                                 references=refs, keep_results=True, result=saved)
    doc.commit()
    return uid, image


def add_report(doc, script_id):
    """The two captured images and the retained plot have different owners."""
    from watcad.reports.capture import sample_capture

    reports = doc.reports
    case_id = doc.cases[0]["id"]
    bindings = [Binding("beam", "script", script_id)]
    for mode, alias in (("setup", "boundary_conditions"), ("results", "displacement_z")):
        capture = sample_capture(doc, case_id, mode, alias)
        bindings.append(Binding(alias, "capture", capture.uid))
    uid = reports.add_document(reports.add_folder(), REPORT, MARKDOWN, bindings=bindings)
    doc.commit()
    return uid


def check_report(doc, uid):
    from watcad.reports.capture import capture_status
    from watcad.reports.images import decode
    from watcad.reports.render import expressions

    entry = doc.reports.items[uid]
    states = {k: capture_status(doc, c) for k, c in doc.reports.captures.items()}
    resolve = Resolver(doc.reports, entry, doc.scripts, states)
    if len(states) != 2 or resolve.status() != "Up to date":
        raise RuntimeError("Check saved report references.")
    outputs = [resolve(expr) for expr in expressions(entry.source)]
    if sum(bool(item.text) for item in outputs) != 6 or sum(bool(item.image) for item in outputs) != 3:
        raise RuntimeError("Expected six scalar comparisons and three figures.")
    for item in outputs:
        if item.image:
            decode(item.image())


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


def write_stage(path, doc, history, document_id, script_id=None, report_id=None):
    write_sim(path, doc, PART, doc.source, document_id)
    saved, source = read_sim(path)
    if source != PART or saved.bind(history) or len(saved.meshes) != 1 or len(saved.specs) != 1:
        raise RuntimeError("Unexpected Part or mesh in the saved sample.")
    for case, load in zip(saved.cases, (100, 50), strict=True):
        result = saved.results[case["id"]]
        reaction = result.arrays["reaction_N"].sum(axis=0)[2]
        if saved.status(case) != "Up to date" or not isclose(reaction, load, rel_tol=1e-6):
            raise RuntimeError(f"Check the saved inputs and reactions for {case['name']}.")
    result = saved.results[saved.active_id]
    probe, line = (evaluate(result, row) for row in saved.active["evaluations"])
    tip = probe["displacement_z"][0]
    if not line["valid"].all() or not isclose(tip, line["displacement_z"][-1]):
        raise RuntimeError("Check the probe and the centerline at the free end.")
    if bool(saved.scripts) != bool(script_id) or bool(saved.reports) != bool(report_id):
        raise RuntimeError("Unexpected script or report in the saved sample.")
    if script_id:
        script = saved.scripts.items[script_id]
        snapshot = Snapshot.capture(saved, script.references, history=history, numerical=False)
        if (snapshot.status(script.source, script.result) != "Up to date"
                or not isclose(tip, script.result.values[1][1])):
            raise RuntimeError("Check the script bindings and saved comparison plot.")
    if report_id:
        check_report(saved, report_id)
    return saved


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
    # Stage beside each destination to preserve the relative Part link. Publish only
    # after verifying all three documents and the tutorial figure.
    with ExitStack() as stack:
        staged = {}

        def stage(destination):
            tmp = stack.enter_context(NamedTemporaryFile(dir=destination.parent, suffix=destination.suffix,
                                                         delete_on_close=False))
            tmp.close()
            staged[destination] = Path(tmp.name)
            return staged[destination]

        prepare_simulation(doc)
        # Run against the verified S01 revision so the saved run records its actual input.
        doc = write_stage(stage(OUTPUT), doc, history, doc.document_id or str(uuid4()))
        uid, image = add_comparison(doc, history)
        write_stage(stage(BEAM_PYTHON.path), doc, history, str(uuid4()), uid)
        if not image.save(str(stage(PLOT))):
            raise RuntimeError("Could not save the tutorial plot.")
        report_id = add_report(doc, uid)
        write_stage(stage(BEAM_REPORT.path), doc, history, str(uuid4()), uid, report_id)
        for destination, path in staged.items():
            path.chmod(0o644)
            path.replace(destination)


if __name__ == "__main__":
    main()
