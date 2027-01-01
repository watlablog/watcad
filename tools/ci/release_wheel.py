"""Build and inspect one native WATCAD release wheel. Never upload it.

The raw Linux wheel is only an input to auditwheel. A repaired archive must
pass all the same content checks again and prove its advertised platform.
"""

import argparse
from collections import Counter
from email import policy
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import tomllib
from zipfile import ZipFile

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

# Under -I only import tools from this checkout, never the build directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as ci
import check_wheel as audit
from check_wheel import INFO, LIBS, RELEASE_TAGS, ROOT, require

PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def check_metadata(metadata, entry_points):
    msg = BytesParser(policy=policy.default).parsebytes(metadata)
    expected = {"Name": "watcad", "Version": audit.VERSION, "Summary": PROJECT["description"],
                "License-Expression": "MIT", "License-File": "LICENSE",
                "Description-Content-Type": "text/markdown"}
    for field, value in expected.items():
        require(msg.get_all(field) == [value], f"Unexpected wheel metadata: {field}")
    python = msg.get_all("Requires-Python", [])
    require(len(python) == 1 and SpecifierSet(python[0]) == SpecifierSet(">=3.12,<3.13"),
            "Unexpected Python version range")
    require(Counter(msg.get_all("Provides-Extra", [])) == Counter(("gui", "sim")),
            "Unexpected compatibility extras")
    expected_deps = Counter(map(Requirement, PROJECT["dependencies"]))
    deps = Counter(map(Requirement, msg.get_all("Requires-Dist", [])))
    require(deps == expected_deps and all(not dep.url for dep in deps),
            "Unexpected release dependencies")
    require(Counter(msg.get_all("Project-URL", [])) ==
            Counter(f"{key}, {value}" for key, value in PROJECT["urls"].items()),
            "Unexpected project links")
    description = metadata.decode("utf-8").replace("\r\n", "\n").partition("\n\n")[2].strip()
    require(description and description == (ROOT / PROJECT["readme"]).read_text(encoding="utf-8").strip(),
            "Missing or incorrect PyPI description")
    require(entry_points.decode("utf-8").strip().splitlines() == ["[console_scripts]", "watcad = watcad.cli:main"],
            "Unexpected entry points")


def check_binary_header(host, name, data):
    # This check also runs on the other platform before publication. Native
    # validation separately inspects loader paths and the effective ABI.
    if host == "linux":
        require(data[:7] == b"\x7fELF\x02\x01\x01" and data[16:20] == b"\x03\x00\x3e\x00",
                f"Expected an x86-64 ELF shared object: {name}")
    else:
        filetype = 8 if name.endswith(".so") else 6  # MH_BUNDLE / MH_DYLIB
        require(data[:8] == b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01"
                and data[12:16] == filetype.to_bytes(4, "little"), f"Expected an arm64 Mach-O: {name}")


def check_linux_policy(report, filename):
    # A lower glibc requirement also satisfies 2.34. The actual wheel tag
    # remains exact. Do not accept a renamed linux_x86_64 build from Ubuntu.
    match = re.fullmatch(r"manylinux_2_(\d+)_x86_64", report.get("overall_tag", ""))
    require(report.get("version") == 1 and report.get("wheel") == filename
            and match and int(match[1]) <= 34 and report.get("external_libs") == {}
            and all(report.get(k) is False for k in ("pure", "pyfpe", "ucs2", "unsupported_isa")),
            f"Wheel fails {RELEASE_TAGS['linux']} policy: {report}")


def check_archive(host, path, *, native=True, raw=False):
    binaries = (audit.RELEASE_EXTENSIONS[host], *LIBS[host])
    require(path.is_file() and not path.is_symlink(), "Expected a wheel file")
    with ZipFile(path) as wheel:
        audit.check_contents(wheel, audit.tracked_sources(), binaries)
        audit.check_abi(host, path.name, wheel.read(f"{INFO}/WHEEL"), release=not raw)
        check_metadata(wheel.read(f"{INFO}/METADATA"), wheel.read(f"{INFO}/entry_points.txt"))
        for name in binaries:
            with wheel.open(f"watcad/{name}") as stream:
                check_binary_header(host, name, stream.read(20))
        if native:
            audit.check_environment(host)
            with TemporaryDirectory() as folder:
                for name, required in zip(binaries, (*LIBS[host], None), strict=True):
                    binary = Path(wheel.extract(f"watcad/{name}", folder))
                    output = audit.inspect_binary(host, binary, required)
                    if host == "macos":
                        require(re.findall(r"^\s*minos (\S+)", output, re.M) == ["14.0"],
                                f"Unexpected Mach-O deployment target: {name}")
    if native:
        if host == "macos":
            ci.run("delocate-listdeps", "--all", "--depending", path)
        else:
            report = json.loads(ci.output("auditwheel", "show", "--json", path))
            print(json.dumps(report, indent=2), flush=True)
            check_linux_policy(report, path.name)
    with path.open("rb") as stream:
        print(f"{hashlib.file_digest(stream, 'sha256').hexdigest()}  {path.name}", flush=True)


