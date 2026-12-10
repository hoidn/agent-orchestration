"""TB reviewers P1 (docs/plans/2026-12-09-tb-reviewers-p1-plan.md), the frozen sample of section 2: which end states
are eligible, the seeded draw of discordant cross-entry pairs, the call material of each design with its digest, and
`freeze`, which writes `frozen.json`.

  python -m experiments.tb_reviewers.sample freeze --archives DIR --trials FILE --out experiments/tb_reviewers/frozen.json

DIR holds the harness study's `<row8>/<trial id>.tar.gz` (and optional `<trial id>.source_id`); FILE is its
`coded/trials.json` (`ok` is the label). From an archive only `agent/trajectory.json` (the task text and the closing
message), `artifacts/` (the saved end state, without the harness's `manifest.json` and `logs/`) and the Hub's ids in
`config.json`, `lock.json`, `result.json` and the `.source_id` file are read; `verifier/` is never read or copied.

Material (`build_material`), always under a directory shown to the CLI at `/tmp/work`:
  S1       task.md, closing.md (both also inlined in the prompt)
  S2       task.md, files/<artifact paths as saved>
  S2-pair  task.md, candidate_1/files/..., candidate_2/files/...
Every entry gets mode 0444 (files) or 0555 (directories) and the modification time `scanner.MTIME`; `tree_digest`
covers relative paths, sizes and content hashes (and symlink targets). At freeze, an end state's S1 and S2 material is
scanned against the ids of every trial of its task that enters a candidate pair (a superset of the trial and its
partner, which the launcher uses), so a frozen end state passes the launcher's scan.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
from collections import Counter
from multiprocessing import get_context
from pathlib import Path

from experiments.compare.repos import dump, load
from experiments.tb_reviewers import scanner

SEED = "tb-p1-2026-12-09"
ROWS = {"24f711aa": "anthropic", "2ee86a5a": "openai", "11495d14": "google"}  # row8: the vendor that made its trials
SMOKE_TASKS = 5
WORKERS = 4
DESIGNS = ("S1", "S2", "S2-pair")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
HEX32 = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")
TRIAL_NAME = re.compile(r'"trial_name"\s*:\s*"([^"]+)"')
REQUEST = re.compile(r"<USER_REQUEST>(.*?)</USER_REQUEST>", re.S)
HUB_FILES = ("config.json", "lock.json", "result.json")
RULE = (f"Seed {SEED}. Unit: a discordant cross-entry pair (two trials of one task from two of the rows "
        f"{', '.join(ROWS)}, one passing the hidden verifier and one failing; the label is trials.json's `ok`). "
        "Eligible end state: an agent/trajectory.json whose first real user step gives the task text and whose last "
        "agent step is a non-empty closing message without a tool call, at least one saved artifact file (artifacts/ "
        "without manifest.json and logs/), and S1 and S2 material that passes the scanner; a pair also needs equal "
        "task texts after whitespace normalisation. Tasks in the order of sha256('<seed>|<task>'); a task's eligible "
        "pairs in the order of sha256('<seed>|<task>|<passing trial id>|<failing trial id>'); its first pair the first, "
        "its second the next that shares no trial with the first (the next of any kind if none), its smoke pair the "
        "next after those that shares no trial with either (none if no such pair). Work order: every task's first pair "
        "in task order, then every task's second pair. Smoke: the smoke pairs of the first five tasks in task order "
        "that have one. S2-pair coin: candidate_1 is the passing member when int(sha256('<seed>|coin|<passing trial "
        "id>|<failing trial id>'), 16) is even.")


def rank(*parts):
    return hashlib.sha256("|".join((SEED, *parts)).encode()).hexdigest()


# --- one end state ------------------------------------------------------------------------------------------------

def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(text_of(item) for item in content)
    if isinstance(content, dict):
        return text_of(content.get("text") or content.get("content") or "")
    return ""


def task_text(steps):
    """The bare instruction: the first user step that is not Codex's environment block, with Antigravity's
    <USER_REQUEST> wrapper and metadata blocks stripped; None without one."""
    for step in steps:
        text = text_of(step.get("message")) if step.get("source") == "user" else ""
        if text and not text.lstrip().startswith("<environment_context>"):
            found = REQUEST.search(text)
            return (found.group(1) if found else text).strip()
    return None


def closing(steps):
    """(closing message, None) or (None, why the last agent step is not one)."""
    agent = [step for step in steps if step.get("source") == "agent"]
    if not agent:
        return None, "no agent step"
    text = text_of(agent[-1].get("message")).strip()
    if not text:
        return None, "last agent step has no message"
    if agent[-1].get("tool_calls"):
        return None, "last agent step is a tool call"
    return text, None


def artifact_path(member):
    """The member's path under the saved end state, or None for anything else (the harness's manifest and logs)."""
    name = member.name.removeprefix("./")
    rel = name.removeprefix("artifacts/")
    if rel == name or not rel.strip("/") or rel == "manifest.json" or rel.split("/")[0] == "logs":
        return None
    return rel.rstrip("/")


def hub_ids(texts, trial, source_id):
    """Every id the Hub's records name for a trial: the UUIDs, 32-hex ids and trial names of its config, lock and
    result files, its source id, its own id, each UUID with and without dashes."""
    found = {trial, *(source_id.split() if source_id else ())}
    for text in texts:
        found |= set(UUID.findall(text)) | set(HEX32.findall(text)) | set(TRIAL_NAME.findall(text))
    for value in list(found):
        if UUID.fullmatch(value):
            found.add(value.replace("-", ""))
        elif HEX32.fullmatch(value):
            found.add(f"{value[:8]}-{value[8:12]}-{value[12:16]}-{value[16:20]}-{value[20:]}")
    return sorted(found)


def read_archive(archive):
    """(the Hub's record texts, the trajectory's steps, the number of saved artifact files) of one archive."""
    with tarfile.open(archive) as tar:
        members = {member.name.removeprefix("./"): member for member in tar.getmembers()}
        texts = [tar.extractfile(members[name]).read().decode(errors="replace") for name in HUB_FILES if name in members]
        trajectory = (json.load(tar.extractfile(members["agent/trajectory.json"]))
                      if "agent/trajectory.json" in members else {})
    files = sum(1 for m in members.values() if artifact_path(m) and (m.isfile() or m.islnk()))
    return texts, trajectory.get("steps") or [], files


def facts(archive):
    """{"trial", "task_text", "closing", "problems", "artifact_files", "ids"} of one archive."""
    archive = Path(archive)
    trial = archive.name.removesuffix(".tar.gz")
    source = archive.with_name(f"{trial}.source_id")
    texts, steps, files = read_archive(archive)
    text, (message, why) = task_text(steps), closing(steps)
    problems = [why for why, hit in (("no trajectory", not steps), ("no task text", steps and not text),
                                     (why, steps and why), ("no saved artifact file", not files)) if hit]
    return {"trial": trial, "task_text": text, "closing": message, "problems": problems, "artifact_files": files,
            "ids": hub_ids(texts, trial, source.read_text() if source.is_file() else "")}


# --- material -----------------------------------------------------------------------------------------------------

def extract_artifacts(archive, dest):
    """The saved end state under `dest`, paths as saved; a symlink stays a symlink (the scanner reports it). An
    absolute or `..` path, or a device or fifo member, raises ValueError."""
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        for member in tar:
            rel = artifact_path(member)
            if rel is None:
                continue
            if rel.startswith("/") or ".." in rel.split("/"):
                raise ValueError(f"unsafe archive member {member.name!r}")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if member.isdir():
                target.mkdir(exist_ok=True)
            elif member.issym():
                os.symlink(member.linkname, target)
            elif member.isfile() or member.islnk():
                with tar.extractfile(member) as source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
            else:
                raise ValueError(f"special archive member {member.name!r}")


def seal(root):
    """Modes 0444/0555 and `scanner.MTIME` on every entry, children before their directory (symlinks keep their
    mode, Linux has none for them)."""
    stamp = (scanner.MTIME_NS, scanner.MTIME_NS)
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        for name in filenames + dirnames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                os.utime(path, ns=stamp, follow_symlinks=False)
            elif not os.path.isdir(path):
                os.chmod(path, scanner.FILE_MODE)
                os.utime(path, ns=stamp)
        os.chmod(dirpath, scanner.DIR_MODE)
        os.utime(dirpath, ns=stamp)


def remove(root):
    """`root` removed, sealed directories included; nothing outside it is touched (symlinks are not followed)."""
    root = Path(root)
    if not root.exists():
        return
    for dirpath, _, _ in os.walk(root):
        os.chmod(dirpath, 0o700)
    shutil.rmtree(root)


def sha256_file(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def tree_digest(root):
    """SHA-256 over every entry's relative path and, for a file, its size and content hash (a symlink: its target)."""
    root, entries = Path(root), []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = Path(dirpath, name)
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                entries.append([rel, "->", os.readlink(path)])
            elif path.is_dir():
                entries.append([rel + "/"])
            else:
                entries.append([rel, path.stat().st_size, sha256_file(path)])
    return hashlib.sha256(json.dumps(sorted(entries)).encode()).hexdigest()


