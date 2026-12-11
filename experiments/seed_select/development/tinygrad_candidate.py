"""Prepare a tinygrad worker checkout or score an exposed patch inside its evaluator.

prepare --task ID --out NEW_DIR stages NEW_DIR/candidate and the visible check in
NEW_DIR/visible. The JSON receipt gives the workflow inputs, check environment,
and seeded commit for experiments.compare.repos.isolated_patch.
score --task ID --patch FILE runs the declared pytest cases on a fresh parent
with the evaluator's upstream tests. An empty FILE represents the base control.
Exit 2 and a null score mark an inconclusive matched comparison, including
unclassified test exceptions. The comparison still charges every attempt. Run
trusted controls on the host and worker patches in the isolated, credential-free
evaluator supplied for the trial.
"""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from experiments.compare.repos import build_candidate, dump, git
from experiments.seed_select.run import install_boundaries


def check_environment(device):
    return {"DEV": device, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_ADDOPTS": ""}


def method_span(node):
    start = min([node.lineno, *[decorator.lineno for decorator in node.decorator_list]])
    return start - 1, node.end_lineno


def visible_test_file(base, reference, class_name, method):
    """Replace or append exactly one decorated upstream test method in the parent file."""
    def test_class(data):
        (cls,) = [node for node in ast.parse(data).body if isinstance(node, ast.ClassDef) and node.name == class_name]
        return cls

    def methods(cls):
        return [node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == method]

    (upstream,) = methods(test_class(reference))
    start, end = method_span(upstream)
    block = reference.splitlines(keepends=True)[start:end]
    base_class = test_class(base)
    existing = methods(base_class)
    if existing:
        (original,) = existing
        left, right = method_span(original)
    else:
        left = right = base_class.end_lineno
        block = [b"\n", *block]
    lines = base.splitlines(keepends=True)
    return b"".join(lines[:left] + block + lines[right:])


def prepare(task, source, python, out, device):
    out, source = out.resolve(), source.resolve()
    if out.is_relative_to(source):
        raise ValueError("stage the candidate outside the source checkout")
    anchor = task["anchor"]
    (visible,) = task["visible"]
    selector = visible["selector"]
    match = re.fullmatch(r"(test/(?:\w+/)*test_\w+\.py)::(\w+)::(test_\w+)", selector)
    if not match or match[1] not in anchor["upstream_test_files"]:
        raise ValueError(f"unsupported visible selector {selector!r}")
    relative, class_name, method = match.groups()
    base = git(source, "show", f"{anchor['parent']}:{relative}", raw=True)
    newer = git(source, "show", f"{anchor['commit']}:{relative}", raw=True)
    overlay = visible_test_file(base, newer, class_name, method)

    out.mkdir(parents=True)  # a new package for each attempt
    visible_root = out / "visible"
    staged_test = visible_root / relative
    staged_test.parent.mkdir(parents=True)
    staged_test.write_bytes(overlay)
    tree = out / "candidate"
    with tempfile.TemporaryDirectory() as directory:
        seed = Path(directory)
        dump(seed / "dev-check.json", {
            "argv": ["env", *[f"{k}={v}" for k, v in check_environment(device).items()],
                     str(python), "-m", "pytest", "-q", "--tb=short", "-o", "addopts=", selector],
            "timeout_sec": 180, "withheld": True,
        })
        commit = build_candidate(source, anchor["parent"], seed, tree)
    install_boundaries(tree, [], development=True)
    with (tree / ".git/info/exclude").open("a") as exclude:
        exclude.write("/.orchestrate/\n")
    return {"task": task["id"], "inputs": {"task": task["public_task"], "repo": str(tree)},
            "seed_commit": commit, "visible_selector": selector,
            "visible_overlay_sha256": hashlib.sha256(overlay).hexdigest(),
            "env": check_environment(device) | {"SEED_SET_WITHHELD": str(visible_root)}}


def case_outcome(case):
    for tag in ("skipped", "error"):
        if case.find(tag) is not None:
            return tag
    failure = case.find("failure")
    if failure is None:
        return "pass"
    message = failure.get("message", "")
    if re.match(r"^(?:AssertionError\b|assert\s)", message):
        return "fail"
    # TestOps.compare wraps its shape, dtype and NumPy comparison assertions in Exception.
    if (case.get("classname") == "test.backend.test_ops.TestOps"
            and re.match(r"^Exception: (?:forward pass|backward pass tensor \d+) failed shape ", message)
            and re.search(r"(?m)^E\s+AssertionError\b", failure.text or "")):
        return "fail"
    return "non-assertion failure"


def classify(junit, selectors, exit_code):
    expected = {}
    for selector in selectors:
        path, cls, name = selector.split("::")
        expected[(path[:-3].replace("/", ".") + "." + cls, name)] = selector
    cases = {}
    try:
        for case in ET.parse(junit).iter("testcase"):
            key = (case.get("classname"), case.get("name"))
            if key not in expected or expected[key] in cases:
                return {"reason": f"unexpected or duplicate pytest case {key}"}
            cases[expected[key]] = case_outcome(case)
    except (OSError, ET.ParseError) as exc:
        return {"reason": f"missing or invalid pytest report: {exc}"}
    if set(cases) != set(selectors) or set(cases.values()) - {"fail", "pass"}:
        return {"cases": cases, "reason": "missing or inconclusive pytest case"}
    failed = "fail" in cases.values()
    if exit_code != int(failed):
        return {"cases": cases, "reason": f"pytest exited {exit_code} for these cases"}
    return {"status": "scored", "score": int(not failed), "cases": cases}


def score_selectors(tree, selectors, python, requirements):
    junit = tree.parent / "tests.xml"
    home = tree.parent / "home"
    home.mkdir()
    env = check_environment(requirements["DEV"]) | {
        "HOME": str(home), "XDG_CACHE_HOME": str(home / ".cache"), "LANG": "C.UTF-8",
        "PATH": f"{python.parent}:/usr/bin:/bin", "PYTHONPATH": str(tree), "PYTHONNOUSERSITE": "1"}
    try:
        version = subprocess.run([str(python), "-I", "-c", "from importlib.metadata import version; print(version('torch'))"],
                                 env=env, capture_output=True, text=True, timeout=30)
        if version.returncode or version.stdout.strip().split("+")[0] != requirements["torch"]:
            return {"reason": f"scoring requires PyTorch {requirements['torch']}"}
        run = subprocess.run([str(python), "-m", "pytest", "-q", "--tb=short", "-o", "addopts=",
                              f"--junitxml={junit}", *selectors],
                             cwd=tree, env=env, capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"reason": str(exc)}
    return classify(junit, selectors, run.returncode) | {"pytest_exit": run.returncode,
             "torch": version.stdout.strip(), "DEV": env["DEV"], "excerpt": (run.stdout + run.stderr)[-4000:]}


def score(task, source, python, patch, requirements):
    """Score in a disposable parent checkout with the full evaluator-only tests in place."""
    anchor = task["anchor"]
    result = {"task": task["id"], "parent": anchor["parent"], "status": "unscored", "score": None}
    try:
        data = patch.read_bytes()
    except OSError as exc:
        return result | {"reason": str(exc)}
    result["patch_sha256"] = hashlib.sha256(data).hexdigest()
    with tempfile.TemporaryDirectory(prefix="tinygrad-score-") as box:
        tree = Path(box) / "candidate"
        build_candidate(source, anchor["parent"], Path(box) / "empty-seed", tree)
        if data:
            applied = subprocess.run(["git", "-C", str(tree), "apply", "--binary", "-"], input=data,
                                     capture_output=True)
            if applied.returncode:
                return result | {"reason": f"patch does not apply: {applied.stderr.decode(errors='replace')}"}
        for path in anchor["upstream_test_files"]:
            test_file = tree / path
            if test_file.resolve() != test_file:
                return result | {"reason": f"cannot restore the evaluator test at {path}"}
            try:
                test_file.parent.mkdir(parents=True, exist_ok=True)
                test_file.write_bytes(git(source, "show", f"{anchor['commit']}:{path}", raw=True))
            except OSError as exc:
                return result | {"reason": f"cannot restore the evaluator test: {exc}"}
        selectors = [case["selector"] for group in ("visible", "hidden") for case in task[group]]
        return result | score_selectors(tree, selectors, python, requirements)


def main(argv=None):
    pack = json.loads(Path(__file__).with_name("tinygrad_tasks.json").read_text())
    tasks = {task["id"]: task for task in pack["tasks"] if task["role"] == "paired-development"}
    cli = argparse.ArgumentParser(description=__doc__)
    subcommands = cli.add_subparsers(dest="operation", required=True)
    stage = subcommands.add_parser("prepare", help="create one new seeded checkout and visible check")
    stage.add_argument("--out", type=Path, required=True)
    judge = subcommands.add_parser("score", help="evaluate a patch inside the trusted scoring environment")
    judge.add_argument("--patch", type=Path, required=True)
    for command in (stage, judge):
        command.add_argument("--task", choices=tasks, required=True)
        command.add_argument("--repo", type=Path, default=Path(pack["repository_default"]))
        command.add_argument("--python", type=Path, default=Path("/home/ollie/miniconda3/envs/ptycho311/bin/python"))
    args = cli.parse_args(argv)
    task = tasks[args.task]
    if git(args.repo, "rev-parse", task["anchor"]["commit"] + "^") != task["anchor"]["parent"]:
        cli.error("the pinned anchor and parent do not match")
    if args.operation == "prepare":
        result = prepare(task, args.repo, args.python.absolute(), args.out, pack["environment"]["DEV"])
    else:
        result = score(task, args.repo, args.python.absolute(), args.patch, pack["environment"])
    print(json.dumps(result, indent=2))
    return 2 if result.get("status") == "unscored" else 0


if __name__ == "__main__":
    raise SystemExit(main())
