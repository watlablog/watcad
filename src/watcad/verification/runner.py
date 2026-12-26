"""One child per experiment, with cooperative cancellation between and during solves."""
from dataclasses import asdict
import subprocess
import sys
from time import perf_counter

from ..sim.study import write_json


def execute(case, folder, budget, cancelled):
    folder.mkdir(parents=True)
    write_json(folder / "case.json", asdict(case))
    start = perf_counter()
    with (folder / "worker.log").open("w", encoding="utf-8") as out:
        command = [sys.executable, "-u", "-m", "watcad.verification.benchmark", str(folder), str(budget)]
        with subprocess.Popen(command, stdout=out, stderr=subprocess.STDOUT) as proc:
            try:
                while proc.poll() is None:
                    if cancelled():
                        return
                    try:
                        proc.wait(timeout=.15)
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
    meta = dict(wall_s=perf_counter()-start, code=proc.returncode)
    if not proc.returncode:
        (folder / "worker.log").replace(folder / "solver.log")
    if proc.returncode:
        lines = (folder / "worker.log").read_text(encoding="utf-8", errors="replace").splitlines()
        meta["reason"] = lines[-1] if lines else f"Worker exited with code {proc.returncode}"
    write_json(folder / "worker.json", meta)
    return meta
