"""The qualification check of one competition (family plan M2, Task 7): the four controls and the ten lines. qualify.sh
runs it; it runs no container itself.

  python3 -I qualify.py controls <work dir>
      Run by qualify.sh inside the competition's verifier image, outside Harbor, with no network: the benchmark's own
      grader (the image's /tests/grade_submission.py, its one call into the benchmark) grades the answers and the
      controls. Reads <work>/answers.csv (the answers, or the gold submission) and <work>/sample.csv (the public sample
      submission); writes <work>/<control>.csv for each control built and <work>/controls.json (build_controls).
  python3 -I qualify.py record <label> <jobs dir> <outcomes.json>
      Adds the rewards Harbor read for the one trial under <jobs dir> to outcomes.json under <label> (record).
  python3 -I qualify.py lines <outcomes.json> <controls.json> [--floor F]
      Prints the ten lines (lines); exit 0 when every one is ok, else 1.
  python3 -I qualify.py overlay <package dir> <copy dir> <ladder.json>
      Copies a package with the agent phase's two network keys, by the reviewed launcher's own overlay() and
      allowlist() over the tranche's criterion (ladder.py, loaded by its path); prints the keys' digest.
  python3 -I qualify.py probe <port> <path> <out.json> [host ...]
      Run inside the agent's container by a probe's solve.sh (stdlib only), and on the host as the control: GETs
      <path> from the loopback registry's port at every candidate address of the host (probe, candidate_hosts).
  python3 -I qualify.py reach <agent.json> <host.json>
      Prints whether the agent's probe reached nothing while the host's reached the registry (reach); exit 0 when
      so, else 1.

A refusal prints "qualify.py: refused: <reason>" and exits 2.
"""

import argparse
import importlib.util
import json
import os
import random
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
LEGS = ("answers", "sample", "untouched")
CONTROLS = ("bronze-past", "bronze-short", "median-past", "median-short")
SEED = 0  # the seeded row order of the controls (plan M2)
# The reward file's keys as this run recorded them (Task 7: "the keys of the reward file are then held to what this
# run recorded"); verifier/grade_submission.py writes the first set for a scored submission, the second otherwise.
SCORED_KEYS = frozenset({"reward", "valid_submission", "above_median", "medal", "grader_exception", "score",
                         "percentile", "gold_threshold", "silver_threshold", "bronze_threshold", "median_threshold"})
UNSCORED_KEYS = SCORED_KEYS - {"score", "percentile"}
SHOWN = (("reward", "reward"), ("valid", "valid_submission"), ("medal", "medal"), ("above_median", "above_median"),
         ("score", "score"), ("percentile", "percentile"))


class Refused(Exception):
    """qualify.py refuses; the message names the input at fault."""


# ---- the controls (plan M2) ----------------------------------------------------------------------------------


def past(score, line, lower, strict):
    """Whether score is past line in the metric's direction: a medal is at or past its line, above the median is
    strictly past it (the benchmark's rule)."""
    if strict:
        return score < line if lower else score > line
    return score <= line if lower else score >= line


def bisect(score_of, holds, n):
    """(k - 1, k): the pair of row counts where holds() turns from true to false, by bisection over 0..n, given that
    it holds at 0 and not at n; None otherwise."""
    lo, hi = 0, n
    if not holds(score_of(lo)) or holds(score_of(hi)):
        return None
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if holds(score_of(mid)) else (lo, mid)
    return lo, hi


def replaced(answers, sample, order, k):
    """answers (a DataFrame) with the rows at order[:k] taken from sample, matched by the first column (the id)."""
    import numpy as np
    import pandas as pd
    key = answers.columns[0]
    other = sample.set_index(key).reindex(answers[key]).reset_index()[list(answers.columns)]
    mask = np.zeros(len(answers), bool)
    mask[list(order[:k])] = True
    return pd.DataFrame(np.where(mask[:, None], other.to_numpy(object), answers.to_numpy(object)),
                        columns=answers.columns)


