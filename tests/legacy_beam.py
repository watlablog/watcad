"""Construct the v1 definitions around the original straight mesh and solved arrays."""

from contextlib import closing
import json
import shutil
import sqlite3

from watcad.samples import BEAM_SIMULATION, ROOT


def legacy_beam(directory):
    # Reconstruct the original beam before mesh specifications and result queries.
    path = directory / "Beam v1.watSim"
    part = ROOT / "basics/Cantilever Beam.watPart"
    shutil.copyfile(part, directory / part.name)
    shutil.copyfile(BEAM_SIMULATION.path, path)
    with closing(sqlite3.connect(path)) as db, db:
        data = json.loads(db.execute("SELECT definitions FROM document").fetchone()[0])
        if data["version"] != 1:
            specs = {s["id"]: s["settings"] for s in data["specs"]}
            for case in data["cases"]:
                settings = specs[case["mesh"]["id"]]
                assert settings["order"] == 2 and settings["geometry"] == "straight"
                case["mesh"] = {"size_mm": settings["size_mm"], "order": 2}
                queries = case.pop("evaluations", [])
                expected = ["probe", "path"] if case["id"] == data["active_id"] else []
                assert [q["type"] for q in queries] == expected
            data = {k: data[k] for k in ("source", "cases", "groups", "active_id", "view", "reference")}
            data["version"] = 1
            db.execute("UPDATE document SET definitions=?", (json.dumps(data),))
        for table in ("asset_usages", "markdown_bindings", "markdown_documents", "markdown_folders",
                      "capture_views", "assets", "asset_chunks", "asset_blobs",
                      "python_plot_chunks", "python_plots", "python_values", "python_results",
                      "python_references", "python_scripts", "python_folders"):
            db.execute(f"DROP TABLE IF EXISTS {table}")
        db.execute("PRAGMA user_version=1")
    return path
