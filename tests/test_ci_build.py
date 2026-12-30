"""Exercise Windows runner discovery without running any external tool."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/ci/build.py"
spec = importlib.util.spec_from_file_location("ci_build", SCRIPT)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


@pytest.mark.parametrize("version", ["17.14", "18.13"])
@pytest.mark.parametrize("architecture", ["x64", "x86"])
def test_visual_studio_discovery(tmp_path, monkeypatch, version, architecture):
    root = tmp_path / "Program Files" / version
    batch = root / "Common7/Tools/VsDevCmd.bat"
    batch.parent.mkdir(parents=True)
    batch.touch()
    env = {"ProgramFiles(x86)": str(tmp_path)}
    monkeypatch.setattr(build.os, "environ", env)

    def discover(*args):
        assert args[args.index("-requires") + 1] == "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"
        interval = args[args.index("-version") + 1]
        low, high = map(float, interval[1:-1].split(","))
        return str(root) if low <= float(version) < high else ""

    def activate(command, **kwargs):
        assert f'call "{batch}"' in command
        assert "-arch=x64" in command and "-host_arch=x64" in command
        return f"VSCMD_ARG_TGT_ARCH={architecture}\r\n"

    monkeypatch.setattr(build.shutil, "which", lambda name: name if "VSCMD_ARG_TGT_ARCH" in env else None)
    monkeypatch.setattr(build, "output", discover)
    monkeypatch.setattr(build.subprocess, "check_output", activate)
    if architecture == "x64":
        build.msvc()
        assert env["VSCMD_ARG_TGT_ARCH"] == "x64"
    else:
        with pytest.raises(RuntimeError, match="activate"):
            build.msvc()
