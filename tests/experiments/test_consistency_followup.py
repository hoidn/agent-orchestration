from copy import deepcopy

import pytest

from experiments.consistency_decisions.followup import decide


RULE_PATH = "docs/rule.md"
GUIDE_PATH = "README.md"
RULE_QUOTE = "Every run requires a current receipt."
GUIDE_QUOTE = "Follow the current receipt before acting."


def _packet(head="a" * 40, rule=RULE_QUOTE, guide=GUIDE_QUOTE):
    return {"head": head, "sources": {RULE_PATH: rule, GUIDE_PATH: guide}}


def _answer(
    action="REVIEW",
    *,
    key="receipt-route",
    rule_path=RULE_PATH,
    rule_quote=RULE_QUOTE,
    guide_path=GUIDE_PATH,
    guide_quote=GUIDE_QUOTE,
    reason="Should the guide name the current receipt?",
):
    return {
        "action": action,
        "key": key,
        "rule_path": rule_path,
        "rule_quote": rule_quote,
        "guide_path": guide_path,
        "guide_quote": guide_quote,
        "reason": reason,
    }


def test_new_review_records_evidence_and_keeps_draft_separate():
    packet = _packet()
    answer = _answer()
    packet_before, answer_before = deepcopy(packet), deepcopy(answer)

    result = decide({}, packet, answer)

    assert result["action"] == "REVIEW"
    assert set(result) == {"open", "action", "detail", "draft"}
    issue = result["open"]["receipt-route"]
    assert issue["reviewed"] is True
    assert issue["head"] == packet["head"]
    assert "draft" not in issue
    assert all(
        part in result["draft"]
        for part in (packet["head"], answer["reason"], RULE_PATH, GUIDE_PATH)
    )
    assert packet == packet_before
    assert answer == answer_before


def test_duplicate_review_ignores_reason_and_retains_open_evidence():
    first = decide({}, _packet(), _answer())
    prior = first["open"]
    prior_before = deepcopy(prior)
    result = decide(
        prior,
        _packet("b" * 40),
        _answer(
            rule_quote="current receipt",
            guide_quote="current receipt",
            reason="Could this be reviewed after the next release?",
        ),
    )

    assert result["action"] == "PENDING"
    assert result["draft"] == ""
    assert result["open"]["receipt-route"]["rule_quote"] == RULE_QUOTE
    assert result["open"]["receipt-route"]["head"] == "b" * 40
    assert prior == prior_before


def test_wait_preserves_review_evidence_and_first_wait_can_be_reviewed():
    prior = decide({}, _packet(), _answer())["open"]
    waiting = decide(
        prior,
        _packet("b" * 40),
        _answer("WAIT", rule_path="", rule_quote="", guide_path="", guide_quote=""),
    )
    assert waiting["action"] == "WAIT"
    assert waiting["open"]["receipt-route"] == prior["receipt-route"]

    queued = decide({}, _packet(), _answer("WAIT", rule_quote="", guide_quote=""))
    promoted = decide(queued["open"], _packet(), _answer())
    assert queued["action"] == "WAIT"
    assert promoted["action"] == "REVIEW"
    assert promoted["open"]["receipt-route"]["reviewed"] is True


def test_quiet_preserves_every_issue_and_accepts_empty_key():
    first = decide({}, _packet(), _answer())["open"]
    prior = {**first, "other-route": {**first["receipt-route"], "key": "other-route"}}

    result = decide(
        prior,
        _packet("b" * 40),
        _answer(
            "QUIET", key="", rule_path="", rule_quote="", guide_path="", guide_quote=""
        ),
    )

    assert result["action"] == "QUIET"
    assert result["draft"] == ""
    assert result["open"] == prior


def test_close_requires_changed_evidence_and_only_removes_named_issue():
    first = decide({}, _packet(), _answer())["open"]
    other = {**first, "other-route": {**first["receipt-route"], "key": "other-route"}}
    close_answer = _answer(
        "CLOSED",
        rule_quote="The receipt was retired.",
        guide_quote="Use the replacement receipt.",
    )
    changed_packet = _packet(
        "b" * 40, "The receipt was retired.", "Use the replacement receipt."
    )

    result = decide(other, changed_packet, close_answer)

    assert result["action"] == "CLOSED"
    assert set(result["open"]) == {"other-route"}


def test_close_rejects_unchanged_or_still_supported_evidence():
    prior = decide({}, _packet(), _answer())["open"]
    unchanged = decide(prior, _packet("b" * 40), _answer("CLOSED"))
    still_supported = decide(
        prior,
        _packet(
            "b" * 40,
            RULE_QUOTE + "\nA new sentence.",
            GUIDE_QUOTE + "\nAnother sentence.",
        ),
        _answer(
            "CLOSED", rule_quote="A new sentence.", guide_quote="Another sentence."
        ),
    )

    assert unchanged["action"] == "INCOMPLETE"
    assert unchanged["open"] == prior
    assert still_supported["action"] == "INCOMPLETE"
    assert still_supported["open"] == prior


def test_wait_with_a_source_pair_can_close_on_fresh_changed_evidence():
    waiting = decide({}, _packet(), _answer("WAIT"))["open"]
    closure = _answer(
        "CLOSED",
        rule_quote="Receipt requirement retired.",
        guide_quote="Use the new receipt route.",
    )
    changed = _packet(
        "b" * 40, "Receipt requirement retired.", "Use the new receipt route."
    )

    result = decide(waiting, changed, closure)

    assert result["action"] == "CLOSED"
    assert result["open"] == {}


