"""Exercise an installed wheel and exchange editable documents with the peer OS.

The release workflow authenticates each artifact before handing us its directory.
Only create runs Python, using reviewed code from the checkout and local samples.
"""
import argparse
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import watcad
from watcad import partfile, productfile, samples
from watcad.assembly import solve_product
from watcad.productlinks import Catalog, Reference
from watcad.pyscript.figures import read_figures
from watcad.pyscript.snapshot import Snapshot, plot_bytes, read_report
from watcad.reports.export import export_html
from watcad.reports.references import Resolver
from watcad.sim.evaluations import evaluate
from watcad.sim.pair import open_sim, save_pair


# -I keeps both the checkout and the artifact directory off the import path.
TOOLS = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("compatibility", TOOLS / "compatibility.py")
parts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(parts)
require = parts.require

PEER = {"macos": "linux", "linux": "macos"}
PRODUCT = "Assembly.watProduct"
COMPONENTS = ("Plate.watPart", "Bolt.watPart")
SIM = "Cantilever Beam Report.watSim"
BEAM = "Cantilever Beam.watPart"
DOCUMENTS = (PRODUCT, *COMPONENTS, SIM, BEAM)
CHECKS = ["product", "simulation", "python", "markdown"]
SCRIPT = TOOLS.parent / "beam_deflection_comparison.py"


def product(folder, origin, *, edited, save=False):
    path = folder / PRODUCT
    history, view = productfile.read_product(path)
    doc = history.document
    # Load only the two local files, never arbitrary paths supplied by a Product.
    catalog = Catalog()
    for name in COMPONENTS:
        catalog.register(Reference.capture(*partfile.load_history(folder / name)))
    resolved = catalog.resolve(doc, history.session.document_id)
    require(not resolved.errors and not resolved.stale and len(resolved.visible) == 5
            and len(doc.constraints) == 9, "Broken assembly references or constraints")
    solved, warnings, freedom = solve_product(doc, resolved.parts)
    require(not warnings and solved == doc and sorted(freedom.values()) == [0, 1, 1, 1, 1],
            "Bolted Plate must have four independently rotating bolts")
    name = f"Plate.1 ({origin})"
    rotation = [.8, .6, 0., 0.]  # rotate one bolt about its free axis
    if save:
        draft = history.draft()
        if edited:
            draft.nodes[-1]["pose"][3:] = rotation
        else:
            draft.rename(doc.nodes[0]["id"], name)
        require(history.commit(draft), "Product edit had no effect")
        productfile.save_candidate(history, path, view, history.session.stamp)
    else:
        require(doc.nodes[0]["name"] == name, "Product origin changed")
        parts.near(doc.nodes[-1]["pose"], [90., 50., 14., *(rotation if edited else [1., 0., 0., 0.])])
    return history.session.document_id


