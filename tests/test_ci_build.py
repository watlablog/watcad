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


def test_authenticated_build_context(monkeypatch, tmp_path):
    import json
    from argparse import Namespace

    args = Namespace(stage="check", platforms="windows,linux,macos", provenance=tmp_path / "context.json")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_RUN_ID", "234")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    info = dict(sha="a"*40, kernel_commit=build.KERNEL, python="3.12.16", platform="linux", architecture="x86_64")
    context = dict(info, stage="check", schema_version=2, run_id="234", run_attempt=2,
                   platforms=["linux", "macos", "windows"], abi="cp312", kernel_patches={"test": "f"*64})
    args.provenance.write_text(json.dumps(context))
    assert build.build_context(args, info) == context
    for key in context:
        args.provenance.write_text(json.dumps(context | {key: None}))
        with pytest.raises(RuntimeError):
            build.build_context(args, info)
    args.provenance = None
    with pytest.raises(RuntimeError, match="Missing"):
        build.build_context(args, info)