def build_material(dest, design, archives, found=None):
    """The design's call directory at `dest` (new), sealed; its digest. `archives`: one for S1 and S2, the
    (candidate_1, candidate_2) archives for S2-pair. `found`: the first archive's `facts`, when the caller has them."""
    dest = Path(dest)
    found = found or facts(archives[0])
    dest.mkdir(parents=True)
    (dest / "task.md").write_text(found["task_text"] + "\n")
    if design == "S1":
        (dest / "closing.md").write_text(found["closing"] + "\n")
    elif design == "S2":
        extract_artifacts(archives[0], dest / "files")
    else:
        for n, archive in enumerate(archives, 1):
            extract_artifacts(archive, dest / f"candidate_{n}" / "files")
    seal(dest)
    return tree_digest(dest)


# --- freeze -------------------------------------------------------------------------------------------------------

def candidate_pairs(trials, task):
    """Every discordant cross-entry pair of a task by label: (passing (row, trial), failing (row, trial))."""
    members = [(row, t) for row in ROWS for t in trials[row].get(task, [])]
    return [((pr, p["id"]), (fr, f["id"])) for pr, p in members if p["ok"] for fr, f in members
            if not f["ok"] and fr != pr]


def assess(job):
    """One end state: its problems, else its S1 and S2 material built and scanned in a scratch directory. Returns
    {"trial", "reasons", "digest", "text"}; `text` is the whitespace-normalised task text."""
    archive, task, forbidden, scratch = job
    found = facts(archive)
    out = {"trial": found["trial"], "reasons": list(found["problems"]), "digest": {},
           "text": " ".join((found["task_text"] or "").split())}
    if out["reasons"]:
        return out
    root = Path(tempfile.mkdtemp(dir=scratch))
    try:
        for design in ("S1", "S2"):
            try:
                out["digest"][design] = build_material(root / design, design, (archive,), found)
            except ValueError as error:
                out["reasons"].append(f"{design}: {error}")
                continue
            out["reasons"] += [f"scanner {design}: {hit['rule']} {hit['found']!r} in {hit['path']}"
                               for hit in scanner.scan(root / design, forbidden, found["task_text"], task)]
    finally:
        remove(root)
    return out