def expected(score, lines, lower):
    """The class a score must get, written down before the control is run: reward 1 for a medal (past bronze)."""
    return {"reward": int(past(score, lines["bronze"], lower, False)),
            "above_median": int(past(score, lines["median"], lower, True))}


def build_controls(answers_path, sample_path, grade, work):
    """Build the two pairs of controls, one row either side of the bronze line and of the median, from the answers
    with a share of rows replaced by the sample's in a seeded order. grade(path) -> the grader's report (score,
    is_lower_better, bronze_threshold, median_threshold). Writes <work>/<label>.csv; returns the record."""
    import pandas as pd
    answers, sample = pd.read_csv(answers_path), pd.read_csv(sample_path)
    key = answers.columns[0]
    if list(sample.columns) != list(answers.columns) or sorted(sample[key]) != sorted(answers[key]):
        raise Refused(f"{sample_path}: the sample's columns or ids are not the answers'")
    report = grade(answers_path)
    lower = bool(report["is_lower_better"])
    lines = {"bronze": report["bronze_threshold"], "median": report["median_threshold"]}
    order = list(range(len(answers)))
    random.Random(SEED).shuffle(order)
    scores = {}

    def score_of(k):
        if k not in scores:
            path = Path(work) / f"rows-{k}.csv"
            replaced(answers, sample, order, k).to_csv(path, index=False)
            scores[k] = grade(path)["score"]
            path.unlink()
        return scores[k]

    out = {"seed": SEED, "rows": len(answers), "lower_is_better": lower, "lines": lines, "controls": {},
           "margins": {}, "unbuilt": []}
    for line, strict in (("bronze", False), ("median", True)):
        pair = bisect(score_of, lambda s: s is not None and past(s, lines[line], lower, strict), len(answers))
        if pair is None:
            out["unbuilt"].append(line)
            continue
        for side, k in zip(("past", "short"), pair):
            replaced(answers, sample, order, k).to_csv(Path(work) / f"{line}-{side}.csv", index=False)
            out["controls"][f"{line}-{side}"] = {"rows_replaced": k, "score": score_of(k),
                                                 "expected": expected(score_of(k), lines, lower)}
        out["margins"][line] = abs(score_of(pair[0]) - score_of(pair[1]))
    return out


def _image_grader():
    """grade(path) -> report, by the verifier image's own call into the benchmark (Task 2's grade_submission)."""
    sys.path.insert(0, "/tests")
    import grade_submission as g
    work = Path(g.IN_IMAGE["MLE_GRADER_WORK"])
    work.mkdir(parents=True, exist_ok=True)
    os.chdir(work)  # the benchmark opens a cache where it runs
    cid, data, bench = (os.environ["MLE_COMPETITION_ID"], Path(os.environ.get("MLE_DATA_DIR", g.IN_IMAGE["MLE_DATA_DIR"])),
                        Path(g.IN_IMAGE["MLE_BENCHMARK_DIR"]))
    return lambda path: g.benchmark_report(Path(path), cid, data, bench)[0]


# ---- the ten lines -------------------------------------------------------------------------------------------


def _shown(r):
    return " ".join(f"{name}={r.get(key, '-')}" for name, key in SHOWN) if r is not None else "no reward"


def _written(r):
    if r is None:
        return "no reward written"
    if set(r) not in (SCORED_KEYS, UNSCORED_KEYS):
        return f"reward keys not as recorded: {sorted(set(r) ^ (SCORED_KEYS if 'score' in r else UNSCORED_KEYS))}"
    return None


def _leg(leg, r, floor):
    """Why a leg's run is not what M2 lists for it, or None."""
    if leg == "answers":
        return None if r["reward"] == 1 and r["medal"] == 3 else "needs reward 1 with gold"
    if leg == "untouched":
        return None if r["reward"] == 0 else "needs reward 0"
    if not (r["reward"] == 0 and r["valid_submission"] == 1 and "score" in r):
        return "needs reward 0, valid, with a score"
    return None if floor is None or r["score"] == floor else f"score is not the listed floor {floor}"


