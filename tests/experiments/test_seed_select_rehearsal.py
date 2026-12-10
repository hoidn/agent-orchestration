from experiments.seed_select import rehearsal


def test_a_repeated_rehearsal_must_preserve_the_two_original_starts():
    facts = {"direct_luna": (False, 1), "check_repair_luna": (True, 2)}
    cells = [{"cell": f"s1/task/{program}/0", "passed": passed, "status": "observed",
              "calls_by_cli": {"codex": calls}, "tokens": 42, "usd": 0.02}
             for program, (passed, calls) in facts.items()]
    rows = [{"cell": cell["cell"], "event": "start"} for cell in cells]
    assert rehearsal.verdict(cells, rows)
    assert not rehearsal.verdict(cells, rows + [rows[0]])
    assert not rehearsal.verdict(cells[:1], rows)
    assert not rehearsal.verdict([cells[0], cells[1] | {"passed": False}], rows)
