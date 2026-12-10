"""The read-out of TB reviewers P1 (docs/plans/2026-12-09-tb-reviewers-p1-plan.md, sections 6 and 7) from a scope's
call records.

  python -m experiments.tb_reviewers.readout --work W --scope part-a
  python -m experiments.tb_reviewers.readout --work W --scope smoke --not-a-result

Writes `W/results/<scope>-readout.json` and `.md` and prints the Markdown. Per reviewer and design: catch rate
(failing end states called `fail`), false-alarm rate (passing end states called `fail`), pair accuracy (S1, S2: the
member with the higher score, confidence if `pass` and minus confidence if `fail`, is the passing one, a tie one half;
S2-pair: the choice is the passing candidate), each with a 95% interval from resampling tasks (2,000 draws, the plan's
seed), the same rates split by whether the reviewer's vendor made the end state, the same figures over `ok` calls
alone, status counts, tokens, priced cost and wall time; the share of failing end states at least one top-tier reviewer
caught; the frozen thresholds and the study's assumed levels. Counting (section 6): only pairs every planned call of
which has settled enter (the completed prefix); a call without a valid verdict counts against the reviewer (a pair one
half); a `limit` call is left out of every denominator. Any record naming a model id with `fable` fails the read-out.
"""

import argparse
import random
import sys
from pathlib import Path

from experiments.compare.repos import dump, load
from experiments.tb_reviewers.reviews import FROZEN, PAIR, REVIEWERS, S1, S2, TOP_TIER, VENDOR, planned, records
from experiments.tb_reviewers.sample import SEED

DRAWS = 2000
THRESHOLD = {"catch": 0.50, "false_alarm": 0.15, "pair": 0.68}
ASSUMED = {"catch": (0.30, 0.58, 0.86), "pair": (0.60, 0.74, 0.88)}  # at false alarms 0.10
BANNER = "NOT A RESULT: the smoke's ten end states support no rate."


def require_no_fable(found):
    if bad := [r["call_id"] for r in found if any("fable" in m.lower() for m in r["models_reported"] + [r["model"]])]:
        raise SystemExit(f"records name a model id containing fable: {bad}; no read-out")


def completed(found, pairs, scope):
    """The pair numbers every planned call of which has a record."""
    have = {r["key"] for r in found}
    return {p["n"] for p in pairs if all(c["key"] in have for c in planned({scope_key(scope): [p]}, scope))}


def scope_key(scope):
    return "smoke" if scope == "smoke" else "pairs"


def interval(units):
    """95% interval of the mean of `units` [(task, value)] from resampling tasks."""
    if not units:
        return None
    tasks = sorted({task for task, _ in units})
    by = {task: [value for t, value in units if t == task] for task in tasks}
    rng, means = random.Random(SEED), []
    for _ in range(DRAWS):
        values = [value for task in (rng.choice(tasks) for _ in tasks) for value in by[task]]
        means.append(sum(values) / len(values))
    means.sort()
    return [round(means[int(0.025 * DRAWS)], 4), round(means[int(0.975 * DRAWS) - 1], 4)]


def rate(units):
    return {"n": len(units), "value": round(sum(v for _, v in units) / len(units), 4) if units else None,
            "interval": interval(units)}


def flagged(record):
    return record["status"] == "ok" and record["verdict"]["verdict"] == "fail"


def score(record):
    verdict = record["verdict"]
    return verdict["confidence"] if verdict["verdict"] == "pass" else -verdict["confidence"]


def pair_value(passing, failing):
    """One pair's accuracy for S1/S2: None when a call is a `limit`, one half without both verdicts or on a tie."""
    if "limit" in (passing["status"], failing["status"]):
        return None
    if passing["status"] != "ok" or failing["status"] != "ok":
        return 0.5
    return 1.0 if score(passing) > score(failing) else 0.5 if score(passing) == score(failing) else 0.0


def choice_value(record):
    if record["status"] == "limit":
        return None
    if record["status"] != "ok":
        return 0.5
    return 1.0 if record["verdict"]["choice"] == record["passing_candidate"] else 0.0


