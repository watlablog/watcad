"""Dispatch and follow the approved WATCAD MVP branch from the developer's Mac.

No push, merge, permission changes, candidate builds, or automated code execution
from CI logs. Run a dispatch only with the developer's explicit authorization.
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
    # A retry of a transient failure counts as the same correction.
    count, failures = 0, []
    for run in history:
        if not run["retry"]:
            count += bool(run["fix"])
        if run.get("result") == "success":
            failures.clear()
        elif run["fix"] and run.get("result") == "failure":
            failures.append(run["fix"])
    if len(failures) >= 3 and len(set(failures[-3:])) == 1:
        return f"Three unsuccessful corrections for {failures[-1]}. Report and stop."
    if count >= 10:
        return "Ten corrections reached. Report and stop."
    if history and history[-1].get("result") == "failure" and history[-1]["retry"]:
        if sum(r["retry"] and r["sha"] == history[-1]["sha"] for r in history) >= 2:
            return "Two retries at this SHA failed. Report and stop."
    return ""


def plan_dispatch(history, sha, mode, platform, fix, retry):
    stop = limits(history)
    require(not stop, stop)
    require(mode in ("verify", "diagnostics") and platform in SYSTEMS, "Invalid dispatch scope.")
    require(not fix or CAUSE.fullmatch(fix), "Use a stable lower-case failure category, e.g. link-smapi-lnk2019.")
    if not history:
        require(not retry and not fix, "Initial run cannot be a correction or retry.")
        return
    last = history[-1]
    require(last.get("result"), "Unfinished dispatch. Use watch to resume it.")
    failed = last["result"] == "failure"
    if retry:
        require(failed and not fix and (sha, mode, platform) == (last["sha"], last["mode"], last["platform"]),
                "Retry only transient failures at the identical SHA, mode and platform.")
        require(sum(r["retry"] and r["sha"] == sha for r in history) < 2,
                "Two retries at this SHA. Report and stop.")
        return
    require(bool(fix) == failed, "Use --fix CATEGORY only after failure, or --retry for infrastructure.")
    if sha == last["sha"]:
        require(not failed and (mode, platform) != (last["mode"], last["platform"]),
                "A correction requires a new commit. Duplicate dispatch refused.")
    else:
        parents = command("git", "show", "-s", "--format=%P", sha)
        require(parents == last["sha"], "Expected one direct child of the last SHA. Review outside changes.")
    if failed:
        require(mode == last["mode"] and set(SYSTEMS[last["platform"]]) <= set(SYSTEMS[platform]),
                "Repeat at least the failed scope for each correction.")


def dispatch(history, args):
    sha, workflow = preflight()
    plan_dispatch(history, sha, args.mode, args.platform, args.fix, args.retry)
    # Write intent first. After an ambiguous network failure recover the run
    # explicitly rather than posting a second time and miscounting attempts.
    run = dict(sha=sha, workflow=workflow, mode=args.mode, platform=args.platform, fix=args.fix,
               retry=args.retry, started=datetime.now(timezone.utc).isoformat(timespec="seconds"))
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
    title = f"WATCAD {run['mode']} {run['platform']} {run['sha']}"
    expected = (run["id"], run["workflow"], BRANCH, run["sha"], "workflow_dispatch", 1, title)
    actual = tuple(info[k] for k in ("databaseId", "workflowDatabaseId", "headBranch", "headSha",
                                    "event", "attempt", "displayTitle"))
    require(actual == expected, "Unexpected run, workflow, SHA, mode, event or attempt. Stop and review.")


def view(run):
    data = json.loads(command("gh", "run", "view", str(run["id"]), "--repo", REPO, "--json", FIELDS))
    verify_run(run, data)
    return data


def passed(run, info):
    stages = ["create"]
    platforms = SYSTEMS[run["platform"]]
    if run["mode"] == "verify" and len(platforms) > 1:
        stages += ["edit", "check"]
    needed = {"MVP gate"} | {f"{stage} ({platform})" for stage in stages for platform in platforms}
    return (info["status"] == "completed" and info["conclusion"] == "success"
            and all(run["jobs"].get(name) == "success" for name in needed))


def watch(history, recover=None, once=False):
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
    while True:
        info = view(run)
        print(f"Run {run['id']}  {info['status']}  {info['conclusion']}", flush=True)
        if info["status"] == "completed":
            check_head(run["sha"])
            run["attempt"] = info["attempt"]
            run["jobs"] = {job["name"]: job["conclusion"] for job in info["jobs"]}
            run["result"] = "success" if passed(run, info) else "failure"
            save(history)
            print(json.dumps(run["jobs"], ensure_ascii=True))
            stop = limits(history)
            require(not stop, stop)
            require(run["result"] == "success", "Required checks failed or missing. Inspect logs.")
            return
        if once:
            return
        time.sleep(20)


def logs(run, job_id):
    info = view(run)
    argv = ["gh", "run", "view", str(run["id"]), "--repo", REPO, "--attempt", "1"]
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
    reason = start.add_mutually_exclusive_group()
    reason.add_argument("--fix", metavar="CATEGORY", default="")
    reason.add_argument("--retry", action="store_true")
    sub.add_parser("watch").add_argument("--recover-run-id", type=int)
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
            watch(history, args.recover_run_id)
        else:
            require(history and "id" in history[-1], "No tracked run.")
            logs(history[-1], args.job)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired, KeyError, TypeError) as exc:
        sys.exit(f"Stopped: {exc}")