def single_wheel(directory):
    wheels = list(directory.glob("*.whl"))
    require(len(wheels) == 1, f"Expected exactly one wheel in {directory}")
    return wheels[0]


def check_build_inputs(host):
    for path, revision in ((ROOT, os.getenv("GITHUB_SHA")), (ROOT / "usd-brep", audit.KERNEL)):
        if revision is None:
            require(os.getenv("GITHUB_ACTIONS") != "true", "Missing release SHA")
            continue  # A local dry run can exercise pending WATCAD edits.
        require(ci.output("git", "rev-parse", "HEAD", cwd=path) == revision,
                f"Unexpected revision for {path.name}")
        ci.run("git", "diff", "--quiet", "HEAD", cwd=path)
    if host == "linux":
        require(os.getenv("AUDITWHEEL_PLAT") == RELEASE_TAGS["linux"]
                and os.confstr("CS_GNU_LIBC_VERSION") == "glibc 2.34"
                and Path(sys.base_prefix).resolve() == Path("/opt/python/cp312-cp312").resolve(),
                "Use the pinned manylinux_2_34_x86_64 image and its cp312-cp312 Python")


def build_release(host, work, out):
    audit.check_environment(host)
    check_build_inputs(host)
    require(work != out and not work.is_relative_to(ROOT) and not work.is_relative_to(out),
            "Use a separate build directory outside the source and output trees")
    for folder in (work, out):
        require(not folder.exists() or not any(folder.iterdir()), f"Use a fresh directory: {folder}")
        folder.mkdir(parents=True, exist_ok=True)
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "LD_PRELOAD", "DYLD_INSERT_LIBRARIES",
                "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
        os.environ.pop(key, None)
    os.environ.update(CMAKE_BUILD_PARALLEL_LEVEL="2", CMAKE_GENERATOR="Ninja", UV_PYTHON_DOWNLOADS="never")
    if host == "macos":
        os.environ["MACOSX_DEPLOYMENT_TARGET"] = "14.0"
    else:
        os.environ.update(CC="gcc", CXX="g++", CXXFLAGS="-march=x86-64 -mtune=generic")
    ci.check_tags(work)
    ci.run("uv", "build", "--wheel", "--python", sys.executable, "--out-dir", work / "raw",
           "-Ccmake.define.WATCAD_TEST_FILLET=ON", f"-Cbuild-dir={work / 'native'}",
           "-Ccmake.define.WATCAD_FORCE_NARROW_TAGS=OFF")
    ci.run("ctest", "--test-dir", work / "native", "-R", "^watcad_fillet_span$",
           "--no-tests=error", "--output-on-failure")
    wheel = single_wheel(work / "raw")
    if host == "linux":
        # The package already carries its two native libraries. No grafts,
        # library exemptions or ISA overrides are allowed during repair.
        check_archive(host, wheel, raw=True)
        ci.run("auditwheel", "repair", "--only-plat", "--plat", RELEASE_TAGS[host],
               "--wheel-dir", work / "repaired", wheel)
        wheel = single_wheel(work / "repaired")
    check_archive(host, wheel)
    shutil.copyfile(wheel, out / wheel.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("--work", required=True, type=Path)
    build.add_argument("--out-dir", required=True, type=Path)
    check = commands.add_parser("check")
    check.add_argument("--wheel", required=True, type=Path)
    check.add_argument("--archive-only", action="store_true", help="Cross-host checks after native validation")
    for subparser in (build, check):
        subparser.add_argument("--platform", required=True, choices=RELEASE_TAGS)
    args = parser.parse_args()
    if args.command == "build":
        build_release(args.platform, args.work.resolve(), args.out_dir.resolve())
    else:
        check_archive(args.platform, args.wheel.absolute(), native=not args.archive_only)


if __name__ == "__main__":
    main()