def test_collisions_bad_citations_and_malformed_answers_fail_closed():
    prior = decide({}, _packet(), _answer())["open"]
    collision = decide(prior, _packet(), _answer(rule_path="other/rule.md"))
    bad_quote = decide({}, _packet(), _answer(rule_quote="not an exact passage"))
    malformed = decide(prior, _packet(), {**_answer(), "extra": "field"})

    for result in (collision, bad_quote, malformed):
        assert result["action"] == "INCOMPLETE"
        assert result["draft"] == ""
    assert collision["open"] == prior
    assert malformed["open"] == prior
    assert bad_quote["open"] == {}


def test_wait_rejects_partial_and_escaping_source_pairs():
    partial = decide({}, _packet(), _answer("WAIT", guide_path="", guide_quote=""))
    escaping = decide(
        {}, _packet(), _answer("WAIT", rule_path="../rule.md", rule_quote="x")
    )

    assert partial["action"] == "INCOMPLETE"
    assert escaping["action"] == "INCOMPLETE"
    assert partial["open"] == escaping["open"] == {}


@pytest.mark.parametrize("known_pair", [False, True])
def test_unreviewed_wait_closes_directly_with_current_quotes(known_pair):
    waiting = _answer("WAIT", rule_quote="", guide_quote="")
    if not known_pair:
        waiting.update(rule_path="", guide_path="")
    prior = decide({}, _packet(), waiting)["open"]

    result = decide(prior, _packet("b" * 40), _answer("CLOSED"))

    assert result["action"] == "CLOSED"
    assert result["draft"] == ""
    assert result["open"] == {}
    assert prior["receipt-route"]["reviewed"] is False


@pytest.mark.parametrize("known_pair", [False, True])
def test_wait_closure_still_requires_fresh_revision_and_exact_quotes(known_pair):
    waiting = _answer("WAIT", rule_quote="", guide_quote="")
    if not known_pair:
        waiting.update(rule_path="", guide_path="")
    prior = decide({}, _packet(), waiting)["open"]
    attempts = [
        (_packet(), _answer("CLOSED")),
        (_packet("b" * 40), _answer("CLOSED", rule_quote="not present")),
        (_packet("b" * 40), _answer("CLOSED", guide_quote="")),
    ]
    for packet, answer in attempts:
        result = decide(prior, packet, answer)
        assert result["action"] == "INCOMPLETE"
        assert result["open"] == prior


def test_wait_closure_cannot_change_a_known_source_pair():
    prior = decide({}, _packet(), _answer("WAIT", rule_quote="", guide_quote=""))["open"]
    packet = _packet("b" * 40)
    packet["sources"]["other/rule.md"] = RULE_QUOTE

    result = decide(prior, packet, _answer("CLOSED", rule_path="other/rule.md"))

    assert result["action"] == "INCOMPLETE"
    assert result["open"] == prior


@pytest.mark.parametrize("action", ["REVIEW", "CLOSED"])
@pytest.mark.parametrize("separator", ["\n", "\n\n", "\n \n\t\n"])
def test_preceding_qualifier_changes_context_even_when_original_quotes_survive(action, separator):
    prior = decide({}, _packet(), _answer())["open"]
    before = deepcopy(prior)
    packet = _packet("b" * 40, "For production runs only:" + separator + RULE_QUOTE)

    result = decide(prior, packet, _answer(action))

    assert result["action"] == action
    assert bool(result["draft"]) is (action == "REVIEW")
    assert prior == before
    if action == "REVIEW":
        assert result["open"]["receipt-route"]["context"] != prior["receipt-route"]["context"]
    else:
        assert result["open"] == {}


def test_remote_changes_keep_original_local_context_pending():
    packet = _packet("b" * 40, "Unrelated addition.\n\nSame scope.\n\n" + RULE_QUOTE)
    original = _packet(rule="Heading.\n\nSame scope.\n\n" + RULE_QUOTE)
    prior = decide({}, original, _answer())["open"]

    result = decide(prior, packet, _answer(rule_quote="current receipt"))

    assert result["action"] == "PENDING"
    assert result["draft"] == ""
    assert result["open"]["receipt-route"]["rule_quote"] == RULE_QUOTE


@pytest.mark.parametrize("action, expected", [("REVIEW", "PENDING"), ("CLOSED", "INCOMPLETE")])
def test_legacy_records_without_context_conservatively_retain_exact_quotes(action, expected):
    prior = decide({}, _packet(), _answer())["open"]
    del prior["receipt-route"]["context"]
    packet = _packet("b" * 40, "For production runs only:\n" + RULE_QUOTE)

    result = decide(prior, packet, _answer(action))

    assert result["action"] == expected
    assert "receipt-route" in result["open"]
    assert result["draft"] == ""


@pytest.mark.parametrize("action", ["REVIEW", "CLOSED"])
def test_changed_qualifier_in_preceding_multiline_paragraph_reopens_evidence(action):
    original = "For every run.\nThe following receipt rule applies.\n\n" + RULE_QUOTE
    revised = "For production only.\nThe following receipt rule applies.\n\n" + RULE_QUOTE
    prior = decide({}, _packet(rule=original), _answer())["open"]

    result = decide(prior, _packet("b" * 40, rule=revised), _answer(action))

    assert result["action"] == action
