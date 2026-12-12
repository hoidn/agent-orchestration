"""Command adapters for the failure triage workflow. Checkouts must be trusted."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def checkout_identity(path):
    root = Path(path).resolve(strict=True)
    if str(root) != git(root, "rev-parse", "--show-toplevel") or git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError(f"expected a clean checkout root: {root}")
    return {"root": str(root), "head": git(root, "rev-parse", "HEAD")}


def selectors_from(summary):
    parts = re.split(r"(?m)^=+ short test summary info =+\s*$", summary)
    if len(parts) != 2:
        raise ValueError("expected one pytest short test summary")
    lines = parts[1].strip().splitlines()
    if not lines:
        raise ValueError("empty pytest summary")
    total = re.fullmatch(r"=*\s*(\d+) failed(?:, [0-9]+ [a-z]+)* in [\d.]+s(?: \([\d:]+\))?\s*=*", lines[-1])
    if not total or re.search(r"\b(?:error|errors)\b", lines[-1]):
        raise ValueError("incomplete summary or pytest error")
    nodes = []
    for line in lines[:-1]:
        if line.startswith("FAILED "):
            match = re.fullmatch(r"FAILED (tests/[\w./-]+\.py(?:::[\w.]+)+(?:\[.*?\])?)(?: - .*)?", line)
            if not match or ".." in Path(match[1].split("::", 1)[0]).parts:
                raise ValueError(f"invalid selector: {line}")
            nodes.append(match[1])
    if not nodes or len(nodes) != len(set(nodes)) or len(nodes) != int(total[1]) or len(nodes) > 100:
        raise ValueError("incomplete, duplicate or oversized failure list")
    return nodes


def digest(data):
    return hashlib.sha256(data).hexdigest()


def discover(log, candidate, base, mask, workers, output):
    if mask not in {"0002", "0077"} or not 1 <= workers <= 16:
        raise ValueError("supported masks are 0002/0077 and workers must be 1..16")
    roots = [checkout_identity(candidate), checkout_identity(base)]
    out = Path(output)
    if not out.is_absolute() or any(out.resolve().is_relative_to(t["root"]) for t in roots):
        raise ValueError("use a private absolute output directory outside both checkouts")
    out.mkdir(mode=0o700, exist_ok=True)
    if out.stat().st_mode & 0o077:
        raise ValueError("output must be private (0700)")
    data = Path(log).read_bytes()
    selectors = selectors_from(data.decode())
    source = out / ("source-" + digest(data) + ".log")
    source.write_bytes(data)
    return dict(source=str(source), sha256=digest(data), selectors=selectors,
                candidate=roots[0], base=roots[1], output=str(out))


def failed_nodes(rows, selectors):
    phases = {node: {} for node in selectors}
    for row in rows:
        node, phase = row["nodeid"], row["when"]
        if node not in phases or phase in phases[node] or row["xfail"]:
            raise ValueError(f"unexpected or duplicate report: {row}")
        phases[node][phase] = row["outcome"]
    failed = []
    for node, results in phases.items():
        if (results.get("setup") != "passed" or results.get("teardown") != "passed"
                or results.get("call") not in {"passed", "failed"} or len(results) != 3):
            raise ValueError(f"missing, skipped or errored phases for {node}: {results}")
        if results["call"] == "failed":
            failed.append(node)
    return failed


def probe(tree, selectors, mask, workers, output):
    root = Path(tree["root"])
    if checkout_identity(root) != tree:
        raise ValueError(f"checkout changed: {root}")
    for selector in selectors:
        path = selector.split("::", 1)[0]
        if not (root / path).resolve(strict=True).is_relative_to(root):
            raise ValueError(f"selector outside checkout: {path}")
        git(root, "ls-files", "--error-unmatch", "--", path)
    directory = Path(tempfile.mkdtemp(prefix="pytest-", dir=output))
    report = directory / "phases.json"
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(root), str(Path(__file__).resolve().parent)]),
               PYTEST_ADDOPTS="", ORC_TEST_ALLOW_REAL_PROVIDERS="0", TRIAGE_REPORT=str(report))
    for name in ("PYTEST_CURRENT_TEST", "PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT",
                 "PYTEST_XDIST_TESTRUNUID", "ORC_TEST_PROVIDER_GUARD_LOG"):
        env.pop(name, None)
    guard = directory / "bin"
    guard.mkdir()
    for cli in ("claude", "codex", "agy", "pi", "omp"):
        stub = guard / cli
        stub.write_text('#!/bin/sh\necho blocked >> "$TRIAGE_GUARD_HITS"\nexit 97\n')
        stub.chmod(0o755)
    env.update(PATH=str(guard) + os.pathsep + env["PATH"], TRIAGE_GUARD_HITS=str(directory / "guard.log"))
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "triage_report"]
    if workers:
        argv.extend(["-n", str(workers), "--dist=worksteal"])
    argv.extend(["--", *selectors])
    with (directory / "pytest.log").open("w") as log:
        proc = subprocess.run(argv, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
                              timeout=300, umask=int(mask, 8))
    raw = json.loads(report.read_text())
    failed = failed_nodes(raw["reports"], selectors)
    if (proc.returncode != int(bool(failed)) or raw["guard_hits"] or (directory / "guard.log").exists()
            or checkout_identity(root) != tree):
        raise ValueError(f"pytest infrastructure or checkout error: {directory}")
    info = dict(tree=tree, mask=mask, workers=workers, argv=argv, code=proc.returncode, failed=failed,
                phases_sha256=digest(report.read_bytes()), log_sha256=digest((directory / "pytest.log").read_bytes()))
    encoded = json.dumps(info, indent=2).encode()
    path = directory / ("probe-" + digest(encoded) + ".json")
    path.write_bytes(encoded)
    return dict(failed=failed, report=str(path))


def disposition(case, grouped, base_group, mask):
    node = case["selector"]
    if mask == "0077" and node in case["original"]["failed"] and node not in case["ordinary"]["failed"]:
        return ("mask-sensitive on candidate; also failed on restrictive baseline"
                if node in case["baseline"]["failed"] else "mask-sensitive on candidate only in these runs")
    if node in case["ordinary"]["failed"]:
        return "failed in ordinary isolation"
    if node in grouped["failed"]:
        return ("failed in grouped execution on both revisions" if node in base_group["failed"]
                else "failed in grouped execution on candidate only in these runs")
    return "original failure unconfirmed in these reruns"


def verify_evidence(evidence):
    if not evidence["report"]:
        return
    report = Path(evidence["report"])
    data = report.read_bytes()
    info = json.loads(data)
    if report.stem != "probe-" + digest(data) or info["failed"] != evidence["failed"]:
        raise ValueError(f"probe receipt changed: {report}")
    for name, field in (("phases.json", "phases_sha256"), ("pytest.log", "log_sha256")):
        if digest(report.with_name(name).read_bytes()) != info[field]:
            raise ValueError(f"probe evidence changed: {report.with_name(name)}")


def publish(batch, cases, grouped, base_group, mask, workers):
    if digest(Path(batch["source"]).read_bytes()) != batch["sha256"]:
        raise ValueError("captured source log changed")
    verify_evidence(grouped)
    verify_evidence(base_group)
    if [case["selector"] for case in cases] != batch["selectors"]:
        raise ValueError("incomplete batch")
    for case in cases:
        for mode in ("ordinary", "original", "baseline"):
            verify_evidence(case[mode])
        case["disposition"] = disposition(case, grouped, base_group, mask)
    data = dict(batch=batch, cases=cases, grouped=grouped, base_group=base_group, mask=mask, workers=workers)
    encoded = json.dumps(data, indent=2).encode()
    path = Path(batch["output"]) / ("receipt-" + digest(encoded) + ".json")
    path.write_bytes(encoded)
    return {"file": str(path), "cases": len(cases)}


if __name__ == "__main__":
    operation, payload = sys.argv[1:]
    result = {"discover": discover, "probe": probe, "publish": publish}[operation](**json.loads(Path(payload).read_text()))
    Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(result))