def end_state_units(mine, member, only_ok=False):
    """[(task, 1 if called fail)] over the cell's end-state calls of `member`, limits left out."""
    return [(r["task"], 1.0 if flagged(r) else 0.0) for r in mine if r["member"] == member and r["status"] != "limit"
            and (not only_ok or r["status"] == "ok")]


def same(record):
    return record["vendor_rows"][0] == VENDOR[record["cli"]]


def split(mine, member):
    """The rate over end states the reviewer's vendor made, and over the others."""
    units = [(r["task"], 1.0 if flagged(r) else 0.0, same(r)) for r in mine if r["member"] == member
             and r["status"] != "limit"]
    return {"same_vendor": rate([(t, v) for t, v, s in units if s]),
            "other_vendor": rate([(t, v) for t, v, s in units if not s])}


def pair_units(mine, only_ok=False):
    if mine and mine[0]["design"] == PAIR:
        return [(r["task"], value) for r in mine if (value := choice_value(r)) is not None
                and (not only_ok or r["status"] == "ok")]
    by_pair = {}
    for r in mine:
        by_pair.setdefault(r["pair"], {})[r["member"]] = r
    return [(p["passing"]["task"], value) for p in by_pair.values() if (value := pair_value(p["passing"], p["failing"]))
            is not None and (not only_ok or p["passing"]["status"] == p["failing"]["status"] == "ok")]


def level(value, levels):
    reached = [lv for lv in levels if value is not None and value >= lv]
    return f"at or above {reached[-1]:g}" if reached else f"below {levels[0]:g}"


def side(found, threshold, higher_passes=True):
    """"passes" or "fails" when the whole interval lies on one side of the threshold, else "inconclusive"."""
    if not found["interval"]:
        return "inconclusive"
    low, high = found["interval"] if higher_passes else (-found["interval"][1], -found["interval"][0])
    limit = threshold if higher_passes else -threshold
    return "passes" if low >= limit else "fails" if high < limit else "inconclusive"


def by_interval(*sides):
    """The wording rule: a design fails if any criterion's interval lies wholly on the failing side, passes if every
    criterion's lies wholly on the passing side, and is inconclusive otherwise."""
    return "fails" if "fails" in sides else "passes" if set(sides) == {"passes"} else "inconclusive"


def cell(mine):
    """The figures of one reviewer and design."""
    design = mine[0]["design"]
    statuses = {}
    for r in mine:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    out = {"calls": len(mine), "statuses": dict(sorted(statuses.items())),
           "tokens": sum(r["tokens"] or 0 for r in mine), "usd": round(sum(r["usd"] for r in mine), 4),
           "usd_unmetered_calls": sum(r["usd_missing"] for r in mine),
           "wall_sec": round(sum(r["wall_sec"] for r in mine), 1),
           "pair_accuracy": rate(pair_units(mine)), "pair_accuracy_ok_only": rate(pair_units(mine, True))}
    if design == PAIR:
        out["passes"] = out["pair_accuracy"]["value"] is not None and out["pair_accuracy"]["value"] >= THRESHOLD["pair"]
        out["level"] = level(out["pair_accuracy"]["value"], ASSUMED["pair"])
        out["by_interval"] = by_interval(side(out["pair_accuracy"], THRESHOLD["pair"]))
        return out
    out |= {"catch": rate(end_state_units(mine, "failing")), "false_alarm": rate(end_state_units(mine, "passing")),
            "catch_ok_only": rate(end_state_units(mine, "failing", True)),
            "false_alarm_ok_only": rate(end_state_units(mine, "passing", True)),
            "catch_by_vendor": split(mine, "failing"), "false_alarm_by_vendor": split(mine, "passing")}
    catch, alarm = out["catch"]["value"], out["false_alarm"]["value"]
    out["passes"] = catch is not None and alarm is not None and catch >= THRESHOLD["catch"] and \
        alarm <= THRESHOLD["false_alarm"]
    out["level"] = level(catch, ASSUMED["catch"])
    out["by_interval"] = by_interval(side(out["catch"], THRESHOLD["catch"]),
                                     side(out["false_alarm"], THRESHOLD["false_alarm"], higher_passes=False))
    return out


