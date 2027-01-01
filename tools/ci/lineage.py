"""Bind immutable uploads to the jobs that the current Actions attempt depends on.

Only this read-only step gets a token. Pass plain input data and the expected
producer identity to the isolated build. Never execute files from artifacts.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
REPO = "watlablog/watcad"
BRANCH = "codex/cross-platform-mvp"
WORKFLOW = ".github/workflows/build.yml"
KERNEL = "9701dd0cf4b8f4fe379290b3032e9407deb220df"
MACHINES = {"macos": "arm64", "linux": "x86_64", "windows": "AMD64"}
STAGES = ("create", "edit", "check", "candidate")
MODELS = {"plate", "fillet", "boolean", "pattern"}
AUTH = "Check administrator, revision and reviewed workflow"
FETCH = "Validate artifact lineage and fetch inputs"
BUILD = "Verify native installation and document identity"
UPLOAD = "Share synthetic Parts or route report for one day"
TRIAL = "Retain administrator-requested trial build only"
RECHECK = "Recheck administrator before candidate upload"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def configuration(env):
    # Use Git's LF representation on Windows as well. Track all build-copy
    # adjustments, including the Linux include shim, not just the SMLib pin.
    native = ROOT / "tools/smlib-native"
    recipes = [native / "CMakeLists.txt", *sorted(native.glob("cmake/*.cmake"))]
    patches = {p.name: sha256(p.read_bytes().replace(b"\r\n", b"\n")) for p in recipes}
    hosts = sorted(env["PLATFORMS"].split(","))
    mode = env["MODE"]
    require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_REF"] == "refs/heads/" + BRANCH
            and env["GITHUB_WORKFLOW_REF"] == f'{REPO}/{WORKFLOW}@refs/heads/{BRANCH}'
            and mode in ("diagnostics", "verify", "candidate")
            and set(hosts) <= MACHINES.keys() and len(set(hosts)) == len(hosts)
            and all(re.fullmatch("[a-f0-9]{40}", env[k]) for k in ("GITHUB_SHA", "WORKFLOW_BLOB"))
            and all(re.fullmatch("[1-9][0-9]*", env[k]) for k in
                    ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT", "WORKFLOW_ID", "GITHUB_REPOSITORY_ID")),
            "Invalid approved workflow context")
    approval = None
    if mode == "candidate":
        require(set(hosts) == MACHINES.keys() and env["VERIFIED"] != env["GITHUB_RUN_ID"]
                and all(re.fullmatch("[1-9][0-9]*", env[k]) for k in ("VERIFIED", "VERIFIED_ATTEMPT")),
                "Missing independent verify approval")
        approval = dict(run_id=env["VERIFIED"], run_attempt=int(env["VERIFIED_ATTEMPT"]))
    return dict(schema_version=2, repository=REPO, repository_id=int(env["GITHUB_REPOSITORY_ID"]),
                workflow=WORKFLOW, workflow_id=int(env["WORKFLOW_ID"]), workflow_blob=env["WORKFLOW_BLOB"],
                mode=mode, verified=approval, run_id=env["GITHUB_RUN_ID"], sha=env["GITHUB_SHA"],
                kernel_commit=KERNEL, kernel_patches=patches, platforms=hosts, abi="cp312")


def artifact_name(common, stage, host, job):
    label = f"EXPERIMENTAL-{host}-{common['sha']}" if stage == "candidate" else f"{stage}-{host}"
    return f"{label}-{common['run_id']}-a{job['run_attempt']}-j{job['id']}"


def pages(api, endpoint, field):
    results = []
    sep = "&" if "?" in endpoint else "?"
    for page in range(1, 11):
        data = api.get(f"{endpoint}{sep}per_page=100&page={page}")
        results.extend(data[field])
        if len(results) == data["total_count"]:
            require(len({r["id"] for r in results}) == len(results), "Duplicate GitHub API records")
            return results
        require(len(data[field]) == 100, "Incomplete GitHub API results")
    raise ValueError("Too many attempts to verify safely")


def job_for(jobs, common, attempt, stage, host, *, running=False, required_steps=None):
    rows = [j for j in jobs if j["name"] == f"{stage} ({host})"]
    current = [j for j in rows if j["run_attempt"] == attempt]
    require(len(current) == 1, "Missing or ambiguous effective job")
    active = current[0]
    if running:
        require(active["status"] == "in_progress" and active["runner_id"], "Expected a running job")
        producer = active
    else:
        # GitHub assigns fresh job IDs to inherited successes. Their execution
        # times and runner are copied. Only the original execution uploaded data.
        keys = ("started_at", "completed_at", "runner_id", "runner_name")
        require(all(active[k] for k in keys), "Incomplete producer execution identity")
        originals = [j for j in rows if 0 < j["run_attempt"] <= attempt
                     and all(j[k] == active[k] for k in keys)]
        producer = min(originals, key=lambda j: j["run_attempt"])
        require(len({j["run_attempt"] for j in originals}) == len(originals),
                "Ambiguous producer execution")
        required = {AUTH, FETCH, BUILD, TRIAL if stage == "candidate" else UPLOAD}
        if stage == "candidate":
            required.add(RECHECK)
        if required_steps is not None:
            required = required_steps
        for j in (active, producer):
            require(j["status"] == "completed" and j["conclusion"] == "success"
                    and required <= {s["name"] for s in j["steps"] if s["conclusion"] == "success"},
                    "Required producer steps did not succeed")
    for j in (active, producer):
        require(j["run_id"] == int(common["run_id"]) and j["head_sha"] == common["sha"]
                and type(j["id"]) is int and j["id"] > 0, "Wrong job scope")
    return producer


def context(common, stage, host, job, python, inputs):
    require(re.fullmatch(r"3\.12\.\d+", python), "Expected CPython 3.12")
    return dict(common, stage=stage, platform=host, architecture=MACHINES[host], python=python,
                run_attempt=job["run_attempt"], job_id=job["id"], inputs=inputs)


def artifact_for(artifacts, common, name, *, branch=BRANCH):
    matches = [a for a in artifacts if a["name"] == name]
    require(len(matches) == 1, "Missing or duplicate upload for the effective job")
    item = matches[0]
    run = item["workflow_run"]
    require(run["id"] == int(common["run_id"]) and run["head_sha"] == common["sha"]
            and run["head_branch"] == branch
            and run["repository_id"] == run["head_repository_id"] == common["repository_id"],
            "Artifact belongs to a different repository, run, commit or branch")
    require(item["expired"] is False, "Artifact expired")
    return item


def parsed(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON key")
        return result
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def verify_parts(files, report, origins, created):
    require(set(report["models"]) == origins, "Missing or unexpected origin")
    names = {"manifest.json"}
    for origin, models in report["models"].items():
        require(set(models) == MODELS, "Incomplete model set")
        for model, record in models.items():
            filename = f"{origin} {model} 試験.watPart"
            names.add(filename)
            if report["stage"] == "edit":
                before, record = record["before"], record["after"]
                require(before == created[origin]["models"][origin][model]
                        and before["document_id"] == record["document_id"]
                        and all(before[k] != record[k] for k in
                                ("model_revision", "save_revision", "definition", "sha256")),
                        "Wrong source revision or edit")
            require(all(record[k] for k in ("document_id", "model_revision", "save_revision", "definition"))
                    and record["sha256"] == sha256(files[filename]), "Part transfer mismatch")
    require(set(files) == names, "Unexpected Part files")


def verify_routes(report, hosts, host):
    expected = {(host, p, m) for p in hosts - {host} for m in MODELS}
    rows = report["passed"]
    require(report["count"] == len(rows) == len(expected)
            and {(r["origin"], r["editor"], r["model"]) for r in rows} == expected,
            "Incomplete or duplicate round trips")


def verify_trial(files, host, check):
    tests = parsed(files["test-summary.json"])
    wheel = tests["wheel"]
    expected = {wheel, "build-info.json", "test-summary.json", "compatibility-summary.json",
                "EXPERIMENTAL.txt", "THIRD_PARTY_NOTICES.md"}
    require(set(files) == expected | {"SHA256SUMS"} and wheel.endswith(".whl") and files[wheel]
            and files["SHA256SUMS"] == "".join(
                f"{sha256(files[name])}  {name}\n" for name in sorted(expected)).encode()
            and files["compatibility-summary.json"] == check,
            "Incomplete candidate, digest or check report mismatch")
    require(tests["stage"] == "candidate" and tests["passed"] > 0
            and (host != "macos" or tests["narrow_passed"] > 0)
            and tests["smoke"]["plate_holes"] == [0, 1, 4] and len(tests["smoke"]["parts"]) == 3,
            "Incomplete candidate test results")


def resolve(api, common, attempt, stage, host=None, *, python=None):
    """Follow effective dependencies from create forward. No fallback to old uploads."""
    root = "actions/runs/" + common["run_id"]
    jobs = pages(api, root + "/jobs?filter=all", "jobs")
    artifacts = [] if stage == "create" else pages(api, root + "/artifacts", "artifacts")
    hosts = set(common["platforms"])
    previous, created, checks, versions, audit = {}, {}, {}, {}, []
    if stage == "gate":
        levels = STAGES if common["mode"] == "candidate" else STAGES[:-1]
    else:
        levels = STAGES[:STAGES.index(stage)]
    for level in levels:
        parents = [item[0] for item in previous.values()]
        current = {}
        for os_name in common["platforms"]:
            try:
                job = job_for(jobs, common, attempt, level, os_name)
                name = artifact_name(common, level, os_name, job)
                item = artifact_for(artifacts, common, name)
                files = api.archive(item)
                key = {"candidate": "build-info.json", "check": "compatibility-summary.json"}.get(
                    level, "manifest.json")
                data = parsed(files[key])
                version = versions.setdefault(os_name, data["python"])
                expected = context(common, level, os_name, job, version, parents)
                require(all(data[k] == v for k, v in expected.items()),
                        "Wrong producer, build configuration or stale upstream dependencies")
                if level in ("create", "edit"):
                    origins = {os_name} if level == "create" else hosts - {os_name}
                    verify_parts(files, data, origins, created)
                    if level == "create":
                        created[os_name] = data
                elif level == "check":
                    require(set(files) == {key}, "Unexpected check files")
                    verify_routes(data, hosts, os_name)
                    checks[os_name] = files[key]
                else:
                    verify_trial(files, os_name, checks[os_name])
                ref = dict(stage=level, platform=os_name, run_attempt=job["run_attempt"],
                           job_id=job["id"], artifact_id=item["id"], digest=item["digest"])
                audit.append(ref)
                # Do not accumulate large trial wheels in memory.
                current[os_name] = (ref, files if level != "candidate" else None)
                del files
            except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
                reason = str(exc) if type(exc) is ValueError else "Malformed artifact or API record"
                raise ValueError(f"Rerun {level} ({os_name}) and dependents. {reason}") from None
        previous = current
    if stage == "gate":
        return audit
    require(host in hosts, "Wrong host")
    require(versions.get(host, python) == python, f"Python version changed. Rerun create ({host})")
    job = job_for(jobs, common, attempt, stage, host, running=True)
    info = context(common, stage, host, job, python, [row[0] for row in previous.values()])
    inputs = {h: row[1] for h, row in previous.items() if stage != "candidate" or h == host}
    return info, artifact_name(common, stage, host, job), inputs, audit


def summarize(common, attempt, audit):
    print(f"Validated {len(audit)} input artifacts for run {common['run_id']} attempt {attempt}")
    rows = ["### Validated artifact lineage", "",
            "| Stage | OS | Attempt | Job ID | Artifact ID | Digest |", "|---|---|---|---|---|---|"]
    for item in audit:
        print(json.dumps(item))
        rows.append("| {stage} | {platform} | {run_attempt} | {job_id} | {artifact_id} | {digest} |".format(**item))
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        print("\n".join(rows), file=summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--host", choices=MACHINES)
    action.add_argument("--gate", action="store_true")
    args = parser.parse_args()
    # -I excludes the script directory. Load this checked-out transport only.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from artifact_io import GitHub
    api = GitHub(os.environ.pop("GH_TOKEN"))
    common = configuration(os.environ)
    attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    stage = os.environ["GITHUB_JOB"]
    if args.gate:
        require(stage == "gate", "Expected final gate")
        audit = resolve(api, common, attempt, stage)
        summarize(common, attempt, audit)
        print(f"Verified {len(common['platforms']) * (len(common['platforms']) - 1) * len(MODELS)} routes")
        return
    require(stage in STAGES and (stage != "candidate" or common["mode"] == "candidate"),
            "Unexpected build job")
    info, name, inputs, audit = resolve(api, common, attempt, stage, args.host, python=platform.python_version())
    temp = Path(os.environ["RUNNER_TEMP"])
    for peer, files in inputs.items():
        folder = temp / "watcad/input"
        if stage != "candidate":
            folder /= peer
        folder.mkdir(parents=True)
        for filename, data in files.items():
            (folder / filename).write_bytes(data)
    with (temp / "watcad-context.json").open("x", encoding="utf-8") as f:
        json.dump(info, f)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        print("artifact_name=" + name, file=output)
    summarize(common, attempt, audit)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, TypeError, ValueError) as exc:
        sys.exit(f"Artifact verification failed: {exc}")