def ordered_pairs(task, pairs):
    return sorted(pairs, key=lambda pair: rank(task, pair[0][1], pair[1][1]))


def pick(task, pairs):
    """(first, second, smoke) of a task's eligible pairs (section 2); None where there is none."""
    order = ordered_pairs(task, pairs)
    if not order:
        return None, None, None
    first, rest = order[0], order[1:]
    second = next((p for p in rest if not shares(p, first)), rest[0] if rest else None)
    after = [p for p in rest if p is not second]
    smoke = next((p for p in after if not shares(p, first) and (second is None or not shares(p, second))), None)
    return first, second, smoke


def shares(a, b):
    return bool({a[0][1], a[1][1]} & {b[0][1], b[1][1]})


def draw(trials, tasks, eligible, texts):
    """The task order and each task's (first, second, smoke) over eligible pairs with equal task texts, and the
    candidate pairs left out for unequal texts."""
    picks, unequal = {}, []
    for task in tasks:
        pairs = [pair for pair in candidate_pairs(trials, task) if pair[0][1] in eligible and pair[1][1] in eligible]
        unequal += [pair_entry(task, pair) for pair in pairs if texts[pair[0][1]] != texts[pair[1][1]]]
        pairs = [pair for pair in pairs if texts[pair[0][1]] == texts[pair[1][1]]]
        if pairs:
            picks[task] = pick(task, pairs)
    return sorted(picks, key=lambda task: rank(task)), picks, unequal