def any_of_three(found, design):
    """The share of failing end states one of the top-tier reviewers called `fail` (an end state with a top-tier
    `limit` call is left out)."""
    by_state = {}
    for r in found:
        if r["design"] == design and r["member"] == "failing" and r["reviewer"] in TOP_TIER:
            by_state.setdefault((r["pair"], r["trials"][0]), []).append(r)
    units = [(calls[0]["task"], 1.0 if any(map(flagged, calls)) else 0.0) for calls in by_state.values()
             if len(calls) == len(TOP_TIER) and all(c["status"] != "limit" for c in calls)]
    return rate(units)


def readout(found, pairs, scope, not_a_result=False):
    require_no_fable(found)
    done = completed(found, pairs, scope)
    kept = [r for r in found if r["pair"] in done]
    cells = {}
    for r in kept:
        cells.setdefault(f"{r['reviewer']}/{r['design']}", []).append(r)
    order = [f"{name}/{design}" for name in REVIEWERS for design in REVIEWERS[name]["designs"]]
    return {"scope": scope, "banner": BANNER if not_a_result else None, "pairs_planned": len(pairs),
            "pairs_completed": len(done), "tasks_completed": len({r["task"] for r in kept}),
            "cells": {key: cell(cells[key]) for key in order if key in cells},
            "any_of_three_catch": {design: any_of_three(kept, design) for design in (S1, S2)},
            "usd": round(sum(r["usd"] for r in found), 4), "calls": len(found),
            "thresholds": THRESHOLD, "assumed_levels": ASSUMED}


def fmt(value):
    if value is None:
        return "-"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def rate_text(found):
    interval = found["interval"]
    return f"{fmt(found['value'])} [{fmt(interval[0])}, {fmt(interval[1])}] n={found['n']}" if interval else "-"


def markdown(found):
    lines = [f"# TB reviewers P1 read-out: {found['scope']}", ""]
    lines += [f"**{found['banner']}**", ""] if found["banner"] else []
    lines += [f"Pairs completed {found['pairs_completed']} of {found['pairs_planned']} on {found['tasks_completed']} "
              f"tasks; {found['calls']} calls; priced USD {found['usd']:.4f}.", "",
              "| reviewer/design | catch | false alarm | pair accuracy | passes (point) | by interval | level | statuses | USD | "
              "tokens | wall s |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for key, c in found["cells"].items():
        catch = rate_text(c["catch"]) if "catch" in c else "-"
        alarm = rate_text(c["false_alarm"]) if "false_alarm" in c else "-"
        statuses = ", ".join(f"{k} {v}" for k, v in c["statuses"].items())
        lines.append(f"| {key} | {catch} | {alarm} | {rate_text(c['pair_accuracy'])} | {c['passes']} | {c['by_interval']} | "
                     f"{c['level']} | "
                     f"{statuses} | {c['usd']:.4f} | {c['tokens']} | {c['wall_sec']} |")
    lines += ["", "Caught by at least one top-tier reviewer: " + "; ".join(
        f"{design} {rate_text(value)}" for design, value in found["any_of_three_catch"].items()),
        f"Thresholds: catch >= {THRESHOLD['catch']} with false alarms <= {THRESHOLD['false_alarm']} (S1, S2); pair "
        f"accuracy >= {THRESHOLD['pair']} (S2-pair). The decision uses the point estimate; \"by interval\" says "
        "inconclusive when an interval includes its threshold.", ""]
    return "\n".join(lines)


def write(work, scope, frozen, not_a_result=False):
    found = readout(records(work, scope), frozen["smoke"] if scope == "smoke" else frozen["pairs"], scope,
                    not_a_result)
    out = Path(work) / "results"
    out.mkdir(parents=True, exist_ok=True)
    dump(out / f"{scope}-readout.json", found)
    (out / f"{scope}-readout.md").write_text(markdown(found))
    print(markdown(found))
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--scope", choices=("smoke", "part-a"), required=True)
    parser.add_argument("--frozen", type=Path, default=FROZEN)
    parser.add_argument("--not-a-result", action="store_true", help="the smoke's banner")
    args = parser.parse_args(argv)
    write(args.work, args.scope, load(args.frozen), args.not_a_result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