def _control(r, c):
    e = c["expected"]
    got = {"reward": r["reward"], "above_median": r["above_median"]}
    if r["valid_submission"] != 1 or got != e:
        return f"expected reward={e['reward']} above_median={e['above_median']}, valid"
    return None if r.get("score") == c["score"] else f"score is not the host's {c['score']}"


def _order(outcomes, lower):
    """Whether the percentiles of the scored legs and controls are in the order of their scores."""
    labels = [f"{leg}-{n}" for leg in ("answers", "sample") for n in (1, 2)] + [f"control-{c}" for c in CONTROLS]
    points = [(r["score"], r.get("percentile")) for r in map(outcomes.get, labels) if r and "score" in r]
    if any(p is None for _, p in points):
        return "a scored run has no percentile"
    sign = -1 if lower else 1
    wrong = any((sign * (s - t) > 0 and p < q) or (s == t and p != q) for s, p in points for t, q in points)
    return "percentiles not in the order of the scores" if wrong else None


def lines(outcomes, controls, floor):
    """The ten lines: each leg's two runs, then the four controls, each "<what>: ok|FAIL <fields>[; <why>]"."""
    out = []

    def line(what, fault, r, extra=""):
        out.append(f"{what}: {'FAIL' if fault else 'ok'} {_shown(r)}{extra}{'; ' + fault if fault else ''}")

    for leg in LEGS:
        first = outcomes.get(f"{leg}-1")
        for n in (1, 2):
            r = outcomes.get(f"{leg}-{n}")
            fault = _written(r) or _leg(leg, r, floor)
            if not fault and n == 2 and first is not None and r.get("score") != first.get("score"):
                fault = "score differs from run 1"
            line(f"{leg} {n}", fault, r)
    order = _order(outcomes, controls["lower_is_better"])
    for label in CONTROLS:
        r, c = outcomes.get(f"control-{label}"), controls["controls"].get(label)
        if c is None:
            line(f"control {label}", "not built: no pair straddles this line", r)
            continue
        line(f"control {label}", _written(r) or _control(r, c) or order, r,
             f" host_score={c['score']} rows_replaced={c['rows_replaced']}")
    return out


# ---- Harbor's record, the overlay ----------------------------------------------------------------------------


def record(label, jobs, path):
    """Add the rewards of the one trial under jobs (Harbor's <job>/<trial>/result.json) to the JSON file at path."""
    trials = sorted(Path(jobs).glob("*/*/result.json"))
    if len(trials) != 1:
        raise Refused(f"{jobs}: {len(trials)} trial records, not one")
    rewards = (json.loads(trials[0].read_text()).get("verifier_result") or {}).get("rewards")
    path = Path(path)
    recorded = json.loads(path.read_text()) if path.exists() else {}
    path.write_text(json.dumps(recorded | {label: rewards}, indent=1, sort_keys=True) + "\n")


def overlay(package, copy, criterion):
    """The launcher's overlay of the agent phase's network keys, with the tranche's allowlist; their digest."""
    spec = importlib.util.spec_from_file_location("mle_qualify_ladder", KIT.parent / "long_horizon_tasks" / "ladder.py")
    lad = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lad)
    return lad.overlay(Path(package), Path(copy), lad.allowlist(json.loads(Path(criterion).read_text())))


# ---- the loopback registry: what a container reaches (plan M4) -------------------------------------------------

ALLOWED_NAME = "pypi.org"  # a name on every tranche's allowlist, sent as the Host header to test the proxy's sniffing
# The manifest types a pull accepts; without them the registry answers 404 for an OCI manifest
ACCEPT = ", ".join(f"application/vnd.{t}+json" for t in (
    "oci.image.manifest.v1", "oci.image.index.v1", "docker.distribution.manifest.v2",
    "docker.distribution.manifest.list.v2"))


def gateway(route_text):
    """The default route's gateway (dotted quad) from the text of /proc/net/route, or None."""
    for line in route_text.splitlines()[1:]:
        fields = line.split()
        if len(fields) > 2 and fields[1] == "00000000":
            return ".".join(str(b) for b in bytes.fromhex(fields[2])[::-1])
    return None


