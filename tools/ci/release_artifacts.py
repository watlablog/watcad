"""Bind both release wheels and the eight round trips to the reviewed run.

Only files verified here can enter the upload directory. No dependency on the
package, PyPI client, or other external Python code in the OIDC job.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lineage as trace
import release_status as status
from artifact_io import GitHub
from check_wheel import RELEASE_TAGS
from lineage import ROOT, parsed, require, sha256

HOSTS = sorted(RELEASE_TAGS)
STAGES = ("create", "edit", "check")
QUICK_CASES = {f"beam-global-p{order}-h{size}" for order in (1, 2) for size in (10, 5)} | {
    f"{model}-rim-p{order}-h8-n{n}" for model in ("exact", "quarter", "full")
    for order in (1, 2) for n in (16, 32)}
STEPS = {"Validate release inputs", "Test installed release", "Seal results", "Upload immutable evidence"}
DOCUMENTS = {"Assembly.watProduct", "Plate.watPart", "Bolt.watPart", "Cantilever Beam Report.watSim",
             "Cantilever Beam.watPart"}


def wheel_name(host):
    return f"watcad-{status.VERSION}-cp312-cp312-{RELEASE_TAGS[host]}.whl"


def config(env):
    native = ROOT / "tools/smlib-native"
    recipes = [native / "CMakeLists.txt", *sorted(native.glob("cmake/*.cmake"))]
    return dict(schema_version=1, repository=status.REPO, repository_id=int(env["GITHUB_REPOSITORY_ID"]),
                workflow=status.WORKFLOW, workflow_hash=sha256(status.registered_workflow()),
                run_id=env["GITHUB_RUN_ID"], sha=env["GITHUB_SHA"], mode=env["MODE"], version=status.VERSION,
                abi="cp312", platforms=HOSTS, kernel_commit=trace.KERNEL,
                kernel_patches={p.name: sha256(p.read_bytes()) for p in recipes},
                lock_sha256=sha256((ROOT / "uv.lock").read_bytes()))


def name(common, stage, host, job):
    return "release-" + trace.artifact_name(common, stage, host, job)


def quick_summary(summary):
    # As in verification.api._status, report coarse-mesh accuracy separately
    # from the mandatory calculation, quality and equilibrium checks.
    rows = summary["cases"]
    require(summary["status"] == "QUICK OK" and summary["acceptance"] == "NOT RUN"
            and len(rows) == len(QUICK_CASES) and {row["id"] for row in rows} == QUICK_CASES
            and all(row["kernel"] == trace.KERNEL and row["status"] in ("PASS", "FAIL")
                    and all(row["checks"][key] is True for key in ("quality", "equilibrium", "moment"))
                    for row in rows), "Incomplete structural Quick checks")
    return sorted(row["id"] for row in rows if row["status"] == "FAIL")


def files_for(files, stage, host):
    report = parsed(files["smoke.json"])
    origin = next(h for h in HOSTS if h != host) if stage == "edit" else host
    require(report["platform"] == host and report["origin"] == origin and report["stage"] == stage
            and report["checks"] == ["product", "simulation", "python", "markdown"]
            and report["kernel_commit"] == trace.KERNEL
            and set(report["documents"]) == {"product", "simulation", "sha256"}, "Wrong smoke coverage")
    expected = {"smoke.json"}
    if stage == "check":
        trace.verify_routes(report, set(HOSTS), host)
    else:
        require(set(report["models"]) == trace.MODELS, "Missing test models")
        expected.update(f"{origin} {model} 試験.watPart" for model in trace.MODELS)
        expected.update(DOCUMENTS)
        require(report["documents"]["sha256"] == {p: sha256(files[p]) for p in DOCUMENTS},
                "Document checksum mismatch")
    if stage == "create":
        expected.add(wheel_name(host))
        expected.add("quick.json")
        quick_summary(parsed(files["quick.json"]))
        require(0 < len(files[wheel_name(host)]) < 100 * 1024**2, "Invalid wheel size")
    require(set(files) == expected and all(files.values()), "Missing or unexpected release files")
    return {key: sha256(files[key]) for key in sorted(files)}


def resolve(api, common, attempt, stage, host=None, *, quick_results=None):
    root = "actions/runs/" + common["run_id"]
    jobs = trace.pages(api, root + "/jobs?filter=all", "jobs")
    artifacts = [] if stage == "create" else trace.pages(api, root + "/artifacts", "artifacts")
    audit, wheels, versions = [], {}, {}
    previous = {}
    for level in STAGES:
        if level == stage:
            break
        current, parents = {}, list(audit)
        for os_name in HOSTS:
            try:
                steps = STEPS | ({"Build and audit native wheel"} if level == "create" else set())
                job = trace.job_for(jobs, common, attempt, level, os_name, required_steps=steps)
                item = trace.artifact_for(artifacts, common, name(common, level, os_name, job), branch="main")
                files = api.archive(item)
                manifest = parsed(files.pop("manifest.json"))
                python = versions.setdefault(os_name, manifest["python"])
                expected = trace.context(common, level, os_name, job, python, parents)
                require(manifest == dict(expected, files=files_for(files, level, os_name)),
                        "Wrong release configuration, lineage or file hash")
                report = parsed(files["smoke.json"])
                if level != "check":
                    origin = report["origin"]
                    parts = {p: value for p, value in files.items() if p.endswith(" 試験.watPart")}
                    created = {}
                    if level == "edit":
                        source = parsed(previous[origin]["smoke.json"])
                        created[origin] = {"models": {origin: source["models"]}}
                        require(all(source["documents"][k] == report["documents"][k]
                                    for k in ("product", "simulation")), "Peer document identity changed")
                    trace.verify_parts({**parts, "manifest.json": files["smoke.json"]},
                                       dict(stage=level, models={origin: report["models"]}), {origin}, created)
                if level == "create":
                    filename = wheel_name(os_name)
                    wheels[filename] = files.pop(filename)
                    if quick_results is not None:
                        quick_results[os_name] = quick_summary(parsed(files["quick.json"]))
                    del files["quick.json"]
                elif level == "check":
                    peer = next(h for h in HOSTS if h != os_name)
                    require(parsed(files["smoke.json"])["documents"] ==
                            parsed(previous[peer]["smoke.json"])["documents"], "Stale peer results")
                audit.append(dict(stage=level, platform=os_name, run_attempt=job["run_attempt"],
                                  job_id=job["id"], artifact_id=item["id"], digest=item["digest"]))
                current[os_name] = files
            except (KeyError, IndexError, AttributeError, TypeError, ValueError) as error:
                raise ValueError(f"Rerun {level} ({os_name}) and dependents. {error}") from None
        previous = current
    if stage == "gate":
        return audit, wheels
    job = trace.job_for(jobs, common, attempt, stage, host, running=True)
    python = platform.python_version()
    require(versions.get(host, python) == python, "Python changed; rerun create")
    metadata = trace.context(common, stage, host, job, python, audit)
    peer = next(h for h in HOSTS if h != host)
    return metadata, name(common, stage, host, job), previous.get(peer, {}), wheels.get(wheel_name(host))


def output(key, value):
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        print(f"{key}={value}", file=stream)


def prepare(folder, stage, host, common, attempt):
    status.check(env=os.environ)
    api = GitHub(os.environ.pop("GH_TOKEN"))
    meta, label, peer, wheel = resolve(api, common, attempt, stage, host)
    folder.mkdir()
    (folder / "context.json").write_text(json.dumps(meta), encoding="utf-8")
    if wheel is not None:
        (folder / "wheel").mkdir()
        (folder / "wheel" / wheel_name(host)).write_bytes(wheel)
        (folder / "peer").mkdir()
        for key, data in peer.items():
            (folder / "peer" / key).write_bytes(data)
    output("artifact", label)


def seal(folder, stage, host):
    context = parsed((folder / "context.json").read_bytes())
    directory = folder / "out"
    if stage == "create":
        (directory / wheel_name(host)).write_bytes((folder / "wheel" / wheel_name(host)).read_bytes())
        (directory / "quick.json").write_bytes((folder / "structural" / "summary.json").read_bytes())
    require(all(p.is_file() and not p.is_symlink() for p in directory.iterdir()), "Unexpected artifact entry")
    files = {p.name: p.read_bytes() for p in directory.iterdir()}
    context["files"] = files_for(files, stage, host)
    (directory / "manifest.json").write_text(json.dumps(context, indent=2) + "\n", encoding="utf-8")


def fingerprint(common, audit, hashes):
    value = dict(config=common, artifacts=audit, wheels=hashes)
    return sha256(json.dumps(value, sort_keys=True).encode())


def phrase(common, attempt, digest):
    return f"{common['mode']} {common['run_id']}/{attempt} {digest}"


def pending(common, attempt, digest, hashes, existing, reviews, identifier):
    if existing is None:
        return sorted(hashes)
    require(common["mode"] == "publish" and attempt > 1 and existing
            and existing.items() < hashes.items(), "Existing project, different build, or already complete")
    require(any((r.get("comment") or "").strip() in {phrase(common, n, digest) for n in range(1, attempt)}
                and r.get("state") == "approved" and r["user"]["login"] == status.OWNER
                and any(e["name"] == "pypi" and e["id"] == identifier for e in r["environments"])
                for r in reviews), "No earlier approval of this identical manifest in this run")
    return sorted(hashes.keys() - existing.keys())


def gate(common, attempt, action):
    identifier = status.authorize(status.get, env=os.environ)
    api = GitHub(os.environ.pop("GH_TOKEN"))
    quick_results = {}
    audit, wheels = resolve(api, common, attempt, "gate", quick_results=quick_results)
    hashes = {key: sha256(data) for key, data in wheels.items()}
    digest = fingerprint(common, audit, hashes)
    trace.summarize(common, attempt, audit)
    if action == "installed":
        require(status.pypi_files() == hashes, "Published files changed")
        ready = Path(os.environ["RUNNER_TEMP"]) / "release" / "wheel"
        ready.mkdir(parents=True)
        filename = wheel_name(os.environ["HOST"])
        (ready / filename).write_bytes(wheels[filename])
        return
    if action == "published":
        for _ in range(12):
            if status.pypi_files() == hashes:
                print("PASS Both files on PyPI match the approved SHA-256 digests")
                return
            time.sleep(10)
        raise ValueError("Incomplete release or PyPI checksum mismatch. Review before recovery.")
    reviews = api.get(f"actions/runs/{common['run_id']}/approvals")
    remaining = pending(common, attempt, digest, hashes, status.pypi_files(), reviews, identifier)
    comment = phrase(common, attempt, digest)
    if action == "review":
        output("digest", digest)
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
            print(f"\n### {common['mode']} · watcad {status.VERSION} · 8/8 Part routes\n", file=stream)
            print(f"Commit \x60{common['sha']}\x60\n", file=stream)
            for key, value in hashes.items():
                print(f"- \x60{key}\x60 SHA-256 \x60{value}\x60", file=stream)
            for host, missed in quick_results.items():
                print(f"\n**{host}** · Quick calculations 16/16 · Full acceptance NOT RUN · "
                      f"Accuracy targets missed: {', '.join(missed) or 'none'}", file=stream)
            print("\n" + status.PENDING + "\n\nApprove only after testing both create wheels on real machines.",
                  "\n\nFiles pending: " + ", ".join(remaining), "\n\nReview comment:\n\n    " + comment, file=stream)
        return
    require(digest == os.environ["REVIEWED_DIGEST"] and action == common["mode"], "Reviewed inputs changed")
    # A rerun of just the protected job also needs a fresh explicit approval.
    status.require_approval(reviews, identifier, comment)
    if action == "publish":
        directory = ROOT / "dist"
        directory.mkdir()
        for filename in remaining:
            (directory / filename).write_bytes(wheels[filename])
    print(f"PASS {action} approval and release digests")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "seal", "review", "check", "publish", "published", "installed"))
    args = parser.parse_args()
    common = config(os.environ)
    attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    if args.action in ("prepare", "seal"):
        folder = Path(os.environ["RUNNER_TEMP"]) / "release"
        host, stage = os.environ["HOST"], os.environ["GITHUB_JOB"]
        require(host in HOSTS and stage in STAGES, "Unexpected job")
        if args.action == "prepare":
            prepare(folder, stage, host, common, attempt)
        else:
            seal(folder, stage, host)
    else:
        gate(common, attempt, args.action)


if __name__ == "__main__":
    main()
