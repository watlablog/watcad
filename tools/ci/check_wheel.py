"""Audit a WATCAD wheel and its installed, isolated CPython environment."""

import argparse
from base64 import urlsafe_b64encode
import csv
import ctypes
from email.parser import BytesParser
import hashlib
from io import StringIO
from pathlib import Path, PurePosixPath
import platform
import re
import stat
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
    "watcad/licenses/THIRD_PARTY_NOTICES.md": "9b0ec5c7c92638c5364433a84c26e788a77fce31880c5748e199fb2ebe7f8b37",
    "watcad/reports/mathjax/LICENSE.txt": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "watcad/reports/mathjax/NOTICE.txt": "5ae3bb8c2c5efea2349c910d9e52b08a8a2af9ba9621268a7f99b461bc624b71",
    "watcad/reports/mathjax/OFL.txt": "58acaa2c562245a09805a35e7393bbdcb60dce33202fa10b65d8219bd4a390ee",
}
TAGS = {"macos": r"macosx_\d+_\d+_arm64", "windows": "win_amd64", "linux": "linux_x86_64"}
RELEASE_TAGS = {"macos": "macosx_14_0_arm64", "linux": "manylinux_2_34_x86_64"}
RELEASE_EXTENSIONS = {"macos": "_watcad_native.cpython-312-darwin.so",
                      "linux": "_watcad_native.cpython-312-x86_64-linux-gnu.so"}
LIBS = {"macos": ("libSM_API.dylib", "libSMLib.dylib"), "linux": ("libSM_API.so", "libSMLib.so"),
        "windows": ("SM_API.dll", "SMLib.dll")}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_abi(host, filename, wheel_info, *, release=False):
    tag = BytesParser().parsebytes(wheel_info)
    tags = tag.get_all("Tag", [])
    platforms = RELEASE_TAGS if release else TAGS
    require(host in platforms and tag.get_all("Root-Is-Purelib") == ["false"] and len(tags) == 1
            and re.fullmatch("cp312-cp312-" + platforms[host], tags[0])
            and filename == f"watcad-{VERSION}-{tags[0]}.whl", "Unexpected wheel name or ABI")


def tracked_sources():
    names = subprocess.check_output(["git", "-C", ROOT, "ls-files", "-z", "--", "src/watcad"])
    files = {s.removeprefix("src/") for s in names.decode().split("\0") if s}
    require("watcad/__init__.py" in files, "Missing tracked package")
    return files


def check_contents(wheel, sources, binaries, installed=None):
    metadata = {f"{INFO}/{s}" for s in ("METADATA", "WHEEL", "RECORD", "entry_points.txt")}
    expected = sources | LICENSES.keys() | metadata | {"watcad/" + name for name in binaries}
    # auditwheel writes explicit directory entries. Only real ancestors of
    # expected files may occur, and links or alternate spellings are forbidden.
    directories = {f"{p}/" for n in expected for p in PurePosixPath(n).parents if p.parts}
    entries = wheel.infolist()
    require(len({e.filename for e in entries}) == len(entries), "Duplicate wheel members")
    require(sum(e.file_size for e in entries) <= 256 * 1024**2, "Oversized wheel contents")
    for e in entries:
        kind = stat.S_IFMT(e.external_attr >> 16)
        require(e.filename == e.orig_filename and kind in (0, stat.S_IFDIR if e.is_dir() else stat.S_IFREG)
                and (not e.is_dir() or (e.filename in directories and not e.file_size)),
                f"Unsafe wheel member: {e.filename}")
    names = {e.filename for e in entries if not e.is_dir()}
    require(names == expected, f"Unexpected or missing wheel files: {names ^ expected}")
    record = f"{INFO}/RECORD"
    checksums = {record: ("", "")}
    for name in names - {record}:
        contents = wheel.read(name)
        digest = urlsafe_b64encode(hashlib.sha256(contents).digest()).rstrip(b"=").decode("ascii")
        checksums[name] = ("sha256=" + digest, str(len(contents)))
        if name in LICENSES:
            actual = hashlib.sha256(contents.replace(b"\r\n", b"\n")).hexdigest()
            require(actual == LICENSES[name], f"Unreviewed license or notice: {name}")
        if name in sources:
            # Compare to this checkout, which may use CRLF on Windows.
            require(contents == (ROOT / "src" / name).read_bytes(), f"Source mismatch: {name}")
        # The installer rewrites RECORD to include e.g. generated entry points.
        if installed is not None:
            target = installed / name
            require(target.resolve() == target and target.read_bytes() == contents,
                    f"Installed file differs from wheel: {name}")
    for name, digest, size in csv.reader(StringIO(wheel.read(record).decode("utf-8")), strict=True):
        require(checksums.pop(name, None) == (digest, size), f"Invalid wheel RECORD entry: {name}")
    require(not checksums, "Incomplete wheel RECORD")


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
    return output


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


def check_environment(host):
    require(sys.flags.isolated and sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12),
            "Run with isolated CPython 3.12 (-I)")
    require(platform.system() == {"macos": "Darwin", "windows": "Windows", "linux": "Linux"}[host]
            and platform.machine().lower() in ({"arm64"} if host == "macos" else {"x86_64", "amd64"}),
            "Unexpected runner OS or architecture")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--platform", choices=TAGS, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--narrow", action="store_true")
    mode.add_argument("--release", action="store_true")
    args = parser.parse_args()
    host = args.platform
    check_environment(host)
    installed = Path(sysconfig.get_path("platlib")).resolve()
    package = installed / "watcad"
    extension = "_watcad_native" + sysconfig.get_config_var("EXT_SUFFIX")
    if args.release:
        require(RELEASE_EXTENSIONS.get(host) == extension, "Unsupported release interpreter")
    binaries = (extension, *LIBS[host])
    with ZipFile(args.wheel) as wheel:
        check_abi(host, args.wheel.name, wheel.read(f"{INFO}/WHEEL"), release=args.release)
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
