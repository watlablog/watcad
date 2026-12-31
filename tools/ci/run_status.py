"""Dispatch, follow and selectively rerun the approved WATCAD MVP branch.

No push, merge, permission changes, candidate builds, or automated code execution
from CI logs. Dispatch or retry only with the developer's authorization.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".local/ci/run-status.json"
REPO = "watlablog/watcad"
BRANCH = "codex/cross-platform-mvp"
WORKFLOW = ".github/workflows/build.yml"
SYSTEMS = {"all": ("macos", "linux", "windows"), "macos-linux": ("macos", "linux"),
           **{name: (name,) for name in ("macos", "linux", "windows")}}
FIELDS = ("databaseId,workflowDatabaseId,headBranch,headSha,event,attempt,displayTitle,"
          "status,conclusion,jobs,createdAt")
CAUSE = re.compile(r"[a-z][a-z0-9-]{2,63}")
RETRY_DELAYS = (60, 180)
ALLOCATION_ERROR = "The job was not acquired by Runner of type hosted even after multiple attempts"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(*args):
    proc = subprocess.run(args, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "GH_PROMPT_DISABLED": "1", "GH_PAGER": "cat",
                               "GH_DEBUG": "", "GH_HOST": "github.com"}, timeout=90)
    if proc.returncode:
        # Never print credentials, configured origin URLs or untrusted stderr.
        raise ValueError(f"{args[0]} {args[1]} failed (exit {proc.returncode}). Check access and connectivity.")
    return proc.stdout.strip()


def api(endpoint, *args):
    return json.loads(command("gh", "api", "--hostname", "github.com",
                              "-H", "X-GitHub-Api-Version: 2026-03-10", f"repos/{REPO}/{endpoint}", *args))


def check_head(sha):
    require(command("git", "branch", "--show-current") == BRANCH, f"Use only {BRANCH}.")
    require(command("git", "rev-parse", "HEAD") == sha
            and api(f"git/ref/heads/{BRANCH}")["object"]["sha"] == sha,
            "Local HEAD, GitHub branch and expected SHA must match. Review outside changes.")


def preflight():
    command("gh", "--version")
    command("gh", "auth", "status", "--active", "--hostname", "github.com")
    origin = command("git", "remote", "get-url", "origin").removesuffix(".git")
    require(origin in {f"https://github.com/{REPO}", f"git@github.com:{REPO}"}, "Unexpected origin.")
    require(not command("git", "status", "--porcelain"), "Commit only approved changes before dispatch.")
    sha = command("git", "rev-parse", "HEAD")
    check_head(sha)
    approved = {entry["name"]: entry["sha"] for entry in api("contents/.github/workflows?ref=main")}
    files = command("git", "ls-tree", "HEAD:.github/workflows").splitlines()
    local = {}
    for line in files:
        entry, _, name = line.partition("\t")
        require(entry.startswith("100644 blob ") and name, "Expected ordinary workflow files.")
        local[name] = entry.split()[-1]
    require(approved == local and "build.yml" in approved, "Workflow files must match reviewed main exactly.")
    workflow = api("actions/workflows/build.yml")
    require(workflow["state"] == "active" and workflow["path"] == WORKFLOW, "Register build.yml on main first.")
    return sha, workflow["id"]


@contextmanager
def local_session():
    # Prevent two local agents dispatching against the same pending state.
    STATE.parent.mkdir(parents=True, exist_ok=True)
    with STATE.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        history = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else []
        require(isinstance(history, list), "Invalid local run history.")
        yield history


def save(history):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    tmp.replace(STATE)


def limits(history):
    # Pre-migration full dispatch retries stay in the ledger. New partial
    # reruns stay inside the same entry and cannot create a new correction.
    count, failures = 0, []
    for run in history:
        if not run["retry"]:
            count += bool(run["fix"])
        if run.get("result") == "success":
            failures.clear()
        elif run["fix"] and run.get("result") == "failure" and not run.get("infra_only"):
            failures.append(run["fix"])
    if len(failures) >= 3 and len(set(failures[-3:])) == 1:
        return f"Three unsuccessful corrections for {failures[-1]}. Report and stop."
    if count >= 10:
        return "Ten corrections reached. Report and stop."
    if history and history[-1].get("result") == "failure" and history[-1]["retry"]:
        if sum(r["retry"] and r["sha"] == history[-1]["sha"] for r in history) >= 2:
            return "Two retries at this SHA failed. Report and stop."
    return ""


def follows_reviewed_head(previous, sha):
    parents = command("git", "show", "-s", "--format=%P", sha).split()
    if parents == [previous]:
        return True
    # A developer may need a second, workflow-only commit via the Web UI.
    # preflight already verified the workflow blobs against reviewed main.
    if len(parents) not in (1, 2) or not re.fullmatch(r"[0-9a-f]{40}", parents[0]):
        return False
    first = parents[0]
    if len(parents) == 2 and parents[1] != api("git/ref/heads/main")["object"]["sha"]:
        return False
    return (command("git", "diff", "--no-renames", "--name-only", first, sha) == WORKFLOW
            and (first == previous or command("git", "show", "-s", "--format=%P", first) == previous))


def plan_dispatch(history, sha, mode, platform, fix, retry=False):
    stop = limits(history)
    require(not stop, stop)
    require(mode in ("verify", "diagnostics") and platform in SYSTEMS, "Invalid dispatch scope.")
    require(not fix or CAUSE.fullmatch(fix), "Use a stable lower-case failure category, e.g. link-smapi-lnk2019.")
    require(not retry, "Use watch --retry-infra for partial retries.")
    if not history:
        require(not fix, "Initial run cannot be a correction.")
        return
    last = history[-1]
    require(last.get("result"), "Unfinished dispatch. Use watch to resume it.")
    failed = last["result"] == "failure"
    require(bool(fix) == failed, "Use --fix CATEGORY only after failure, or watch --retry-infra.")
    if sha == last["sha"]:
        require(not failed and (mode, platform) != (last["mode"], last["platform"]),
                "A correction requires a new commit. Duplicate dispatch refused.")
    else:
        require(follows_reviewed_head(last["sha"], sha),
                "Expected one direct child of the last SHA or a reviewed workflow update. Review outside changes.")
    if failed:
        require(mode == last["mode"] and set(SYSTEMS[last["platform"]]) <= set(SYSTEMS[platform]),
                "Repeat at least the failed scope for each correction.")


def dispatch(history, args):
    sha, workflow = preflight()
    plan_dispatch(history, sha, args.mode, args.platform, args.fix, getattr(args, "retry", False))
    # Write intent first. After an ambiguous network failure recover the run
    # explicitly rather than posting a second time and miscounting attempts.
    run = dict(sha=sha, workflow=workflow, mode=args.mode, platform=args.platform, fix=args.fix,
               retry=False, started=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    history.append(run)
    save(history)
    data = api("actions/workflows/build.yml/dispatches", "--method", "POST", "-f", f"ref={BRANCH}",
               "-f", f"inputs[mode]={args.mode}", "-f", f"inputs[platform]={args.platform}",
               "-f", f"inputs[expected_sha]={sha}")
    run_id = int(data["workflow_run_id"])
    require(run_id > 0 and data["html_url"] == f"https://github.com/{REPO}/actions/runs/{run_id}",
            "Unknown dispatch response. Check GitHub before recovery.")
    run["id"] = run_id
    run["url"] = data["html_url"]
    save(history)
    print(f"{run['url']}  {sha}", flush=True)


def verify_run(run, info):
    require(run["mode"] in ("diagnostics", "verify") and run["platform"] in SYSTEMS,
            "Only tracked diagnostics and verify runs are supported.")
    title = f"WATCAD {run['mode']} {run['platform']} {run['sha']}"
    expected = (run["id"], run["workflow"], BRANCH, run["sha"], "workflow_dispatch", title)
    actual = tuple(info[k] for k in ("databaseId", "workflowDatabaseId", "headBranch", "headSha",
                                    "event", "displayTitle"))
    # A POST may already be accepted while the API still serves the old attempt.
    prior = run.get("attempt", 1)
    valid_attempt = (info["attempt"] == prior or
                     (run.get("pending") and info["attempt"] == prior + 1))
    require(actual == expected and valid_attempt,
            "Unexpected run, workflow, SHA, mode, event or attempt. Stop and review.")


def view(run):
    data = json.loads(command("gh", "run", "view", str(run["id"]), "--repo", REPO, "--json", FIELDS))
    verify_run(run, data)
    return data


def required_jobs(run):
    stages = ["create"]
    platforms = SYSTEMS[run["platform"]]
    if run["mode"] == "verify" and len(platforms) > 1:
        stages += ["edit", "check"]
    return {"authorize", "MVP gate"} | {f"{stage} ({platform})" for stage in stages for platform in platforms}


def passed(run, info):
    names = [job["name"] for job in info["jobs"]]
    success = {job["name"] for job in info["jobs"] if job["conclusion"] == "success"}
    return (info["status"] == "completed" and info["conclusion"] == "success"
            and len(names) == len(set(names)) and required_jobs(run) <= success)


def job_details(run, job):
    job_id = job["databaseId"]
    require(type(job_id) is int and job_id > 0, "Invalid job ID.")
    detail = api(f"actions/jobs/{job_id}")
    require((detail["id"], detail["run_id"], detail["run_attempt"], detail["head_sha"],
             detail["name"], detail["status"], detail["conclusion"]) ==
            (job_id, run["id"], run["attempt"], run["sha"], job["name"], "completed", job["conclusion"]),
            "Job does not match the tracked run, attempt, SHA or outcome.")
    return detail


def classify(job):
    """Only an explicit GitHub allocation failure can authorize a retry."""
    if job["status"] != "completed":
        return job["status"]
    result = job["conclusion"]
    if result in ("success", "skipped"):
        return result
    if (result in ("cancelled", "abandoned", "failure", "timed_out")
            and job["runner_id"] in (0, None) and not job["runner_name"] and job["steps"] == []):
        check = job["check_run_url"]
        prefix = f"https://api.github.com/repos/{REPO}/check-runs/"
        require(check.startswith(prefix) and check.removeprefix(prefix).isdigit(), "Invalid check URL.")
        notes = api(f"check-runs/{check.removeprefix(prefix)}/annotations?per_page=100")
        if any(note["annotation_level"] == "failure" and note["message"].strip().rstrip(".") == ALLOCATION_ERROR
               for note in notes):
            return "abandoned"
    if result != "failure":
        return "abandoned_unconfirmed" if result == "abandoned" else result
    failed = " ".join(s["name"] for s in job["steps"] if s["conclusion"] == "failure").lower()
    if "administrator" in failed or job["name"] == "authorize":
        return "authorization"
    if "artifact" in failed or "share synthetic" in failed:
        return "artifact"
    if "require all selected jobs" in failed:
        return "upstream"
    if "verify native installation" in failed:
        # Phase markers are diagnostic only, never a trigger for a retry.
        log = command("gh", "api", "--hostname", "github.com", f"repos/{REPO}/actions/jobs/{job['id']}/logs")
        phases = re.findall(r"WATCAD_CI_PHASE=(build|test|artifact)\b", log)
        return phases[-1] if phases else "unknown"
    return "test" if "test" in failed else "unknown"


def failed_jobs(run, info):
    return {j["name"]: classify(job_details(run, j)) for j in info["jobs"]
            if j["conclusion"] not in ("success", "skipped")}


def confirm_admins(run):
    remote = api(f"actions/runs/{run['id']}")
    require((remote["id"], remote["workflow_id"], remote["run_attempt"], remote["head_sha"],
             remote["head_branch"], remote["status"], remote["path"]) ==
            (run["id"], run["workflow"], run["attempt"], run["sha"], BRANCH, "completed", WORKFLOW),
            "Run changed before retry.")
    login = command("gh", "api", "--hostname", "github.com", "user", "--jq", ".login")
    for actor in {login, remote["actor"]["login"], remote["triggering_actor"]["login"]}:
        require(re.fullmatch(r"[a-zA-Z0-9-]+", actor) and
                api(f"collaborators/{actor}/permission")["permission"] == "admin",
                "Authorization failed. Each actor must be a repository administrator.")
    return remote


def retry_delay(run, name):
    used = sum(r["infra"] and r["name"] == name for r in run.get("reruns", []))
    require(used < len(RETRY_DELAYS), f"Two infrastructure retries exhausted for {name}.")
    return RETRY_DELAYS[used]


def rerun(history, job_id, *, infra=False):
    """Post exactly one scoped job request. Never use a run-wide rerun."""
    require(history and history[-1].get("result"), "Watch the tracked run before rerunning a job.")
    run = history[-1]
    require(not run.get("pending") and type(job_id) is int and job_id > 0, "Invalid or pending rerun.")
    stop = limits(history)
    require(not stop, stop)
    require(preflight() == (run["sha"], run["workflow"]), "Unexpected branch HEAD or workflow.")
    info = view(run)
    require(info["status"] == "completed", "Wait for the tracked attempt to complete.")
    matches = [j for j in info["jobs"] if j["databaseId"] == job_id]
    require(len(matches) == 1 and matches[0]["name"] in required_jobs(run), "Unexpected job.")
    job = job_details(run, matches[0])
    name = job["name"]
    if infra:
        require(run.get("infra_only") and classify(job) == "abandoned", "Unconfirmed allocation failure.")
        retry_delay(run, name)
    else:
        require(run["mode"] == "verify" and name not in ("authorize", "MVP gate")
                and job["conclusion"] == "success" and passed(run, info),
                "Manual rerun requires a passed verify stage and run.")
    confirm_admins(run)
    intent = dict(attempt=run["attempt"], job=job_id, name=name, infra=infra,
                  outcome=job["conclusion"], failures=run.get("failures", {}),
                  started=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    run.setdefault("reruns", []).append(intent)
    run["pending"] = True
    run.pop("result")
    save(history)
    print(f"Rerunning {name} ({job_id}) and its dependents in run {run['id']}.", flush=True)
    command("gh", "api", "--hostname", "github.com", "--method", "POST",
            f"repos/{REPO}/actions/jobs/{job_id}/rerun")


def retry_infra(history, info):
    run = history[-1]
    job = next(j for j in info["jobs"] if run["failures"].get(j["name"]) == "abandoned")
    delay = retry_delay(run, job["name"])
    print(f"Unassigned runner for {job['name']}. Retry in {delay}s.", flush=True)
    time.sleep(delay)
    rerun(history, job["databaseId"], infra=True)


def confirm_rerun(run, info):
    # GitHub issues new job IDs even for carried-forward jobs. A lost POST
    # reply must not silently count a concurrent rerun of some other job.
    intent = run["reruns"][-1]
    remote = confirm_admins(run)
    jobs = [j for j in info["jobs"] if j["name"] == intent["name"]]
    require(len(jobs) == 1 and intent["attempt"] + 1 == info["attempt"], "Rerun target is missing.")
    job = job_details(run, jobs[0])
    started = job["started_at"] or job["created_at"]
    require(datetime.fromisoformat(started) >= datetime.fromisoformat(remote["run_started_at"]),
            "Requested job was carried forward. Inspect the actual rerun before continuing.")
    intent["new_job"] = job["id"]


def watch(history, recover=None, once=False, retry_infra_enabled=False):
    require(history, "No local run history.")
    run = history[-1]
    if recover is not None:
        require("id" not in run and recover > 0, "Recovery is only for missing dispatch responses.")
        recovered = dict(run, id=recover)
        info = view(recovered)
        require(datetime.fromisoformat(info["createdAt"]) >= datetime.fromisoformat(run["started"]),
                "Run predates this dispatch.")
        run.update(id=recover, url=f"https://github.com/{REPO}/actions/runs/{recover}")
        save(history)
    require("id" in run, "Check GitHub for a pending POST. Use watch --recover-run-id ID after review.")
    check_head(run["sha"])
    lag = 0
    while True:
        info = view(run)
        if run.get("pending"):
            if info["attempt"] == run["attempt"]:
                require(lag < 6, "Rerun POST unresolved. Inspect GitHub and resume watch. Do not POST again.")
                time.sleep(5)
                lag += 1
                continue
            run.pop("pending")
            run["attempt"] = info["attempt"]
            lag = 0
            save(history)
        queued = [job["name"] for job in info["jobs"] if job.get("status") == "queued"]
        print(f"Run {run['id']} attempt {info['attempt']}  {info['status']}  {info['conclusion']}"
              + (f"  queued: {queued}" if queued else ""), flush=True)
        if info["status"] == "completed":
            check_head(run["sha"])
            run["attempt"] = info["attempt"]
            if run.get("reruns"):
                confirm_rerun(run, info)
            run["jobs"] = {job["name"]: job["conclusion"] for job in info["jobs"]}
            run["failures"] = failed_jobs(run, info)
            causes = set(run["failures"].values())
            run["infra_only"] = ("abandoned" in causes and causes <= {"abandoned", "upstream"}
                                 and set(run["failures"]) <= required_jobs(run))
            run["result"] = "success" if passed(run, info) else "failure"
            save(history)
            print(json.dumps(run["jobs"], ensure_ascii=True))
            if run["failures"]:
                print("Failure categories:", json.dumps(run["failures"]))
            stop = limits(history)
            require(not stop, stop)
            if retry_infra_enabled and run["infra_only"]:
                retry_infra(history, info)
                continue
            require(run["result"] == "success", "Required checks failed or missing. Inspect logs.")
            return
        if once:
            return
        time.sleep(20)


def logs(run, job_id):
    info = view(run)
    argv = ["gh", "run", "view", str(run["id"]), "--repo", REPO, "--attempt", str(info["attempt"])]
    if job_id is None:
        argv.append("--log-failed")
    else:
        require(job_id in {job["databaseId"] for job in info["jobs"]}, "Job is outside this run.")
        argv.extend(["--job", str(job_id), "--log"])
    data = command(*argv)
    # No local log files. Strip terminal controls, redact recognizable credentials.
    data = re.sub(r"(?i)(?:gh[pousr]_|github_pat_)[a-z0-9_]+|[\w.+-]{1,128}@[\w.-]+|"
                  r"(?:authorization|password|secret|token)\s*[:=].*", "[redacted]", data)
    print("".join(ch for ch in data if ch.isprintable() or ch in "\n\t"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check")
    start = sub.add_parser("dispatch")
    start.add_argument("--mode", choices=("verify", "diagnostics"), default="verify")
    start.add_argument("--platform", choices=SYSTEMS, default="all")
    start.add_argument("--no-wait", action="store_true")
    start.add_argument("--fix", metavar="CATEGORY", default="")
    follow = sub.add_parser("watch")
    follow.add_argument("--recover-run-id", type=int)
    follow.add_argument("--retry-infra", action="store_true", help="Retry unassigned jobs twice at most")
    sub.add_parser("rerun", help="Recheck a successful verify job").add_argument("--job", type=int, required=True)
    sub.add_parser("logs").add_argument("--job", type=int)
    args = parser.parse_args()
    if args.action == "check":
        print("Ready:", *preflight())
        return
    with local_session() as history:
        if args.action == "dispatch":
            dispatch(history, args)
            watch(history, once=args.no_wait)
        elif args.action == "watch":
            watch(history, args.recover_run_id, retry_infra_enabled=args.retry_infra)
        elif args.action == "rerun":
            rerun(history, args.job)
            watch(history)
        else:
            require(history and "id" in history[-1], "No tracked run.")
            logs(history[-1], args.job)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as exc:
        sys.exit(f"Stopped: {exc}")
