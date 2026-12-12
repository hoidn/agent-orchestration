"""Paper figure recovery decisions and acceptance evidence."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys

import pytest

from experiments.figure_recovery import recover
from tests.agent_session_shims import closed_path
from tests.workflow_evaluated_host_input_helpers import snapshot


ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "experiments/figure_recovery"


def test_active_figures_follow_only_included_sources(tmp_path):
    (tmp_path / "manuscript.tex").write_text(r"\input{results}")
    (tmp_path / "results.tex").write_text(
        "% \\includegraphics{figures/commented.pdf}\n"
        "\\includegraphics[width=1in]{figures/active.pdf}\n"
        "\\includegraphics{figures/unknown}\n"
    )
    (tmp_path / "retired.tex").write_text(r"\includegraphics{figures/retired.pdf}")
    assert recover.active_figures(tmp_path, {"active", "commented", "retired"}) == ["active"]


def test_visual_match_requires_all_recorded_inputs(tmp_path, monkeypatch):
    accepted = tmp_path / "accepted/example"
    rendered = tmp_path / "fresh/example"
    generator = recover.SCIENCE / recover.SOURCE
    staged_generator = tmp_path / generator.name
    evidence = tmp_path / "dataset.csv"
    for stem, source in ((accepted, generator), (rendered, staged_generator)):
        stem.parent.mkdir()
        for ext in (".pdf", ".png", ".caption.md"):
            stem.with_suffix(ext).write_bytes(b"same")
        checksum = recover.digest(stem.with_suffix(".caption.md"))
        paths = [stem.with_suffix(".caption.md"), source, evidence]
        document = {"inputs": [{"path": str(p), "filename": p.name, "sha256": checksum} for p in paths],
                    "paper_variant": "s2"}
        recover.write(stem.with_suffix(".provenance.json"), document)
    monkeypatch.setattr(recover, "image_identity", recover.digest)
    monkeypatch.setattr(recover, "pdf_identity", recover.digest)
    assert all(row["matches"] for row in recover.compare(accepted, rendered, staged_generator).values())
    path = rendered.with_suffix(".provenance.json")
    document = recover.read(path)
    document["inputs"][2]["sha256"] = "0" * 64
    recover.write(path, document)
    checks = recover.compare(accepted, rendered, staged_generator)
    assert {key for key, row in checks.items() if not row["matches"]} == {"input " + str(evidence)}
    document["inputs"].pop()
    recover.write(path, document)
    with pytest.raises(ValueError, match="incomplete"):
        recover.compare(accepted, rendered, staged_generator)


def test_git_recovery_refuses_unmatched_blob(tmp_path, monkeypatch):
    source = tmp_path / recover.SOURCE
    source.parent.mkdir(parents=True)
    source.write_text("current\n")
    monkeypatch.setattr(recover, "SCIENCE", tmp_path)
    monkeypatch.setattr(subprocess, "check_output", lambda *args: b"historical but wrong\n")
    with pytest.raises(ValueError, match="differs"):
        recover.documented_source({"commit": "1" * 40}, "0" * 64, tmp_path)
    assert not (tmp_path / source.name).exists()


def test_public_workflow_routes_each_figure_and_resumes(tmp_path):
    for name in ("recover.orc", "commands.json"):
        shutil.copy(EXAMPLE / name, tmp_path)
    (tmp_path / "recover.py").write_text(
        "import os, sys, json\n"
        "from pathlib import Path\n"
        "action, *args = sys.argv[1:]\n"
        "with Path('calls').open('a') as calls: calls.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if action == 'discover':\n"
        "    result = dict(stage='batch', figures=['ordinary', 'fallback', 'unresolved'])\n"
        "else:\n"
        "    stage, figure, mode, *receipt = args\n"
        "    evidence = f'{figure}/{mode}'\n"
        "    if action == 'attempt':\n"
        "        ok = figure == 'ordinary' or (figure == 'fallback' and mode == 'documented')\n"
        "        result = dict(matches=ok, receipt=evidence)\n"
        "    else:\n"
        "        assert action == 'accept' and receipt == [evidence]\n"
        "        result = dict(figure=figure, status='accepted-' + mode, receipt=evidence)\n"
        "Path(os.environ['ORCHESTRATOR_OUTPUT_BUNDLE_PATH']).write_text(json.dumps(result))\n"
    )
    def cli(*args):
        return subprocess.run([sys.executable, "-B", "-m", "orchestrator", *args],
                              cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT), "PATH": closed_path()},
                              check=True, capture_output=True, text=True, timeout=30)
    cli("run", "recover.orc", "--state-dir", "runs")
    run, = (tmp_path / "runs").iterdir()
    assert [item["status"] for item in snapshot(run).terminal.data["value"]] == [
        "accepted-default", "accepted-documented", "withheld"]
    calls = (tmp_path / "calls").read_text()
    assert [json.loads(line)[1:] for line in calls.splitlines() if json.loads(line)[0] == "attempt"] == [
        ["batch", "ordinary", "default"], ["batch", "fallback", "default"], ["batch", "fallback", "documented"],
        ["batch", "unresolved", "default"], ["batch", "unresolved", "documented"]]
    cli("resume", run.name, "--state-dir", "runs")
    assert (tmp_path / "calls").read_text() == calls


def test_accept_rechecks_exports_before_publishing(tmp_path):
    directory = tmp_path / "render"
    directory.mkdir()
    exports = {}
    for ext in recover.FORMATS:
        path = directory / ("figure" + ext)
        path.write_bytes(b"verified")
        exports[ext] = recover.digest(path)
    receipt = directory / "receipt.json"
    recover.write(receipt, dict(matches=True, figure="figure", recipe="default", exports=exports))
    (directory / "figure.pdf").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed after verification"):
        recover.accept(tmp_path, "figure", "default", receipt)
    assert not (tmp_path / "accepted/figure").exists()
