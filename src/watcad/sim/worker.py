"""Private worker entry point. Never reuse the Gmsh global state between studies."""
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

from .. import materials
from .part import load_part
from .result import Result, read_mesh, write_mesh
from .study import StaticStudy, write_json


def compute(path, folder, *, snapshot=False, mesh_only=False, reuse=False, max_dofs=None):
    try:
        if not reuse:
            import gmsh
        if not mesh_only:
            import skfem
    except (ImportError, OSError) as exc:
        raise RuntimeError("Simulation dependencies unavailable. Run python -m pip check and verify "
                           f"system libraries (including GLU on Linux). {exc}") from exc
    from .meshing import generate_mesh
    from .solver import solve_mesh
    started = perf_counter()
    print("Reading PartBody and checking the saved revision")
    request = json.loads((folder / "study.json").read_text(encoding="utf-8"))
    part = load_part(path)
    # A private .watPart snapshot has a temporary filename and save revision.
    # It retains the actual Part and geometry identities, including before first save.
    source = request["source"]
    fields = ("document_id", "model_revision") if snapshot else part.source.keys()
    if any(source[k] != part.source[k] for k in fields):
        raise ValueError("The Part changed during setup. Reload it and check the study.")
    if not hasattr(part.context, "analysis_surface"):
        raise RuntimeError("Reinstall the WATCAD wheel or rebuild the analysis extension "
                           "with uv sync --locked --reinstall-package watcad.")
    study = StaticStudy.from_dict(part, request)
    material = study.material or part.material
    from .mesh_history.tetra import TetHistory
    expected = json.loads((folder / "mesh-key.json").read_text(encoding="utf-8")) if snapshot else None
    history = TetHistory.from_settings(expected["id"] if snapshot else "study", part._geometry_key,
                                       study.mesh.settings)
    identity = history.mesh_key
    if snapshot and identity != expected["key"]:
        raise ValueError("The reconstructed PartBody differs from the analysis snapshot.")
    settings = history.settings
    resolved = history.resolved(part)
    mesh_start = perf_counter()
    if reuse:
        import numpy as np
        print("Reusing the volume mesh")
        mesh = read_mesh(folder)
        # A local size on PartBody can override the global target. Compare the
        # entire specification, retaining the size check for legacy meshes.
        quality = mesh["quality"]
        if "identity" in quality:
            compatible = quality["identity"] == identity
        else:
            from .specification import legacy, physical
            compatible = physical(settings) == legacy(quality["size_mm"])
        if (not compatible or study.changes
                or not np.array_equal(np.unique(mesh["face_ids"]), [f.index for f in part.faces])):
            raise ValueError("The cached mesh no longer matches the selected Part. Generate a new mesh.")
    else:
        from .elements import prepare_elements
        mesh = generate_mesh(part, study.size_mm, spec=resolved, _projecting=True)
        print("Checking element geometry and CAD surface deviation")
        prepare_elements(part, mesh, settings)
        mesh["quality"]["identity"] = identity
        mesh["quality"]["gmsh_version"] = version("gmsh")
    mesh_s = perf_counter() - mesh_start
    if (snapshot or mesh_only) and not reuse:
        # Keep a successful mesh even when, e.g., an unsupported solid prevents solution.
        write_mesh(folder, mesh)
    if mesh_only:
        print(f"Mesh ready: {len(mesh['points']):,} vertices, {len(mesh['tets']):,} tetrahedra")
        return
    if max_dofs is not None and mesh["quality"]["dofs"] > max_dofs:
        write_json(folder / "skipped.json", dict(quality=mesh["quality"], mesh_s=mesh_s,
                   reason=f"Mesh exceeds the {max_dofs:,} DOF limit."))
        return
    if not study.restraints:
        raise ValueError("PartBody is under-constrained. Add restraints before solving.")
    arrays, metrics = solve_mesh(mesh, material, study.conditions())
    metrics.update(format=1, created=datetime.now(timezone.utc).isoformat(), source=source, mesh_reused=reuse,
                   units=dict(length="mm", displacement="mm", stress="MPa", density="kg/m³",
                              force="N", moment="N·mm", acceleration="m/s²", young_modulus="GPa"),
                   element=f"ElementTetP{settings['order']}", stress_location="centroid",
                   stress_components=["xx", "yy", "zz", "xy", "yz", "zx"],
                   material=materials.to_record(material), quality=mesh["quality"],
                   mesh_s=mesh_s, total_s=perf_counter() - started, elements=len(mesh["tets"]),
                   nodes=len(arrays["nodes"]), kernel=part.snapshot["kernel_commit"],
                   versions={**{name: version(name) for name in ("watcad", "numpy", "scipy", "scikit-fem")},
                             "gmsh": mesh["quality"].get("gmsh_version", "unknown")},
                   python=platform.python_version(), platform=platform.platform())
    if sys.platform in ("darwin", "linux"):
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        metrics["peak_rss_MiB"] = rss / (1024 ** 2 if sys.platform == "darwin" else 1024)
    print(f"Maximum displacement {metrics['max_displacement_mm']:.6g} mm, "
          f"maximum von Mises stress {metrics['max_von_mises_mpa']:.6g} MPa")
    metrics["warnings"] = []
    if max(metrics["force_error"], metrics["moment_error"]) > .001:
        metrics["warnings"].append("Equilibrium error exceeds 0.1%. Check the constraints and mesh.")
    if not study.loads and not any(any(c.get("vector_mm", [])) for c in study.restraints):
        metrics["warnings"].append("This study has no applied load or nonzero prescribed displacement.")
    for message in metrics["warnings"]:
        print(f"Warning: {message}")
    Result(request, metrics, mesh, arrays)._write(folder, include_mesh=not snapshot)


if __name__ == "__main__":
    try:
        compute(Path(sys.argv[1]), Path(sys.argv[2]), snapshot="--snapshot" in sys.argv,
                mesh_only="--mesh-only" in sys.argv, reuse="--reuse" in sys.argv)
    except (ValueError, RuntimeError, ImportError, OSError, MemoryError, KeyError) as exc:
        print(f"{type(exc).__name__}: {exc}")
        sys.exit(1)
