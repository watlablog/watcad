"""Release gates with synthetic archives and audit reports. No compiler or network."""

import importlib.util
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/release_wheel.py"
spec = importlib.util.spec_from_file_location("release_wheel", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
audit = release.audit


@pytest.mark.parametrize("host,platform,approved", [
    ("macos", "macosx_14_0_arm64", True), ("linux", "manylinux_2_34_x86_64", True),
    ("windows", "win_amd64", False), ("macos", "macosx_15_0_arm64", False),
    ("macos", "macosx_14_0_x86_64", False), ("linux", "linux_x86_64", False),
    ("linux", "manylinux_2_34_x86_64.linux_x86_64", False), ("linux", "manylinux_2_35_x86_64", False),
])
def test_release_tags_are_exact(host, platform, approved):
    tag = "cp312-cp312-" + platform
    name = f"watcad-{audit.VERSION}-{tag}.whl"
    info = f"Root-Is-Purelib: false\nTag: {tag}\n".encode()
    if approved:
        audit.check_abi(host, name, info, release=True)
        with pytest.raises(ValueError, match="ABI"):
            audit.check_abi(host, name, info + b"Tag: py3-none-any\n", release=True)
    else:
        with pytest.raises(ValueError, match="ABI"):
            audit.check_abi(host, name, info, release=True)


def test_release_metadata_and_compatibility_extras():
    project = release.PROJECT
    fields = ["Metadata-Version: 2.4", "Name: watcad", f"Version: {project['version']}",
              f"Summary: {project['description']}", "Requires-Python: <3.13,>=3.12",
              "License-Expression: MIT", "License-File: LICENSE", "Description-Content-Type: text/markdown",
              "Provides-Extra: gui", "Provides-Extra: sim"]
    fields.extend(f"Project-URL: {k}, {v}" for k, v in project["urls"].items())
    fields.extend(f"Requires-Dist: {dep}" for dep in project["dependencies"])
    readme = (audit.ROOT / project["readme"]).read_text(encoding="utf-8")
    meta = ("\n".join(fields) + "\n\n" + readme).encode()
    entry_points = b"[console_scripts]\nwatcad = watcad.cli:main\n"
    release.check_metadata(meta, entry_points)
    for key in (b"Name:", b"License-Expression:", b"License-File:", b"Requires-Dist:",
                b"Requires-Python:", b"Provides-Extra:", b"Project-URL:", b"Version: " + audit.VERSION.encode()):
        with pytest.raises(ValueError):
            release.check_metadata(meta.replace(key, b"Other:", 1), entry_points)
    with pytest.raises(ValueError, match="dependencies"):
        release.check_metadata(b"Requires-Dist: extra\n" + meta, entry_points)
    with pytest.raises(ValueError, match="description"):
        release.check_metadata(meta + b"!", entry_points)
    with pytest.raises(ValueError, match="entry points"):
        release.check_metadata(meta, entry_points + b"extra = extra:main\n")
    deps = {r.name.lower(): r for r in map(release.Requirement, project["dependencies"])}
    assert all(deps[name].marker is None for name in ("pyside6", "pyvistaqt", "scikit-fem", "gmsh"))
    assert str(deps["secretstorage"].marker) == 'sys_platform == "linux"'
    assert project["optional-dependencies"] == {"gui": [], "sim": []}


def test_shared_object_platform_and_architecture():
    linux = b"\x7fELF\x02\x01\x01" + bytes(9) + b"\x03\x00\x3e\x00"
    darwin = b"\xcf\xfa\xed\xfe\x0c\x00\x00\x01" + bytes(4) + b"\x08\x00\x00\x00"
    release.check_binary_header("linux", "lib.so", linux)
    release.check_binary_header("macos", "extension.so", darwin)
    for host, name, binary in (("linux", "lib.so", darwin), ("macos", "ext.so", linux),
                               ("macos", "lib.dylib", darwin), ("linux", "lib.so", linux[:-2] + b"\xb7\x00")):
        with pytest.raises(ValueError):
            release.check_binary_header(host, name, binary)


def test_linux_requires_policy_evidence_beyond_filename():
    report = dict(version=1, wheel="example.whl", overall_tag="manylinux_2_34_x86_64",
                  external_libs={}, pure=False, unsupported_isa=False, pyfpe=False, ucs2=False)
    release.check_linux_policy(report, "example.whl")
    release.check_linux_policy(report | dict(overall_tag="manylinux_2_28_x86_64"), "example.whl")
    for change in (dict(version=2), dict(wheel="other.whl"), dict(overall_tag="manylinux_2_39_x86_64"),
                   dict(overall_tag="linux_x86_64"), dict(external_libs={"libfoo.so": None}),
                   dict(pure=True), dict(unsupported_isa=True), dict(ucs2=True)):
        with pytest.raises(ValueError, match="policy"):
            release.check_linux_policy(report | change, "example.whl")


@pytest.mark.parametrize("name,symlink", [
    ("watcad/", False), ("watcad/../", False), ("watcad/", True), ("watcad/lib.so", True),
])
def test_repaired_zip_directory_entries(tmp_path, name, symlink):
    archive = tmp_path / "example.whl"
    entry = ZipInfo(name)
    if symlink:
        entry.external_attr = 0o120777 << 16
    with ZipFile(archive, "w") as wheel:
        wheel.writestr(entry, b"")
    with ZipFile(archive) as wheel:
        # Only an expected directory can advance to file-set validation.
        expected = "missing wheel files" if name == "watcad/" and not symlink else "Unsafe"
        with pytest.raises(ValueError, match=expected):
            audit.check_contents(wheel, set(), ())


@pytest.mark.parametrize("host", ["macos", "linux"])
def test_only_checked_wheel_reaches_output(tmp_path, monkeypatch, host):
    calls = []
    raw, final = b"compiled", b"repaired"
    work, out = tmp_path / "build", tmp_path / "dist"
    monkeypatch.setattr(audit, "check_environment", lambda platform: None)
    monkeypatch.setattr(release, "check_build_inputs", lambda platform: None)
    monkeypatch.setattr(release.ci, "check_tags", lambda path: None)
    monkeypatch.setattr(release.os, "environ", {})

    def command(*cmd):
        if cmd[:2] == ("uv", "build"):
            (work / "raw").mkdir()
            (work / "raw" / "raw.whl").write_bytes(raw)
        elif cmd[:2] == ("auditwheel", "repair"):
            assert "--only-plat" in cmd and cmd[cmd.index("--plat") + 1] == "manylinux_2_34_x86_64"
            assert "--exclude" not in cmd and "--disable-isa-ext-check" not in cmd
            (work / "repaired").mkdir()
            (work / "repaired" / "final.whl").write_bytes(final)
        else:
            assert cmd[0] == "ctest"

    monkeypatch.setattr(release.ci, "run", command)
    monkeypatch.setattr(release, "check_archive",
                        lambda platform, wheel, raw=False: calls.append((wheel.name, raw)))
    release.build_release(host, work, out)
    expected = [("raw.whl", True), ("final.whl", False)] if host == "linux" else [("raw.whl", False)]
    assert calls == expected
    assert release.single_wheel(out).read_bytes() == (final if host == "linux" else raw)
    with pytest.raises(ValueError, match="fresh"):
        release.build_release(host, work, out)


def test_release_build_requires_both_revisions_and_manylinux_environment(monkeypatch):
    sha = "f" * 40
    monkeypatch.setattr(release.os, "environ", dict(GITHUB_ACTIONS="true", GITHUB_SHA=sha,
                                                   AUDITWHEEL_PLAT="manylinux_2_34_x86_64"))
    revisions = {audit.ROOT: sha, audit.ROOT / "usd-brep": audit.KERNEL}
    checked = []
    monkeypatch.setattr(release.ci, "output", lambda *args, cwd: revisions[cwd])
    monkeypatch.setattr(release.ci, "run", lambda *args, cwd: checked.append((cwd, args)))
    monkeypatch.setattr(release.os, "confstr", lambda key: "glibc 2.34", raising=False)
    monkeypatch.setattr(release.sys, "base_prefix", "/opt/python/cp312-cp312")
    release.check_build_inputs("linux")
    assert checked == [(path, ("git", "diff", "--quiet", "HEAD")) for path in revisions]
    monkeypatch.setattr(release.os, "confstr", lambda key: "glibc 2.39")
    with pytest.raises(ValueError, match="manylinux"):
        release.check_build_inputs("linux")
    for path, expected in revisions.items():
        revisions[path] = "0" * 40
        with pytest.raises(ValueError, match="revision"):
            release.check_build_inputs("macos")
        revisions[path] = expected
    del release.os.environ["GITHUB_SHA"]
    with pytest.raises(ValueError, match="Missing"):
        release.check_build_inputs("macos")
