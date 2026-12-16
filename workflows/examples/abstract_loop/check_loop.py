"""Run the workflow in temporary directories with scripted, offline provider replies."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from words import measure

root = Path(__file__).resolve().parent

ok = {"verdict": "SUPPORTED", "evidence": "AUDIT_ONLY", "correction": ""}
fix = {"verdict": "CORRECTABLE", "evidence": "AUDIT_ONLY", "correction": "SPECIFIC_CORRECTION"}
bad = {"verdict": "UNSUPPORTED", "evidence": "NO_SUPPORT", "correction": ""}


def vote(argument, prose="TIE"):
    return {"argument": argument, "prose": prose, "reason": "EDITOR_ONLY"}


a, b, tie = (vote(c) for c in ("A", "B", "TIE"))


def exercise(seed, replies, limit=1):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for name in ("abstract_loop.orc", "commands.json", "words.py"):
            shutil.copy(root / name, work)
        (work / "providers.json").write_text('{"providers.pi":"claude_plain"}')
        fake = work / "claude"
        fake.write_text(f"#!{sys.executable}\n" + '''
import json, os
from pathlib import Path
out = Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"])
queue = Path("replies.json")
data = json.loads(queue.read_text())
out.write_text(json.dumps(data.pop(0)))
queue.write_text(json.dumps(data))
with open("seen.jsonl", "a") as log:
    print(json.dumps(out.with_name("prompt.txt").read_text()), file=log)
''')
        fake.chmod(0o700)
        (work / "replies.json").write_text(json.dumps(replies))
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"],
                   PYTHONPATH=str(root.parents[2]))
        subprocess.run([sys.executable, "-m", "orchestrator", "run", "abstract_loop.orc",
                        "--input", "seed=" + seed, "--input", f"limit={limit}", "--max-retries", "0"],
                       cwd=work, env=env, check=True, stdout=subprocess.DEVNULL)
        result = json.loads(next(work.glob(".orchestrate/runs/*/state.json")).read_text())["workflow_outputs"]
        prompts = [json.loads(row) for row in (work / "seen.jsonl").read_text().splitlines()]
        assert len(prompts) == len(replies)
        assert all("AUDIT_ONLY" not in prompt and "EDITOR_ONLY" not in prompt for prompt in prompts)
        return result, prompts


seed = json.loads((root / "inputs.json").read_text())["seed"]
assert seed == (root / "seed.txt").read_text().strip()
minimal = (seed.replace("standard maximum", "fixed-probe maximum")
           .replace("matched phase accuracy", "matched phase error")
           .replace("frames/s", "patterns/s").replace("many updates across the full-resolution image",
                                                     "many full-resolution updates")
           .replace("is too slow", "can be too slow"))
old = (root / "v10-regression.txt").read_text().strip()
assert measure(seed)["words"] == 152 and measure(seed)["issues"]
assert measure(minimal) == {"words": 150, "issues": []}
assert measure(old)["words"] == 150 and len(measure(old)["issues"]) == 2
assert measure("3.5× faster at 512 × 512 pixels")["issues"] == []
assert measure("over tenfold and 2.7- to 4.5-fold")["issues"] == []
assert measure(r"$>10\times$ faster")["issues"]
assert measure("first\n\nsecond")["issues"]

# Replay the actual rejected-by-author abstract, then a cosmetically fixed
# version with the same intrusions. Only the minimal revision can survive.
polished = old.replace(">10×", "over tenfold").replace("2.7–4.5-fold", "2.7- to 4.5-fold")
polished = (polished.replace(" median throughput", " throughput")
            .replace("rapid tomography", "tomography").replace("rapid X-ray", "X-ray"))
assert measure(polished) == {"words": 150, "issues": []}
result, prompts = exercise(seed, [
    fix, minimal, ok, tie, tie, old, polished, ok, vote("A", "B"), b,
])
assert result["best"]["abstract"] == minimal and not result["unchanged"]
assert result["baselineVotes"] == [tie, tie]
r = result["history"][0]
assert r["proposal"]["candidate"]["check"]["verdict"] == "UNCHECKED"
assert not r["proposal"]["votes"] and not r["synthesis"]["accepted"]
assert fix["correction"] in prompts[1] and minimal in prompts[2]
assert all(fix["correction"] not in p for p in prompts[2:])
# Check which calls receive the local source paths without matching prompt prose.
for i in (1, 3, 4, 5, 6, 8, 9):
    for guide in ("ABSTRACT-STYLE-GUIDE.md", "PROSE-EDITING.md",
                  "prompts/scientific-writing-agent.md", "TERMS.md"):
        assert f"manuscript/{guide}" in prompts[i]
for i in (0, 2, 5, 6, 7):
    assert "manuscript/manuscript.pdf" in prompts[i]
assert old not in prompts[6]
assert seed in prompts[5] and minimal in prompts[5]
assert prompts[3].index(seed) < prompts[3].index(minimal)
assert prompts[4].index(seed) > prompts[4].index(minimal)
assert seed not in prompts[8] and minimal in prompts[8] and polished in prompts[8]

# A repair cannot silently supplant an overlength original if prose suffers.
result, _ = exercise(seed, [ok, "trim", ok, vote("B", "A"), a, seed, seed])
assert result["variant"] == "NEEDS_EDIT" and "best" not in result
assert result["seed"]["abstract"] == seed and result["baseline"]["abstract"] == "trim"

# A candidate must beat both a neutral minimal repair and the author's text.
result, prompts = exercise(seed, [
    ok, minimal, ok, tie, tie, "stronger", ok, "stronger", b, a, a, b,
])
assert result["best"]["abstract"] == "stronger"
assert seed in prompts[-1] and minimal not in prompts[-1]
assert result["history"][0]["proposal"]["originalVotes"] == [a, b]

# A split against the original prevents displacement. In the last round
# the editor returns an overlength proposal unchanged. It stays ineligible.
overlength = "word " * 151
result, prompts = exercise("author123", [
    ok, "proposal1", ok, "synthesis1", b, a, ok, tie, tie,
    "proposal2", bad, "synthesis2", ok, b, a, a, a,
    overlength, overlength, "synthesis3", ok, tie, tie,
], limit=6)
assert result["best"]["abstract"] == "proposal1" and result["rounds"] == 3
assert prompts[4].index("author123") < prompts[4].index("proposal1")
assert prompts[5].index("author123") > prompts[5].index("proposal1")
assert "proposal1" in prompts[13] and "synthesis2" in prompts[13]
assert "author123" in prompts[15] and "synthesis2" in prompts[15]
assert not result["history"][1]["synthesis"]["accepted"]
assert result["history"][2]["proposal"]["candidate"]["words"] == 151
assert "proposal1" in prompts[3] and "proposal2" not in prompts[11]
assert overlength in prompts[18] and overlength not in prompts[19]
for i in (9, 11, 17, 19):
    assert "author123" in prompts[i] and prompts[i].count("proposal1") == 1
    assert "synthesis1" not in prompts[i] and "synthesis2" not in prompts[i]

# A failed repair cannot qualify the original or give its replacement a free win.
result, prompts = exercise("original", [fix, "still wrong", bad, "rewrite", ok, "rewrite", tie, tie])
assert result["variant"] == "NEEDS_EDIT" and "original" in prompts[-1]

# A corrected proposal must itself pass verification before it can be compared.
result, prompts = exercise("original", [ok, "overclaim", fix, "repaired", bad, "original"])
assert result["unchanged"] and result["best"]["abstract"] == "original"
assert "repaired" in prompts[-2] and "repaired" not in prompts[-1]

# Prose alone may justify an improvement but a tie preserves a valid original.
result, _ = exercise("original", [ok, "clearer", ok, "clearer", vote("TIE", "B"), vote("TIE", "A")])
assert result["best"]["abstract"] == "clearer"
result, _ = exercise("original", [ok, "alternative", ok, "alternative", tie, tie])
assert result["unchanged"] and result["best"]["abstract"] == "original"

# A trimmed proposal must pass verification before the other writer sees it.
# Both judges still have to approve it. Repeating the raw draft costs no retry.
trimmed = "shorter " * 150
result, prompts = exercise("original", [ok, overlength, trimmed, ok, overlength, b, a])
assert result["best"]["abstract"] == trimmed and result["best"]["words"] == 150
assert overlength in prompts[2] and trimmed in prompts[3]
assert trimmed in prompts[4] and overlength not in prompts[4]
assert result["history"][0]["proposal"]["accepted"]
assert not result["history"][0]["synthesis"]["votes"]

# A synthesis gets the same opportunity, but a repaired challenger cannot
# replace a valid incumbent on a tie.
result, _ = exercise("original", [ok, "original", overlength, trimmed, ok, tie, tie])
synthesis = result["history"][0]["synthesis"]
assert result["unchanged"] and synthesis["candidate"]["words"] == 150
assert synthesis["votes"] == [tie, tie] and not synthesis["accepted"]

# A changed but still overlength draft gets no second trim. A trimmed draft
# with a factual error also exhausts its one repair and cannot go to a vote.
result, _ = exercise("original", [
    ok, "word " * 152, overlength, "alternative " * 151, trimmed, fix,
])
failed = result["history"][0]
assert result["unchanged"] and not failed["proposal"]["votes"] and not failed["synthesis"]["votes"]
assert failed["proposal"]["candidate"]["check"]["verdict"] == "UNCHECKED"
assert failed["synthesis"]["candidate"]["check"]["verdict"] == "CORRECTABLE"
print("Passed 11 offline workflow scenarios and submission-format checks.")
