"""Fixture-based checks for the trial wheel gate, including non-native loader formats."""

from base64 import urlsafe_b64encode
import hashlib
import importlib.util
from pathlib import Path
from zipfile import ZipFile

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/check_wheel.py"
spec = importlib.util.spec_from_file_location("check_wheel", SCRIPT)
ci = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)

MAC = """module.so:
    @rpath/libSM_API.dylib (compatibility version 0.0.0, current version 0.0.0)
    /usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1351.0.0)
          cmd LC_RPATH
      cmdsize 32
         path @loader_path (offset 12)
"""
LINUX = """  0x0000000000000001 (NEEDED)  Shared library: [libSMLib.so]
  0x0000000000000001 (NEEDED)  Shared library: [libstdc++.so.6]
  0x0000000000000001 (NEEDED)  Shared library: [libm.so.6]
  0x000000000000001d (RUNPATH) Library runpath: [$ORIGIN]
"""
WINDOWS = """  Image has the following dependencies:

    SM_API.dll
    KERNEL32.dll
    python312.dll
    MSVCP140.dll
    VCRUNTIME140_1.dll
    api-ms-win-crt-runtime-l1-1-0.dll

  Summary
"""


@pytest.mark.parametrize("host,tag", [
    ("macos", "macosx_14_0_arm64"), ("windows", "win_amd64"), ("linux", "linux_x86_64"),
])
def test_abi_must_match_platform_and_filename(host, tag):
    name = f"watcad-{ci.VERSION}-cp312-cp312-{tag}.whl"
    info = f"Root-Is-Purelib: false\nTag: cp312-cp312-{tag}\n".encode()
    ci.check_abi(host, name, info)
    with pytest.raises(ValueError, match="ABI"):
        ci.check_abi(host, name, info.replace(b"cp312", b"cp313"))
    with pytest.raises(ValueError, match="ABI"):
        ci.check_abi(host, name.replace(tag, "any"), info)


@pytest.mark.parametrize("host,report,expected", [
    ("macos", MAC, "libsm_api.dylib"), ("linux", LINUX, "libsmlib.so"), ("windows", WINDOWS, "sm_api.dll"),
])
def test_dependencies(host, report, expected):
    assert ci.dependencies(host, report) == {expected}


@pytest.mark.parametrize("host,report", [
    ("macos", MAC.replace("@loader_path", "/tmp")),
    ("macos", MAC.replace("@rpath/", "/tmp/")),
    ("linux", LINUX.replace("$ORIGIN", "$ORIGIN:/opt")),
    ("linux", LINUX.replace("libSMLib.so", "libtbb.so.12")),
    ("windows", WINDOWS.replace("python312.dll", "python313.dll")),
    ("windows", WINDOWS.replace("KERNEL32.dll", "C:\\tmp\\SMLib.dll")),
    ("windows", ""),
])
def test_unexpected_libraries_and_search_paths(host, report):
    with pytest.raises(ValueError):
        ci.dependencies(host, report)


def test_notice_checks_and_unexpected_files(tmp_path, monkeypatch):
    files = {f"{ci.INFO}/{s}": b"" for s in ("METADATA", "WHEEL", "RECORD", "entry_points.txt")}
    for name in ci.LICENSES:
        if name.endswith("/LICENSE"):
            source = ci.ROOT / "LICENSE"
        elif name.endswith("/THIRD_PARTY_NOTICES.md"):
            source = ci.ROOT / "THIRD_PARTY_NOTICES.md"
        elif "pybind11" in name:
            source = ci.ROOT / "tools/smlib-native/pybind11-LICENSE.txt"
        elif "USD-BRep" in name:
            # No kernel checkout is needed to exercise this package check.
            continue
        else:
            source = ci.ROOT / "src" / name
        files[name] = source.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    for name, contents in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(contents)

    def audit(invalid=None):
        record = f"{ci.INFO}/RECORD"
        files[record] = (f"{record},,\n" + "".join(
            f"{n},sha256={urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip('=')},{len(data)}\n"
            for n, data in files.items() if n != record
        )).encode()
        if invalid is not None:
            files[record] = invalid(files[record])
        with ZipFile(tmp_path / "trial.whl", "w") as wheel:
            for name, value in files.items():
                wheel.writestr(name, value)
        with ZipFile(tmp_path / "trial.whl") as wheel:
            ci.check_contents(wheel, set(), (), tmp_path.resolve())

    with pytest.raises(ValueError, match="missing wheel files.*USD-BRep"):
        audit()
    kernel = "watcad/licenses/USD-BRep-Apache-2.0.txt"
    files[kernel] = b"unknown"
    with pytest.raises(ValueError, match="Unreviewed license.*USD-BRep"):
        audit()
    # Exercise the success path for the other notices with CRLF, then
    # verify that modifying the installed copy is also detected.
    del files[kernel]
    monkeypatch.delitem(ci.LICENSES, kernel)
    audit()
    for corrupt in (lambda b: b.replace(b"sha256=", b"sha512="), lambda b: b + b,
                    lambda b: b.split(b"\n", 1)[1], lambda b: b.replace(b",0\n", b",1\n")):
        with pytest.raises(ValueError, match="RECORD"):
            audit(corrupt)
    (tmp_path / "watcad/licenses/pybind11-LICENSE.txt").write_bytes(b"")
    with pytest.raises(ValueError, match="Installed file differs.*pybind11"):
        audit()
    files["watcad/extra.dll"] = b""
    with pytest.raises(ValueError, match="Unexpected.*extra.dll"):
        audit()
