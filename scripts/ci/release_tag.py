"""Create the local version tag after the exact commit passes before-tag verification."""

import argparse
import json
import re
import subprocess
import sys
import tomllib


def git(*arguments: str) -> str:
    return subprocess.check_output(("git", *arguments), text=True).strip()


def verified(runs: list[dict], commit: str) -> bool:
    candidates = [run for run in runs if run["headSha"] == commit and run["headBranch"] == "main"
                  and run["displayTitle"] == f"Release verification (before-tag) for {commit}"]
    if not candidates:
        return False
    latest = max(candidates, key=lambda run: (run["createdAt"], run["databaseId"]))
    return latest["status"] == "completed" and latest["conclusion"] == "success"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="the full reviewed commit SHA on main")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{40}", args.commit):
        parser.error("pass the full lowercase commit SHA")
    commit = git("rev-parse", "--verify", f"{args.commit}^{{commit}}")
    if args.commit != commit or git("rev-parse", "refs/remotes/origin/main") != commit:
        parser.error("use the full current main commit SHA after fetching origin")
    raw = subprocess.check_output([
        "gh", "run", "list", "--workflow", "ci.yml", "--branch", "main", "--commit", commit,
        "--event", "workflow_dispatch", "--limit", "100", "--json",
        "headSha,headBranch,displayTitle,createdAt,databaseId,status,conclusion",
    ], text=True)
    if not verified(json.loads(raw), commit):
        print(f"Release tag blocked pending successful before-tag verification for {commit}.", file=sys.stderr)
        return 1
    version = tomllib.loads(git("show", f"{commit}:pyproject.toml"))["project"]["version"]
    tag = f"v{version}"
    subprocess.run(["git", "tag", "-a", "-m", f"Release {version}", tag, commit], check=True)
    print(f"Created local tag {tag} for verified commit {commit}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
