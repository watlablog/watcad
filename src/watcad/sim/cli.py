"""Command-line front end for the same study and result objects used by Python."""
import os
from pathlib import Path

from .part import load_part
from .result import load_result, output_path
from .study import StaticStudy, write_json


def _format_vector(vec):
    return ", ".join(f"{x:.6g}" for x in vec)


def add_commands(commands):
    parser = commands.add_parser("sim", help="Inspect, solve and verify linear static studies")
    sim = parser.add_subparsers(dest="action", required=True)
    inspect = sim.add_parser("inspect", help="List PartBody faces and create a study template")
    inspect.add_argument("part", type=Path)
    inspect.add_argument("--pick", action="store_true", help="Select named face groups in 3D")
    inspect.add_argument("--output", type=Path, default=Path("setup"))
    solve = sim.add_parser("solve", help="Run a JSON study in a separate process")
    solve.add_argument("part", type=Path)
    solve.add_argument("--study", type=Path, required=True)
    solve.add_argument("--output", type=Path, default=Path("results"))
    view = sim.add_parser("view", help="Explore a result directory in PyVista")
    view.add_argument("result", type=Path)
    verify = sim.add_parser("verify", help="Verify a cantilever beam and a four-hole plate")
    verify.add_argument("--output", type=Path, default=Path("verification"))


def _inspect(args):
    part = load_part(args.part)
    print(f"{part.path.name} | PartBody | {part.material.name if part.material else 'No material'}")
    print("Face   Surface      Area [mm²]    Center XYZ [mm]     Normal / axis")
    by_id = {}
    for f in part.faces:
        by_id[f.index] = f
        print(f"{f.label:<6} {f.kind:12} {f.area_mm2:11.6g}   ({_format_vector(f.center_mm)})  "
              f"({_format_vector(f.normal or f.axis or ())})" + ("" if f.key else "  [ambiguous]"))
    if args.pick:
        from .viewer import pick_groups
        picked = pick_groups(part)
        if picked is None:
            return
        for name, indices in picked.items():
            part.define_group(name, [by_id[i] for i in indices])
    data = StaticStudy(part).to_dict()
    if not args.pick:
        data["groups"].update(FixedEnd=[], LoadedEnd=[])
    if "FixedEnd" in data["groups"]:
        data["restraints"].append(dict(type="clamp", faces="FixedEnd"))
    if "LoadedEnd" in data["groups"]:
        data["loads"].append(dict(type="force", faces="LoadedEnd", vector_N=[0, 0, -100]))
    folder = output_path(args.output)
    folder.mkdir(exist_ok=True)
    write_json(folder / "study.json", data)
    print(f"Template: {folder / 'study.json'}")
    print("Review groups, material, restraints and example loads before solving.")


def _solve(args):
    lines = []

    def progress(message):
        lines.append(message)
        print(message, flush=True)

    try:
        study = StaticStudy.load(load_part(args.part), args.study)
        for change in study.changes:
            old, new = change["before"], change["after"]
            progress(f"Updated {change['group']} / {change['face']}: "
                     f"center {old['center_mm']} -> {new['center_mm']} mm, "
                     f"area {old['area_mm2']:.6g} -> {new['area_mm2']:.6g} mm²")
        result = study.solve(progress=progress)
    except (ValueError, OSError, RuntimeError, KeyboardInterrupt) as error:
        folder = output_path(args.output)
        folder.mkdir(exist_ok=True)
        lines.append(f"{type(error).__name__}: {error}")
        (folder / "solver.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Log: {folder / 'solver.log'}")
        raise
    folder = result.save(args.output)
    print(f"Results: {folder}\nReport: {folder / 'report.html'}")


def main(args):
    if args.action in ("solve", "verify"):
        cache = Path(".local/sim/.cache").resolve()
        cache.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("MPLCONFIGDIR", str(cache / "matplotlib"))
        os.environ.setdefault("XDG_CACHE_HOME", str(cache))
    try:
        if args.action == "inspect":
            _inspect(args)
        elif args.action == "solve":
            _solve(args)
        elif args.action == "view":
            load_result(args.result).show()
        else:
            from .verify import verify
            return 0 if verify(args.output) else 1
        return 0
    except KeyboardInterrupt:
        print("Simulation cancelled.")
        return 130
    except ImportError as exc:
        raise RuntimeError(f"{exc}. Install extras: uv sync --locked --extra sim --extra gui") from exc