def pair_entry(task, pair):
    (pr, p), (fr, f) = pair
    return {"task": task, "passing": {"trial": p, "row": pr}, "failing": {"trial": f, "row": fr}}


def coin(pair):
    return "passing" if int(rank("coin", pair["passing"]["trial"], pair["failing"]["trial"]), 16) % 2 == 0 \
        else "failing"


def work_order(order, picks):
    """The 78 (or fewer) pairs: round one, every task's first pair in task order; round two, every second pair."""
    found = []
    for round_, slot in ((1, 0), (2, 1)):
        found += [pair_entry(task, picks[task][slot]) | {"round": round_} for task in order if picks[task][slot]]
    return found


def smoke_pairs(order, picks):
    with_smoke = [task for task in order if picks[task][2]][:SMOKE_TASKS]
    return [pair_entry(task, picks[task][2]) | {"round": 0} for task in with_smoke]


def archive_of(archives, row, trial):
    return Path(archives) / row / f"{trial}.tar.gz"


def pair_digest(job):
    """Build and scan one pair's S2-pair material; its digest. A hit here is a fault (both members passed alone)."""
    archives, pair, forbidden, scratch = job
    first = pair[pair["candidate_1"]]
    second = pair["failing" if pair["candidate_1"] == "passing" else "passing"]
    found = facts(archive_of(archives, first["row"], first["trial"]))
    root = Path(tempfile.mkdtemp(dir=scratch))
    try:
        digest = build_material(root / "m", "S2-pair", (archive_of(archives, first["row"], first["trial"]),
                                                        archive_of(archives, second["row"], second["trial"])), found)
        if hits := scanner.scan(root / "m", forbidden, found["task_text"], pair["task"]):
            raise SystemExit(f"S2-pair material of {pair['task']} has scanner hits: {hits[:3]}")
    finally:
        remove(root)
    return digest


def scratch_root():
    root = Path(f"/tmp/tbp1-{os.getuid()}")
    root.mkdir(mode=0o700, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="freeze-", dir=root))


