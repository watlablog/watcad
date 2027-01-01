"""Read-only preflight for the first WATCAD PyPI release. Never request an OIDC token."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import sys
import tomllib
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from artifact_io import tls_context
from run_status import REPO, ROOT, api, command, require

OWNER = "watlablog"
WORKFLOW = ".github/workflows/publish.yml"
TEMPLATE = ROOT / "tools/ci/templates/publish.yml"
REGISTERED = ROOT / WORKFLOW
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
VERSION = PROJECT["version"]
PENDING = "MANUAL PyPI Pending Publisher: watcad / watlablog / watcad / publish.yml / pypi"


def registered_workflow():
    """The reviewed template alone must never authorize a release."""
    require(REGISTERED.is_file() and not REGISTERED.is_symlink(),
            "Missing local .github/workflows/publish.yml. Sync the registered main first.")
    data = REGISTERED.read_bytes()
    require(data == TEMPLATE.read_bytes(), "Registered publish.yml differs from the reviewed template")
    return data


def pypi_files():
    url = "https://pypi.org/pypi/watcad/json"
    try:
        with urlopen(url, timeout=30, context=tls_context()) as response:
            require(response.url == url, "Unexpected PyPI redirect")
            data = json.load(response)
    except HTTPError as exc:
        if exc.code == 404 and exc.url == url:
            return None
        raise ValueError(f"PyPI query failed (HTTP {exc.code})") from None
    require(data["info"]["name"] == "watcad" and set(data["releases"]) == {VERSION},
            "Unexpected project or versions on PyPI. Review ownership before proceeding.")
    files = {}
    for entry in data["releases"][VERSION]:
        name = entry["filename"]
        require(name not in files and not entry["yanked"], "Duplicate or yanked file on PyPI")
        files[name] = entry["digests"]["sha256"]
    require(files, "Existing PyPI project with no release files. Review manually.")
    return files


def environment_id(get):
    config = get("environments/pypi")
    require(config["name"] == "pypi" and config["id"] > 0, "Missing pypi environment")
    rules = config["protection_rules"]
    reviewers = [rule for rule in rules if rule["type"] == "required_reviewers"]
    require(len(reviewers) == 1 and reviewers[0]["prevent_self_review"] is False
            and [(r["type"], r["reviewer"]["login"]) for r in reviewers[0]["reviewers"]] == [("User", OWNER)],
            "Require only watlablog as reviewer and allow self-review")
    require(config["deployment_branch_policy"] == {"protected_branches": False, "custom_branch_policies": True},
            "Select deployment branches and tags explicitly")
    policies = get("environments/pypi/deployment-branch-policies")
    require(policies["total_count"] == 1 and [(r.get("type"), r["name"]) for r in policies["branch_policies"]]
            == [("branch", "main")], "Allow only branch main, with no tags or wildcards")
    if "can_admins_bypass" in config:
        require(config["can_admins_bypass"] is False, "Disable administrator bypass")
        print("PASS Administrator bypass disabled")
    else:
        print("MANUAL Verify administrator bypass is disabled in Settings > Environments > pypi")
    print("PASS pypi environment, sole reviewer, self-review and branch main")
    return config["id"]


def require_approval(reviews, identifier, phrase):
    # The approvals endpoint has no attempt field. Bind the comment to this
    # attempt and the hash of the reviewed jobs, artifacts and wheel bytes.
    require(any(review.get("state") == "approved" and review["user"]["login"] == OWNER
                and (review.get("comment") or "").strip() == phrase
                and any(env["name"] == "pypi" and env["id"] == identifier for env in review["environments"])
                for review in reviews), "Missing owner's approval for this attempt and manifest")


def require_rehearsal(get, workflow_id, sha, repo_id):
    # A successful run alone is insufficient: a skipped environment job also
    # allows a workflow to finish successfully. Inspect the completed job.
    runs = get(f"actions/workflows/{workflow_id}/runs?branch=main&event=workflow_dispatch"
               f"&status=success&head_sha={sha}&per_page=100")["workflow_runs"]
    for run in runs:
        if not (run["display_title"] == f"WATCAD check {VERSION} · {sha}"
                and run["workflow_id"] == workflow_id and run["head_sha"] == sha
                and run["event"] == "workflow_dispatch" and run["head_branch"] == "main"
                and run["head_repository"]["id"] == repo_id and run["conclusion"] == "success"
                and run["actor"]["login"] == run["triggering_actor"]["login"] == OWNER):
            continue
        run_id, attempt = int(run["id"]), int(run["run_attempt"])
        jobs = get(f"actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100")["jobs"]
        if any(job["name"] == "rehearsal" and job["conclusion"] == "success"
               and any(step["name"] == "Verify deployment approval without requesting OIDC"
                       and step["conclusion"] == "success" for step in job["steps"]) for job in jobs):
            print(f"PASS Approved check at the same SHA, run {run_id}/{attempt}")
            return
    raise ValueError("Run check and approve rehearsal at this main SHA before publishing")


def authorize(get, *, setup=False, env=None):
    repo = get("")
    require(repo["full_name"] == REPO and repo["visibility"] == "public" and repo["default_branch"] == "main",
            "Unexpected repository, visibility or default branch")
    require(PROJECT["name"] == "watcad" and re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
            and f'__version__ = "{VERSION}"' in (ROOT / "src/watcad/__init__.py").read_text(encoding="utf-8"),
            "Inconsistent release metadata")
    sha = get("git/ref/heads/main")["object"]["sha"]
    require(re.fullmatch("[0-9a-f]{40}", sha), "Invalid main SHA")
    if env is not None:
        require(not setup, "--setup is local only")
        require(env["GITHUB_REPOSITORY"] == REPO and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
                and env["GITHUB_REF"] == "refs/heads/main"
                and env["GITHUB_WORKFLOW_REF"] == f"{REPO}/{WORKFLOW}@refs/heads/main"
                and env["GITHUB_SHA"] == env["EXPECTED_SHA"] == env["GITHUB_WORKFLOW_SHA"] == sha
                and env["VERSION"] == VERSION and env["MODE"] in ("check", "publish"),
                "Require a manual dispatch at current main with the matching version and full SHA")
        require(env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == OWNER,
                "Only the repository owner may dispatch or rerun a release")
    else:
        require(repo["permissions"]["admin"] and get("actions/permissions")["enabled"],
                "Check repository administration and Actions settings")
    require(get(f"collaborators/{OWNER}/permission")["permission"] == "admin", "Owner must be administrator")
    print(f"PASS {REPO} / main {sha} / watcad {VERSION} / owner administration")
    identifier = environment_id(get)
    workflows = get("actions/workflows?per_page=100")
    require(workflows["total_count"] == len(workflows["workflows"]), "Incomplete workflow list")
    matches = [item for item in workflows["workflows"] if item["path"] == WORKFLOW]
    if setup and not matches:
        print(f"PENDING Register {WORKFLOW} on main via reviewed web PR")
        return None
    require(len(matches) == 1 and matches[0]["state"] == "active", "Missing or disabled publish.yml")
    file = get(f"contents/{WORKFLOW}?ref={sha}")
    require(file["type"] == "file" and file["encoding"] == "base64"
            and base64.b64decode(file["content"]) == registered_workflow(),
            "Local publish.yml differs from reviewed main")
    print("PASS Active publish.yml matches reviewed main")
    if env is not None:
        run = get("actions/runs/" + env["GITHUB_RUN_ID"])
        require(run["workflow_id"] == matches[0]["id"] and run["head_sha"] == sha
                and run["head_branch"] == "main" and run["event"] == "workflow_dispatch"
                and run["run_attempt"] == int(env["GITHUB_RUN_ATTEMPT"])
                and run["head_repository"]["id"] == repo["id"] == int(env["GITHUB_REPOSITORY_ID"])
                and run["actor"]["login"] == run["triggering_actor"]["login"] == OWNER,
                "Mismatched release run, attempt or administrator")
        if env["MODE"] == "publish":
            require_rehearsal(get, run["workflow_id"], sha, repo["id"])
    return identifier


def get(path):
    if path:
        return api(path)
    return json.loads(command("gh", "api", "--hostname", "github.com", f"repos/{REPO}"))


def check(setup=False, env=None):
    if env is None:
        command("gh", "auth", "status", "--active", "--hostname", "github.com")
        require(command("gh", "api", "--hostname", "github.com", "user", "--jq", ".login") == OWNER,
                "Check the active gh account")
    print(PENDING)
    identifier = authorize(get, setup=setup, env=env)
    present = pypi_files()
    if present is None:
        print("INFO No public project found. This does not reserve the name or verify a publisher.")
    else:
        require(env is not None and env["MODE"] == "publish" and int(env["GITHUB_RUN_ATTEMPT"]) > 1,
                "Project already present. Do not start another first release.")
        print("MANUAL Check partial upload against this same run before approving recovery")
    return identifier


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "dispatch"))
    parser.add_argument("--setup", action="store_true", help="Allow a not-yet-registered workflow")
    args = parser.parse_args()
    try:
        require(not args.setup or args.command == "check", "--setup is local only")
        check(args.setup, os.environ if args.command == "dispatch" else None)
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"FAIL {error}")
