"""Contract and numerical checks independent of presentation and prompt wording."""

import json

import pytest

from experiments.claim_check.inspect_claim import analyze, load_pair, read_json
from experiments.claim_check.report import HERE, build, write_report


def test_snapshot_crossovers_and_different_cohorts(tmp_path):
    groups = write_report(HERE / "e103.json", tmp_path / "check")
    assert len(list((tmp_path / "check/evidence").glob("*.json"))) == 6
    for scope, group in groups.items():
        for name, result in group["results"].items():
            packet = load_pair(tmp_path / f"check/evidence/{scope}-{name}.json")
            assert analyze(packet) == result
    assert json.loads((tmp_path / "check/report.json").read_text()) == groups
    assert (tmp_path / "check/index.html").stat().st_size > 0
    nine = groups["all"]
    primary = nine["results"]["start"]
    assert primary["left"] == primary["right"] == 7
    assert primary["changed"] and primary["both"] == 5
    assert set(primary["left_only"]) == {"IC2", "microLFP double"}
    assert set(primary["right_only"]) == {"Catalyst", "NCM1"}
    assert nine["results"]["solver"]["right"] == 7
    assert set(nine["common"]) == {"IC1", "microLFP single", "Fly001", "Gold TP2", "CNM scan39"}
    six = groups["registered"]
    assert six["results"]["start"]["left"] == 5
    assert six["results"]["start"]["right"] == six["results"]["solver"]["right"] == 4
    assert set(six["common"]) == {"IC1", "microLFP single", "Fly001"}
    with pytest.raises(FileExistsError):
        write_report(HERE / "e103.json", tmp_path / "check")


def test_tie_and_small_difference_are_distinct_and_row_order_irrelevant():
    data = dict(metric="error", left="one", right="two", rows=[
        dict(id="a", label="A", value=1, left=1, right=1.00000001),
        dict(id="b", label="B", value=5, left=5, right=4),
    ])
    result = analyze(data)
    assert result["left"] == result["both"] == 0 and result["right_only"] == ["A"]
    data["rows"].reverse()
    assert analyze(data) == result
    data["rows"][1]["right"] = 1
    assert not analyze(data)["changed"]


@pytest.mark.parametrize("wrong", [-0.01, None, "0.4", float("nan"), float("inf"), True])
def test_bad_reading_never_becomes_a_loss(wrong):
    data = read_json(HERE / "e103.json")
    data["cases"][1]["a3"] = wrong
    with pytest.raises(ValueError):
        build(data)


@pytest.mark.parametrize("defect", ["case", "roster", "flag", "label", "source"])
def test_partial_or_changed_identity_is_rejected(defect):
    evidence = read_json(HERE / "e103.json")
    rows = evidence["cases"]
    if defect == "case":
        rows[0] = rows[1]
    elif defect == "roster":
        rows.pop()
    elif defect == "flag":
        rows[0]["flagged"] = True
    elif defect == "label":
        rows[0]["label"] = rows[1]["label"]
    else:
        evidence["sources"].popitem()
    with pytest.raises(ValueError):
        build(evidence)


def test_ambiguous_keys_rejected(tmp_path):
    path = tmp_path / "pair.json"
    path.write_text('{"metric":"m","left":"a","right":"b","rows":[{"id":"a",'
                    '"label":"A","value":1,"left":2,"right":3,"right":1}]}')
    with pytest.raises(ValueError, match="duplicate JSON key"):
        load_pair(path)
