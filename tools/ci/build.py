"""Build and exercise one host in the manual WATCAD matrix. Does not publish."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools/ci"
KERNEL = "9701dd0cf4b8f4fe379290b3032e9407deb220df"
HOSTS = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}
# Explicitly headless. No directory collection, no GUI dependencies.
TESTS = (
    "native_portability", "geometry", "partfile", "solid_native", "multibody_native",
    "dressup_native", "boolean_native", "variable_pattern", "references", "partcodec",
    "session", "rebuild_references", "productfile", "storage_io", "ci_compatibility",
    "ci_run_status", "ci_wheel", "ci_candidate", "ci_build", "ci_lineage", "ci_artifact_io",
)


def phase(value):
    print("WATCAD_CI_PHASE=" + value, flush=True)


def run(*cmd, cwd=ROOT):
    print("+", *cmd, flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def output(*cmd, cwd=ROOT):
    return subprocess.check_output(cmd, cwd=cwd, text=True, errors="replace").strip()


def msvc():
    if shutil.which("cl") and os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64":
        return
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    # windows-2025 runs VS 2026 (18.x). VS 2022 (17.x) is still supported locally.
    installation = output(vswhere, "-latest", "-version", "[17.0,19.0)", "-products", "*", "-requires",
                          "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath")
    script = Path(installation) / "Common7/Tools/VsDevCmd.bat"
    if not installation or not script.is_file():
        raise RuntimeError("Install the MSVC x64 developer tools for Visual Studio 2022 or 2026.")
    # Environment changes are restricted to this build and its children.
    command = f'call "{script}" -no_logo -arch=x64 -host_arch=x64 >nul && set'
    values = subprocess.check_output(f'cmd.exe /d /u /s /c "{command}"', encoding="utf-16-le")
    for line in values.splitlines():
        key, sep, value = line.partition("=")
        if key and sep:
            os.environ[key] = value
    if os.environ.get("VSCMD_ARG_TGT_ARCH") != "x64" or not shutil.which("cl"):
        raise RuntimeError("VsDevCmd did not activate the MSVC x64 toolchain.")


def prepare(host):
    if sys.version_info[:2] != (3, 12) or sys.implementation.name != "cpython":
        raise RuntimeError("Use CPython 3.12")
    if HOSTS.get(platform.system()) != host or platform.machine().lower() not in (
        {"arm64"} if host == "macos" else {"amd64", "x86_64"}
    ):
        raise RuntimeError("Runner OS or architecture mismatch")
    for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "LD_LIBRARY_PATH",
                 "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH", "LD_PRELOAD",
                 "DYLD_INSERT_LIBRARIES"):
        os.environ.pop(name, None)
    # setup-python may need its own libpython for the interpreter to start.
    # Never inherit a build directory or kernel search path.
    if host == "linux" and os.getenv("GITHUB_ACTIONS") == "true":
        python_lib = Path(sys.base_prefix).resolve() / "lib"
        if (python_lib / "libpython3.12.so.1.0").is_file():
            os.environ["LD_LIBRARY_PATH"] = str(python_lib)
    os.environ.update(OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1", OMP_NUM_THREADS="1",
                      MKL_NUM_THREADS="1", MPLBACKEND="Agg", CMAKE_BUILD_PARALLEL_LEVEL="2",
                      PYTHONUTF8="1", UV_PYTHON_DOWNLOADS="never")
    if host == "windows":
        msvc()
        os.environ.update(CMAKE_GENERATOR="Ninja", CC="cl", CXX="cl")
        compiler = subprocess.check_output(["cl", "/?"], stderr=subprocess.STDOUT).decode(errors="replace")
    else:
        if host == "linux":
            os.environ.update(CC="gcc-13", CXX="g++-13")
        compiler = output(os.environ.get("CXX", "clang++"), "--version")
    sha = output("git", "rev-parse", "HEAD")
    kernel = output("git", "rev-parse", "HEAD", cwd=ROOT / "usd-brep")
    if kernel != KERNEL or os.getenv("GITHUB_SHA", sha) != sha:
        raise RuntimeError("Unexpected checkout")
    run("git", "diff", "--exit-code", "--quiet", "HEAD", cwd=ROOT / "usd-brep")
    info = dict(sha=sha, kernel_commit=kernel, platform=host, architecture=platform.machine(),
                system=platform.platform(), python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                cmake=output("cmake", "--version").splitlines()[0], uv=output("uv", "--version"),
                compiler=compiler.splitlines()[0], runner_image=os.getenv("ImageVersion"))
    if host == "macos":
        info["xcode"] = output("xcodebuild", "-version")
    if os.environ.get("CMAKE_GENERATOR") == "Ninja":
        info["ninja"] = output("ninja", "--version")
    print(json.dumps(info, indent=2), flush=True)
    return info


def check_tags(work):
    phase("build")
    tags = work / "tags"
    run("cmake", "-S", ROOT / "tools/smlib-native", "-B", tags, "-DCMAKE_BUILD_TYPE=Release")
    run("cmake", "--build", tags, "--target", "watcad_tag_tests", "--parallel", "2")
    phase("test")
    run("ctest", "--test-dir", tags, "-R", "^watcad_tags$", "--no-tests=error", "--output-on-failure")


def installed_wheel(host, work, narrow=False):
    phase("build")
    dist = work / ("narrow" if narrow else "dist")
    build_dir = work / ("native-narrow" if narrow else "native")
    run("uv", "build", "--wheel", "--python", sys.executable, "--out-dir", dist,
        "-Ccmake.define.WATCAD_TEST_FILLET=ON",
        *(["-Ccmake.define.WATCAD_CI_SYMBOLS=ON"] if host == "windows" else []),
        f"-Cbuild-dir={build_dir}", "-Ccmake.define.WATCAD_FORCE_NARROW_TAGS=" + ("ON" if narrow else "OFF"))
    phase("test")
    run("ctest", "--test-dir", build_dir, "-R", "^watcad_fillet_span$", "--no-tests=error", "--output-on-failure")
    phase("build")
    wheel, = dist.glob("*.whl")
    venv = dist / "venv"
    python = venv / ("Scripts/python.exe" if host == "windows" else "bin/python")
    run("uv", "venv", "--python", sys.executable, venv)
    run("uv", "pip", "install", "--python", python, "--require-hashes", "-r", work / "requirements.txt")
    run("uv", "pip", "install", "--python", python, "--no-deps", wheel)
    run("uv", "pip", "check", "--python", python)
    phase("test")
    run(python, "-IB", "-X", "utf8", TOOLS / "check_wheel.py", "--wheel", wheel, "--platform", host,
        *(["--narrow"] if narrow else []), cwd=work)
    return python, wheel


def regress(python, work, narrow=False):
    tests = ("native_portability",) if narrow else TESTS
    report = work / ("narrow.xml" if narrow else "regression.xml")
    run(python, "-IB", "-X", "utf8", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml", report,
        *(ROOT / f"tests/test_{name}.py" for name in tests), cwd=work)
    cases = ET.parse(report).findall(".//testcase")
    if not cases or any(case.find("skipped") is not None for case in cases):
        raise RuntimeError("Missing tests or skipped checks")
    return len(cases)


def dump(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def build_context(args, info):
    if args.provenance is None:
        if os.getenv("GITHUB_ACTIONS") == "true" or args.stage == "candidate":
            raise RuntimeError("Missing authenticated job context")
        return dict(run_id="local", run_attempt=1, stage=args.stage)
    data = json.loads(args.provenance.read_text(encoding="utf-8"))
    expected_stage = "create" if args.stage == "diagnostics" else args.stage
    if (data["stage"] != expected_stage or data["schema_version"] != 2
            or data["run_id"] != os.environ["GITHUB_RUN_ID"]
            or data["run_attempt"] != int(os.environ["GITHUB_RUN_ATTEMPT"])
            or data["platforms"] != sorted(args.platforms.split(","))
            or any(data[k] != info[k] for k in ("platform", "sha", "kernel_commit", "python", "architecture"))
            or data["abi"] != "cp312" or not data["kernel_patches"]):
        raise RuntimeError("Build does not match authenticated job context")
    return data


def package_candidate(work, wheel, info, tests):
    report = json.loads((work / "input/compatibility-summary.json").read_text(encoding="utf-8"))
    peers = set(HOSTS.values()) - {info["platform"]}
    expected = {(info["platform"], p, m) for p in peers for m in ("plate", "fillet", "boolean", "pattern")}
    routes = {(r["origin"], r["editor"], r["model"]) for r in report["passed"]}
    # The report came from this run's effective check, possibly an earlier
    # attempt. Its producing job and all sibling routes were validated by lineage.
    refs = [r for r in info["inputs"] if r["platform"] == info["platform"]]
    shared = ("schema_version", "repository", "repository_id", "workflow", "workflow_id", "workflow_blob",
              "mode", "verified", "run_id", "sha", "kernel_commit", "kernel_patches", "abi",
              "platform", "architecture", "python")
    if (info["stage"] != "candidate" or info["mode"] != "candidate" or len(refs) != 1
            or len(info["inputs"]) != len(HOSTS)
            or {r["platform"] for r in info["inputs"] if r["stage"] == "check"} != set(HOSTS.values())
            or refs[0]["stage"] != "check"
            or any(report.get(k) != refs[0][k] for k in ("job_id", "run_attempt"))
            or routes != expected or report["count"] != len(expected) or len(report["passed"]) != len(expected)
            or report["stage"] != "check" or report["platforms"] != sorted(HOSTS.values())
            or any(report.get(k) != info[k] for k in shared)):
        raise RuntimeError("Incomplete round trip report for this candidate")
    dest = work / "candidate"
    dest.mkdir()
    shutil.copyfile(wheel, dest / wheel.name)
    shutil.copyfile(ROOT / "THIRD_PARTY_NOTICES.md", dest / "THIRD_PARTY_NOTICES.md")
    shutil.copyfile(work / "input/compatibility-summary.json", dest / "compatibility-summary.json")
    dump(dest / "build-info.json", info)
    dump(dest / "test-summary.json", tests)
    (dest / "EXPERIMENTAL.txt").write_text(
        "Experimental WATCAD verification wheel for CPython 3.12 on this runner platform only.\n"
        "Not a release. Use a disposable environment and copies of test files.\n", encoding="utf-8")
    # WindowsPath ordering folds case. Keep the same filename order on all hosts.
    checksums = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                 for p in sorted(dest.iterdir(), key=lambda path: path.name)]
    (dest / "SHA256SUMS").write_text("".join(checksums), encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("diagnostics", "create", "edit", "check", "candidate"))
    parser.add_argument("--platform", required=True, choices=HOSTS.values())
    parser.add_argument("--platforms", help="Comma-separated list of runner hosts, default local only")
    parser.add_argument("--provenance", type=Path, help="Validated GitHub job context")
    parser.add_argument("--work", required=True, type=Path, help="Fresh external folder, optionally with input/")
    args = parser.parse_args()
    work = args.work.resolve()
    if work.is_relative_to(ROOT) or work.exists() and any(p.name != "input" for p in work.iterdir()):
        parser.error("Use a fresh work directory outside the repository")
    work.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    host = args.platform
    phase("build")
    info = prepare(host)
    if host == "windows":
        # The storage safety tests exercise real links. A restricted runner must
        # be reported explicitly, never silently skip those tests.
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=work) as tmp:
            target = Path(tmp) / "target"
            target.touch()
            try:
                (Path(tmp) / "alias").symlink_to(target)
            except OSError as exc:
                raise RuntimeError("This runner cannot exercise the required symlink tests") from exc
        info["symlink_test"] = "passed"
    info.update(build_context(args, info))
    dump(work / "build-info.json", info)
    if args.stage == "diagnostics":
        return
    if args.stage in ("create", "candidate"):
        check_tags(work)
        if host == "windows":
            phase("build")
            # Keep the traceback helper and PDBs out of wheels and artifacts.
            run("cl", "/nologo", "/LD", "/MD", "/O2", TOOLS / "windows_trace.cpp",
                "dbghelp.lib", "/link", "/OUT:windows_trace.dll", cwd=work)
    phase("build")
    run("uv", "export", "--locked", "--no-emit-project", "--quiet", "--output-file", work / "requirements.txt")
    python, wheel = installed_wheel(host, work)
    tests = dict(wheel=wheel.name, stage=args.stage)
    if args.stage in ("create", "candidate"):
        run(python, "-IB", "-X", "utf8", "-X", "faulthandler",
            TOOLS / "smoke_test.py", "--output", work / "smoke",
            *(["--windows-trace"] if host == "windows" else []), cwd=work)
        tests["smoke"] = json.loads((work / "smoke/smoke-summary.json").read_text(encoding="utf-8"))
        tests["passed"] = regress(python, work)
        if host == "macos":
            narrow, _ = installed_wheel(host, work, narrow=True)
            tests["narrow_passed"] = regress(narrow, work, narrow=True)
    if args.stage != "candidate":
        phase("test")
        run(python, "-IB", "-X", "utf8", TOOLS / "compatibility.py", args.stage, "--platform", host,
            "--platforms", args.platforms or host, "--sha", info["sha"], "--run-id", info["run_id"],
            *(["--provenance", args.provenance] if args.provenance else []),
            "--input", work / "input", "--output", work / "out", cwd=work)
        if args.stage == "check":
            report = json.loads((work / "out/compatibility-summary.json").read_text(encoding="utf-8"))
            tests["round_trips"] = report["passed"]
    tests["seconds"] = round(time.monotonic() - start, 2)
    dump(work / "test-summary.json", tests)
    if args.stage == "candidate":
        phase("artifact")
        package_candidate(work, wheel, info, tests)
    print(json.dumps(tests, indent=2))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### " + host + "\n\n```json\n" + json.dumps(info | tests, indent=2) + "\n```\n")


if __name__ == "__main__":
    main()
