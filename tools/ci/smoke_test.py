"""Headless smoke checks run by an isolated interpreter with the installed WATCAD wheel."""

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_parts(output, package):
    from watcad.geometry import VOLUME_TOLERANCE
    from watcad.partfile import load_history
    from watcad.storage import read_part

    # Original macOS files. Check both the legacy archive and assets in the wheel.
    archive = Path(__file__).resolve().parents[2] / "docs/m24"
    fan = package / "assets/samples/fan"
    fixtures = [
        (archive / "Plate R1.watPart", 1, 35, 58691.66899448943, 4605976100651988699),
        (fan / "Fan Bracket.watPart", 6, 31, 23888.1993083657, 4090888016350866749),
        (fan / "Socket Screw.watPart", 6, 14, 478.7099018287454, 1447124144248704102),
    ]
    parts = []
    for source, schema, faces, volume, role in fixtures:
        print(f"Reading {source.name}", flush=True)
        path = shutil.copyfile(source, output / source.name)
        record, _ = read_part(path)
        require(record["metadata"]["schema_version"] == schema, f"{path.name}: unexpected schema")
        # This verifies the saved topology, sketch supports and measured geometry on rebuild.
        print(f"Rebuilding {source.name} (schema {schema})", flush=True)
        history, _ = load_history(path)
        snap = history.snapshot
        metrics = snap["metrics"]
        require(metrics["valid"] and metrics["manifold"] and metrics["solid_count"] == 1
                and len(snap["faces"]) == metrics["face_count"] == faces
                and math.isclose(metrics["volume"], volume, rel_tol=VOLUME_TOLERANCE),
                f"{path.name}: unexpected solid or dimensions")
        require(max(f["role"] for f in snap["faces"]) == role, f"{path.name}: lost 64-bit face role")
        parts.append({"name": path.name, "schema": schema, "faces": faces,
                      "volume_mm3": metrics["volume"], "max_face_role": str(role)})
        print(f"PASS {path.name} (schema {schema}, {faces} faces, max face role {role})", flush=True)
    return parts


def check_cli(output, kernel):
    target = output / "verify"
    process = subprocess.run(
        [sys.executable, "-IB", "-X", "utf8", "-X", "faulthandler", "-m", "watcad.cli", "verify", "--output", target],
        cwd=output, env={**os.environ, "MPLBACKEND": "Agg", "MPLCONFIGDIR": str(output / ".matplotlib")},
    )
    report, = target.glob("*/measurements.json")
    data = json.loads(report.read_text(encoding="utf-8"))
    cases = data["cases"]
    require(data["metadata"]["kernel_commit"] == kernel, "CLI loaded a different kernel")
    require([case["hole_count"] for case in cases] == [0, 1, 4], "Unexpected plate cases")
    for case in cases:
        holes = case["hole_count"]
        name = f"plate-{holes}"
        if case["passed"] is not True:
            failures = [c for c in case.get("checks", []) if not c["passed"]]
            raise ValueError(f"{name}: {case.get('error', failures)}")
        checks = case["checks"]
        require(checks and all(check["passed"] is True for check in checks)
                and "restored" in case["snapshot"], f"{name}: missing BRep round trip or failed checks")
        require(report.with_name(f"{name}.smb").stat().st_size > 0, f"{name}: empty BRep")
        with ZipFile(report.with_name(f"{name}-mesh.npz")) as mesh:
            require(mesh.testzip() is None and {"points.npy", "triangles.npy"} <= set(mesh.namelist()),
                    f"{name}: invalid mesh")
        for view in ("iso", "top", "section"):
            image = report.with_name(f"{name}-{view}.png")
            require(image.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"), f"Invalid PNG: {image.name}")
    process.check_returncode()
    require(data["passed"] is True, "CLI verification failed")
    html = report.with_name("report.html").read_text(encoding="utf-8")
    require(html.count("data:image/png;base64,") == 9, "Expected three embedded views per plate")
    return [case["hole_count"] for case in cases]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--narrow", action="store_true")
    parser.add_argument("--windows-trace", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    require(not any(output.iterdir()), "Smoke output must be empty")

    import watcad
    from watcad.geometry import native

    package = Path(watcad.__file__).resolve().parent
    require(package.is_relative_to(Path(sys.prefix).resolve()), "Expected an installed WATCAD package")
    require(native._narrow_tags is (args.narrow or sys.platform == "win32"), "Unexpected native tag mode")
    if args.windows_trace:
        import ctypes
        trace = ctypes.CDLL(str(output.parent / "windows_trace.dll"))
        trace.enable_trace.argtypes = [ctypes.c_wchar_p]
        require(trace.enable_trace(str(output.parent / "native/bin")), "Cannot initialize native traceback")
    summary = {"narrow_tags": native._narrow_tags, "parts": check_parts(output, package),
               "plate_holes": check_cli(output, native.kernel_commit)}
    (output / "smoke-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