def run_example(snapshot, script):
    source = SCRIPT.read_text(encoding="utf-8")
    require(script.source == source, "Unexpected Python sample source")
    with TemporaryDirectory() as folder:
        ipc = Path(folder)
        snapshot.prepare(ipc)
        start = time.monotonic()
        environment = dict(PATH=os.defpath, MPLBACKEND="Agg", MPLCONFIGDIR=folder, XDG_CACHE_HOME=folder,
                           OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
        lib = Path(sys.base_prefix).resolve() / "lib"
        if sys.platform == "linux" and (lib / "libpython3.12.so.1.0").is_file():
            environment["LD_LIBRARY_PATH"] = str(lib)
        worker = subprocess.run(
            [sys.executable, "-IB", "-X", "utf8", "-m", "watcad.pyscript.worker", folder],
            input=source, encoding="utf-8", cwd=folder, stdout=subprocess.PIPE,
            env=environment,
            check=True, timeout=90,
        )
        require((ipc / "status").read_bytes() == bytes(4), "Incomplete script run")
        return snapshot.saved(source, read_report(ipc), worker.stdout,
                              plot_bytes(read_figures(ipc)), time.monotonic() - start)


def check_beam(doc, script, page, edited):
    first, second = doc.cases
    require(all(doc.status(c) == "Up to date" for c in doc.cases)
            and len(doc.meshes) == 1 and first["mesh_id"] == second["mesh_id"],
            "Stale study or lost shared mesh")
    point, line = first["evaluations"]
    result = doc.results[first["id"]]
    tip = evaluate(result, point)["displacement_z"][0]
    path = evaluate(result, line)
    require(line["samples"] == (51 if edited else 101) and path["valid"].all()
            and math.isclose(tip, -.775671, abs_tol=1e-6)
            and math.isclose(path["displacement_z"][-1], tip), "Incorrect Probe or Path")
    require(script.keep_results and len(script.result.values) == 6 and len(script.result.plots) == 1,
            "Missing Python results")
    for i, (case, force) in enumerate(zip(doc.cases, (100, 50), strict=True)):
        saved = doc.results[case["id"]]
        displacement = saved.probe([200, 10, 5])["displacement_z"]
        require(case["loads"][0]["vector_N"] == [0, 0, -force]
                and math.isclose(displacement, tip * force / 100)
                and math.isclose(script.result.values[3*i+1][1], displacement)
                and f"{displacement:.6f}" in script.result.output,
                "Python output differs from the solved beam")
    with TemporaryDirectory() as folder:
        target = Path(folder) / "beam.html"
        resolver = Resolver(doc.reports, page, doc.scripts)
        export_html(target, page.source, resolver, allow_errors=False)
        html = target.read_text(encoding="utf-8")
        require("<svg " in html and html.count("data:image/") == 3 and "<table>" in html
                and f"{tip:.6f}" in html and f"{tip / 2:.6f}" in html,
                "Missing equation, capture, plot or values in the offline report")


def retained_results(doc, script):
    """Fingerprint saved data, never native recalculations or the rendered HTML."""
    def arrays(fields):
        return {key: (a.dtype.str, a.shape, sha256(a.tobytes()).hexdigest())
                for key, a in fields.items() if key != "quality"}

    result = script.result
    plots = [(w, h, sha256(pixels).hexdigest()) for w, h, pixels in result.plots]
    return parts.digest({
        "mesh": {key: arrays(mesh) for key, mesh in doc.meshes.items()},
        "solutions": {key: arrays(solution.arrays) for key, solution in doc.results.items()},
        "python": [script.source, result.metadata, result.values, result.output, plots],
    })


def simulation(folder, origin, *, edited, save=False):
    doc, link = open_sim(folder / SIM)
    require(link == folder / BEAM, "Unexpected beam link")
    history, view = partfile.load_history(link)
    source = doc.source.copy()
    require(not doc.bind(history) and doc.source == source, "Beam reference changed")
    script, = (s for s in doc.scripts.items.values() if s.kind == "script")
    page, = (s for s in doc.reports.items.values() if s.kind == "document")
    snapshot = Snapshot.capture(doc, script.references, history=history)
    require(snapshot.status(script.source, script.result) in {"Up to date", "Environment Mismatch"}
            and len(snapshot.results) == 2, "Stale or broken Python references")
    creation = f"\n\nCreated on {origin}."
    amendment = f" Edited on {PEER[origin]}."
    if save:
        if edited:
            # Change only the sampling resolution. The physical inputs and both solves stay valid.
            doc.cases[0]["evaluations"][1]["samples"] = 51
        else:
            doc.scripts.edit(script.uid, result=run_example(snapshot, script))
        doc.reports.edit(page.uid, source=page.source + (amendment if edited else creation))
        require(doc.commit(), "Simulation edit had no effect")
        save_pair(history, doc, link, doc.path, view, history.session.stamp, doc.stamp)
    else:
        require(page.source.endswith(creation + (amendment if edited else "")), "Incorrect report revision")
        check_beam(doc, script, page, edited)
    return {"id": doc.document_id, "part": source["document_id"],
            "script": script.uid, "report": page.uid,
            "retained_sha256": retained_results(doc, doc.scripts.items[script.uid])}


def documents(folder, origin, *, edited, expected=None):
    hashes = {name: sha256((folder / name).read_bytes()).hexdigest() for name in DOCUMENTS}
    if expected is not None:
        require(hashes == expected["sha256"], "Corrupt peer documents")
    return {"product": product(folder, origin, edited=edited),
            "simulation": simulation(folder, origin, edited=edited), "sha256": hashes}


def previous(source, stage, host, origin, kernel):
    require(source is not None and source.is_dir(), "Missing peer input folder")
    for name in ("smoke.json", *DOCUMENTS):
        path = source / name
        require(path.is_file() and not path.is_symlink(), f"Missing input {name}")
    data = json.loads((source / "smoke.json").read_text(encoding="utf-8"))
    require(data["stage"] == ("create" if stage == "edit" else "edit")
            and data["platform"] == PEER[host] and data["origin"] == origin
            and data["kernel_commit"] == kernel and data["checks"] == CHECKS
            and set(data["models"]) == set(parts.TOPOLOGY), "Unexpected peer or incomplete smoke results")
    require(documents(source, origin, edited=stage == "check", expected=data["documents"]) == data["documents"],
            "Unexpected peer documents")
    return data


def run(stage, host, output, source=None):
    require((stage == "create") == (source is None), "Expected peer input only for edit and check")
    output.mkdir(parents=True, exist_ok=True)
    require(not any(output.iterdir()), "Use an empty output folder")
    origin = PEER[host] if stage == "edit" else host
    kernel = parts._watcad_native.kernel_commit
    report = dict(stage=stage, platform=host, origin=origin, checks=CHECKS, kernel_commit=kernel)
    if source is not None:
        data = previous(source, stage, host, origin, kernel)
    if stage == "check":
        parts.check(source, origin, data["models"])
        passed = [dict(origin=host, editor=PEER[host], model=model) for model in parts.TOPOLOGY]
        report.update(count=len(passed), passed=passed, documents=data["documents"])
    else:
        if stage == "create":
            report["models"] = parts.create(output, origin)
            folder = samples.BEAM_REPORT.path.parent
        else:
            report["models"] = parts.edit(source, output, origin, data["models"])
            folder = source
        for name in DOCUMENTS:
            shutil.copyfile(folder / name, output / name)
        edited = stage == "edit"
        assembly = product(output, origin, edited=edited, save=True)
        study = simulation(output, origin, edited=edited, save=True)
        saved = documents(output, origin, edited=edited)
        require(saved["product"] == assembly and saved["simulation"] == study, "Identity changed on save")
        report["documents"] = saved
    (output / "smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"PASS {stage} on {host} (origin {origin}): {', '.join((*parts.TOPOLOGY, *CHECKS))}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("create", "edit", "check"))
    parser.add_argument("--platform", required=True, choices=PEER)
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(parts.HOSTS.get(platform.system()) == args.platform, "Incorrect runner OS")
    expected = {"arm64", "aarch64"} if args.platform == "macos" else {"amd64", "x86_64"}
    require(platform.machine().lower() in expected, "Incorrect runner architecture")
    package = Path(watcad.__file__).resolve().parent
    require(sys.flags.isolated and package.is_relative_to(Path(sys.prefix).resolve())
            and Path(parts._watcad_native.__file__).resolve().parent == package,
            "Use python -IB with a non-editable WATCAD wheel")
    run(args.stage, args.platform, args.output.resolve(), args.input.resolve() if args.input else None)


if __name__ == "__main__":
    main()