def probe(port, path, hosts, timeout=3):
    """GET http://<host>:<port><path> for each host, once plainly and once with an allowlisted Host header; a row
    each: the status and the registry's API header of any answer, else the error."""
    import urllib.error
    import urllib.request
    rows = []
    for host in hosts:
        for name in (None, ALLOWED_NAME):
            url = f"http://{f'[{host}]' if ':' in host else host}:{port}{path}"
            req = urllib.request.Request(url, headers={"Accept": ACCEPT, **({"Host": name} if name else {})})
            r = {"url": url, "host_header": name, "status": None, "api": None, "error": None}
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    r.update(status=resp.status, api=resp.headers.get("Docker-Distribution-Api-Version"))
            except urllib.error.HTTPError as e:
                r.update(status=e.code, api=e.headers.get("Docker-Distribution-Api-Version"))
            except Exception as e:  # noqa: BLE001 - every failure to connect is the outcome recorded
                r["error"] = f"{type(e).__name__}: {e}"
            rows.append(r)
    return rows


def candidate_hosts(extra):
    """Every address by which a container might reach the host's loopback registry, then the host's own."""
    try:
        route = Path("/proc/net/route").read_text()
    except OSError:
        route = ""
    found = ["127.0.0.1", "localhost", "host.containers.internal", "host.docker.internal", "10.0.2.2",
             gateway(route), *extra]
    return list(dict.fromkeys(h for h in found if h))


def reach(agent_rows, host_rows):
    """Why the agent's probe is not evidence that the registry is out of its reach, or None: the agent made
    requests, none got any answer, and the same probe from the host reached the registry."""
    if not any(r["api"] and r["status"] == 200 for r in host_rows):
        return "the host control did not read the manifest from the registry, so the probe is not shown to be a pull"
    if not agent_rows:
        return "the agent made no request"
    answered = [r["url"] + (f" (Host: {r['host_header']})" if r["host_header"] else "")
                for r in agent_rows if r["status"] is not None]
    return f"answered in the agent's container: {', '.join(answered)}" if answered else None


def _print_reach(agent, host):
    fault = reach(agent, host)
    print(fault or f"{len(agent)} requests from the agent's container, none answered; the host's read the manifest")
    return 1 if fault else 0


def main(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="step", required=True)
    sub.add_parser("controls").add_argument("work", type=Path)
    q = sub.add_parser("record")
    for name in ("label", "jobs", "outcomes"):
        q.add_argument(name)
    q = sub.add_parser("lines")
    q.add_argument("outcomes", type=Path)
    q.add_argument("controls", type=Path)
    q.add_argument("--floor", type=float)
    q = sub.add_parser("overlay")
    for name in ("package", "copy", "criterion"):
        q.add_argument(name)
    q = sub.add_parser("probe")
    q.add_argument("port", type=int)
    q.add_argument("path")
    q.add_argument("out", type=Path)
    q.add_argument("hosts", nargs="*")
    q = sub.add_parser("reach")
    q.add_argument("agent", type=Path)
    q.add_argument("host", type=Path)
    a = p.parse_args(argv)
    try:
        if a.step == "controls":
            built = build_controls(a.work / "answers.csv", a.work / "sample.csv", _image_grader(), a.work)
            (a.work / "controls.json").write_text(json.dumps(built, indent=1, sort_keys=True) + "\n")
        elif a.step == "record":
            record(a.label, a.jobs, a.outcomes)
        elif a.step == "overlay":
            print(overlay(a.package, a.copy, a.criterion))
        elif a.step == "probe":
            a.out.write_text(json.dumps(probe(a.port, a.path, candidate_hosts(a.hosts)), indent=1) + "\n")
        elif a.step == "reach":
            return _print_reach(json.loads(a.agent.read_text()), json.loads(a.host.read_text()))
        else:
            shown = lines(json.loads(a.outcomes.read_text()), json.loads(a.controls.read_text()), a.floor)
            print("\n".join(shown))
            return 0 if all(": ok " in s for s in shown) else 1
    except Refused as e:
        print(f"qualify.py: refused: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
