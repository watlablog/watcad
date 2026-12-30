"""Audit a WATCAD trial wheel and its installed, isolated CPython environment."""

import argparse
import ctypes
from email.parser import BytesParser
import hashlib
from pathlib import Path
import platform
import re
import subprocess
import sys
import sysconfig
import tomllib
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
KERNEL = "9701dd0cf4b8f4fe379290b3032e9407deb220df"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
INFO = f"watcad-{VERSION}.dist-info"
# Pin the reviewed notices independently of the wheel's own RECORD.
LICENSES = {
    f"{INFO}/licenses/LICENSE": "adca601c5c0c7dae1f8d25f53ac3ec37f3469aba589493e6ed7e9e831e87362f",
    "watcad/licenses/USD-BRep-Apache-2.0.txt": "83ab8ebac4587a65c32ed2dbdba3c00a86c315a6562929ddff3ec17a175e6065",
    "watcad/licenses/pybind11-LICENSE.txt": "83965b843b98f670d3a85bd041ed4b372c8ec50d7b4a5995a83ac697ba675dcb",
    "watcad/reports/mathjax/LICENSE.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "watcad/reports/mathjax/NOTICE.txt": "5ae3bb8c2c5efea2349c910d9e52b08a8a2af9ba9621268a7f99b461bc624b71",
    "watcad/reports/mathjax/OFL.txt": "58acaa2c562245a09805a35e7393bbdcb60dce33202fa10b65d8219bd4a390ee",
}
TAGS = {"macos": r"macosx_\d+_\d+_arm64", "windows": "win_amd64", "linux": "linux_x86_64"}
LIBS = {"macos": ("libSM_API.dylib", "libSMLib.dylib"), "linux": ("libSM_API.so", "libSMLib.so"),
        "windows": ("SM_API.dll", "SMLib.dll")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_abi(host, filename, wheel_info):
    tag = BytesParser().parsebytes(wheel_info)
    tags = tag.get_all("Tag", [])
    require(tag.get("Root-Is-Purelib") == "false" and len(tags) == 1
            and re.fullmatch("cp312-cp312-" + TAGS[host], tags[0])
            and filename == f"watcad-{VERSION}-{tags[0]}.whl", "Unexpected wheel name or ABI")


def tracked_sources():
    names = subprocess.check_output(["git", "-C", ROOT, "ls-files", "-z", "--", "src/watcad"])
    files = {s.removeprefix("src/") for s in names.decode().split("\0") if s}
    require("watcad/__init__.py" in files, "Missing tracked package")
    return files


def check_contents(wheel, sources, binaries, installed):
    metadata = {f"{INFO}/{s}" for s in ("METADATA", "WHEEL", "RECORD", "entry_points.txt")}
    expected = sources | LICENSES.keys() | metadata | {"watcad/" + name for name in binaries}
    names = wheel.namelist()
    require(len(set(names)) == len(names), "Duplicate wheel members")
    require(set(names) == expected, f"Unexpected or missing wheel files: {set(names) ^ expected}")
    for name in names:
        contents = wheel.read(name)
        if name in LICENSES:
            actual = hashlib.sha256(contents.replace(b"\r\n", b"\n")).hexdigest()
            require(actual == LICENSES[name], f"Unreviewed license or notice: {name}")
        if name in sources:
            # Compare to this checkout, which may use CRLF on Windows.
            require(contents == (ROOT / "src" / name).read_bytes(), f"Source mismatch: {name}")
        # The installer rewrites RECORD to include e.g. generated entry points.
        if name != f"{INFO}/RECORD":
            target = installed / name
            require(target.resolve() == target and target.read_bytes() == contents,
                    f"Installed file differs from wheel: {name}")


def dependencies(host, output):
    """Return the local library names after checking loader search paths and system imports."""
    if host == "macos":
        rpaths = re.findall(r"cmd LC_RPATH\s+cmdsize \d+\s+path (.*?) \(offset", output)
        require(rpaths == ["@loader_path"], f"Unexpected Mach-O RPATH: {rpaths}")
        imports = re.findall(r"^\s*(.+?) \(compatibility version", output, re.M)
        local = {s.removeprefix("@rpath/") for s in imports
                 if not s.startswith(("/System/Library/", "/usr/lib/"))}
        require(all(s.startswith(("@rpath/", "/System/Library/", "/usr/lib/")) for s in imports),
                f"Unexpected Mach-O path: {imports}")
    elif host == "linux":
        rpaths = re.findall(r"\((?:RUNPATH|RPATH)\).*?\[(.*?)\]", output)
        require(rpaths == ["$ORIGIN"], f"Unexpected ELF search path: {rpaths}")
        imports = re.findall(r"\(NEEDED\).*?\[(.*?)\]", output)
        system = r"(?:lib(?:c|m|dl|pthread|gcc_s|stdc\+\+|rt)|ld-linux-x86-64)\.so\.\d+"
        local = {s for s in imports if not re.fullmatch(system, s)}
    else:
        imports = re.findall(r"^\s*([^\s]+\.dll)\s*$", output, re.I | re.M)
        system = r"(?:python312|kernel32|user32|advapi32|shell32|ole32|ucrtbase|api-ms-win-[\w-]+|(?:vcruntime|msvcp)140(?:_\w+)?)\.dll"
        local = {s for s in imports if not re.fullmatch(system, s, re.I)}
    allowed = {s.lower() for s in LIBS[host]}
    require(imports and {s.lower() for s in local} <= allowed, f"Unexpected native imports: {imports}")
    return {s.lower() for s in local}


def inspect_binary(host, path, required):
    commands = {"macos": [["otool", "-L"], ["otool", "-l"]],
                "linux": [["readelf", "-d"]], "windows": [["dumpbin", "/nologo", "/dependents"]]}
    output = "\n".join(subprocess.check_output([*cmd, path]).decode(errors="replace")
                       for cmd in commands[host])
    imports = dependencies(host, output)
    require(not required or required.lower() in imports, f"{path.name} does not import {required}")


def loaded_libraries(host, names):
    # Ask the process loader, without loading anything else from a candidate location.
    if host == "windows":
        kernel = ctypes.WinDLL("kernel32")
        module = kernel.GetModuleHandleW
        module.argtypes, module.restype = [ctypes.c_wchar_p], ctypes.c_void_p
        filename = kernel.GetModuleFileNameW
        filename.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint]
        paths = set()
        for name in names:
            handle = module(name)
            buffer = ctypes.create_unicode_buffer(32768)
            require(handle and 0 < filename(handle, buffer, len(buffer)) < len(buffer),
                    f"Cannot locate loaded module {name}")
            paths.add(Path(buffer.value))
    elif host == "macos":
        dyld = ctypes.CDLL(None)
        dyld._dyld_get_image_name.restype = ctypes.c_char_p
        paths = {Path(dyld._dyld_get_image_name(i).decode()) for i in range(dyld._dyld_image_count())}
    else:
        paths = {Path(line.split(maxsplit=5)[5]) for line in Path("/proc/self/maps").read_text().splitlines()
                 if "/" in line}
    return {path.resolve() for path in paths if path.name in names}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--platform", choices=TAGS, required=True)
    parser.add_argument("--narrow", action="store_true")
    args = parser.parse_args()
    host = args.platform
    require(sys.flags.isolated and sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12),
            "Run with isolated CPython 3.12 (-I)")
    require(platform.system() == {"macos": "Darwin", "windows": "Windows", "linux": "Linux"}[host]
            and platform.machine().lower() in ({"arm64"} if host == "macos" else {"x86_64", "amd64"}),
            "Unexpected runner OS or architecture")
    installed = Path(sysconfig.get_path("platlib")).resolve()
    package = installed / "watcad"
    extension = "_watcad_native" + sysconfig.get_config_var("EXT_SUFFIX")
    binaries = (extension, *LIBS[host])
    with ZipFile(args.wheel) as wheel:
        check_abi(host, args.wheel.name, wheel.read(f"{INFO}/WHEEL"))
        check_contents(wheel, tracked_sources(), binaries, installed)
    for binary, required in zip(binaries, (*LIBS[host], None), strict=True):
        inspect_binary(host, package / binary, required)

    import watcad
    from watcad import _watcad_native as native
    require(Path(watcad.__file__).resolve() == package / "__init__.py"
            and Path(native.__file__).resolve() == package / extension, "Wrong import origin")
    require(native.kernel_commit == KERNEL, "Incorrect USD BRep revision")
    require(native._narrow_tags is (args.narrow or host == "windows"), "Incorrect native tag mode")
    loaded = loaded_libraries(host, binaries)
    require(loaded == {package / name for name in binaries}, f"Wrong loaded binaries: {loaded}")
    print(f"Passed {args.wheel.name}, kernel {KERNEL}, narrow tags={native._narrow_tags}")


if __name__ == "__main__":
    main()