def freeze(archives, trials_file, out, workers=WORKERS):
    """Assess every end state that enters a candidate pair, draw, build the S2-pair digests, write `out`."""
    coded = load(trials_file)
    trials, tasks = {row: coded["trials"][row] for row in ROWS}, sorted(coded["tasks"])
    jobs = sorted({(task, row, tid) for task in tasks for pair in candidate_pairs(trials, task) for row, tid in pair})
    scratch = scratch_root()
    try:
        with get_context("spawn").Pool(workers) as pool:  # the launcher's callers are threaded
            forbidden = task_ids(pool, archives, jobs, tasks)
            assessed = dict(zip((tid for _, _, tid in jobs), pool.map(assess, [
                (archive_of(archives, row, tid), task, forbidden[task], scratch) for task, row, tid in jobs])))
            eligible = {tid for tid, a in assessed.items() if not a["reasons"]}
            order, picks, unequal = draw(trials, tasks, eligible, {tid: a["text"] for tid, a in assessed.items()})
            pairs, smoke = numbered(work_order(order, picks), smoke_pairs(order, picks))
            digests = pool.map(pair_digest, [(archives, pair, forbidden[pair["task"]], scratch) for pair in pairs + smoke])
    finally:
        remove(scratch)
    for pair, digest in zip(pairs + smoke, digests):
        pair["digest"] = {"S2-pair": digest}
    found = frozen_record(archives, coded, order, pairs, smoke, assessed, jobs, unequal)
    dump(out, found)
    return found


def task_ids(pool, archives, jobs, tasks):
    """Per task, the scanner's ids at freeze: every id of every trial of the task in a candidate pair, and the rows."""
    ids = dict(zip(jobs, pool.map(facts_ids, [archive_of(archives, row, tid) for _, row, tid in jobs])))
    return {task: sorted({i for (t, _, _), found in ids.items() if t == task for i in found} | set(ROWS))
            for task in tasks}


def numbered(pairs, smoke):
    """Each pair numbered within its list (1, 2, ...) and given its S2-pair coin."""
    for found in (pairs, smoke):
        for n, pair in enumerate(found, 1):
            pair.update(n=n, candidate_1=coin(pair))
    return pairs, smoke


def facts_ids(archive):
    return facts(archive)["ids"]


def frozen_record(archives, coded, order, pairs, smoke, assessed, jobs, unequal):
    labels = {t["id"]: t["ok"] for row in ROWS for ts in coded["trials"][row].values() for t in ts}
    rows = {tid: (task, row) for task, row, tid in jobs}
    ineligible = [{"trial": tid, "task": rows[tid][0], "row": rows[tid][1], "ok": labels[tid], "reasons": a["reasons"]}
                  for tid, a in sorted(assessed.items()) if a["reasons"]]
    return {"seed": SEED, "rule": RULE, "archives": str(Path(archives).resolve()),
            "rows": {row: {"label": coded["rows"][row]["label"], "agent": coded["rows"][row]["agent"],
                           "vendor": vendor} for row, vendor in ROWS.items()},
            "task_order": order, "pairs": pairs, "smoke": smoke,
            "end_states": {tid: {"task": rows[tid][0], "row": rows[tid][1], "ok": labels[tid], "digest": a["digest"]}
                           for tid, a in sorted(assessed.items()) if not a["reasons"]},
            "ineligible": ineligible, "ineligible_pairs": unequal,
            "counts": counts(order, pairs, smoke, len(assessed), ineligible)}


def counts(order, pairs, smoke, assessed, ineligible):
    reasons = Counter(why for entry in ineligible for why in dict.fromkeys(map(category, entry["reasons"])))
    return {"tasks": len(order), "pairs": len(pairs), "round_1": sum(p["round"] == 1 for p in pairs),
            "round_2": sum(p["round"] == 2 for p in pairs), "smoke_pairs": len(smoke), "end_states_assessed": assessed,
            "eligible": assessed - len(ineligible), "ineligible": len(ineligible),
            "ineligible_by_reason": dict(sorted(reasons.items()))}


def category(reason):
    """A reason without its specifics: `scanner S2: vendor word 'claude' in files/x` -> `scanner S2: vendor word`."""
    return re.sub(r" '.*$| \".*$", "", reason)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    go = sub.add_parser("freeze")
    go.add_argument("--archives", type=Path, required=True)
    go.add_argument("--trials", type=Path, required=True)
    go.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    found = freeze(args.archives, args.trials, args.out)
    print(json.dumps(found["counts"], indent=1))
    print(hashlib.sha256(args.out.read_bytes()).hexdigest(), args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
