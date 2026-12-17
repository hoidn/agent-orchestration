from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json

import pytest

from orchestrator.contracts.closed_program.program import (
    ClosedProgram,
    ClosedProgramInvalid,
    canonical_digest,
    program_digest,
    strip_provenance,
)
from orchestrator.workflow_lisp.closed.program import canonical_configuration, logical_asset_base_for_module
from orchestrator.contracts.closed_program.check import validate
from orchestrator.contracts.closed_program.names import canonical_callee_name_from_key
from tests.test_workflow_lisp_closed_program_check import (
    BOOL,
    INT,
    _boundary_tree,
    _command_result_tree,
    _effectful_call_tree,
    _halt,
    _lit,
    _name,
    _provider_prompt_fills,
    _provider_prompt_tree,
    _record,
    _run_ref_tree,
    _tree,
)
from orchestrator.workflow_lisp.command_boundaries import ExternalToolBinding
from orchestrator.workflow_lisp.workflows import PromptExtern, ProviderExtern


VALUE = {"kind": "primitive", "name": "Value"}
STRING = {"kind": "primitive", "name": "String"}


def test_provider_admission_does_not_walk_opaque_literal_content() -> None:
    from orchestrator.workflow_lisp.closed.artifact import _provider_templates

    data = {"k": "perform", "class": "provider", "provider": "pi"}
    tree = _tree(_halt(_lit(data, VALUE)), result=VALUE)
    program = ClosedProgram.from_artifact(json.dumps(tree))

    assert not program.sites
    assert _provider_templates(program) == []


def _closed(tree: dict) -> ClosedProgram:
    return ClosedProgram(
        tree=tree,
        sites=tuple(tuple(row) for row in tree["sites"]),
        digest=program_digest(tree),
    )


def _typed_call_tree() -> dict:
    tree, call = _effectful_call_tree(effectful=False)
    old_name = call["callee"]
    definition = tree["definitions"].pop(old_name)
    key = definition["key"]
    key[8]["params"] = [deepcopy(INT)]
    definition["key"] = key
    definition["params"] = [["argument", deepcopy(INT)]]
    callee = canonical_callee_name_from_key(key)
    tree["definitions"][callee] = definition
    call["callee"] = callee
    call["args"] = [_lit(1)]
    return tree


def _list_map_tree() -> dict:
    list_int = {"kind": "list", "item": deepcopy(INT)}
    tree = _tree(
        _halt(
            {
                "k": "list_map",
                "binder": "item",
                "source": _name("items"),
                "body": _name("item"),
                "type": deepcopy(list_int),
            }
        ),
        result=list_int,
    )
    tree["params"] = [["items", deepcopy(list_int)]]
    return tree


def _nested_record_tree() -> dict:
    nested = {
        "kind": "record",
        "name": "sample::Nested",
        "fields": [{"name": "count", "type": deepcopy(INT)}],
    }
    outer = {
        "kind": "record",
        "name": "sample::Outer",
        "fields": [{"name": "nested", "type": deepcopy(nested)}],
    }
    nested_value = {
        "k": "record",
        "type": deepcopy(nested),
        "fields": [["count", _lit(1)]],
    }
    value = {
        "k": "record",
        "type": deepcopy(outer),
        "fields": [["nested", nested_value]],
    }
    tree = _tree(_halt(value), result=outer)
    tree["types"] = {nested["name"]: nested, outer["name"]: outer}
    return tree


def _wref_extern_configuration_tree() -> tuple[dict, str, str, str]:
    producer_module = "cp/workflows/producer"
    asset_base = logical_asset_base_for_module(producer_module)
    configuration = canonical_configuration(
        {},
        origins={},
        externs={
            "reviewer": ProviderExtern(name="reviewer", provider_id="provider:review"),
            "asset-prompt": PromptExtern(
                name="asset-prompt", source_kind="asset_file", path="review.md"
            ),
            "input-prompt": PromptExtern(
                name="input-prompt", source_kind="input_file", path="input.md"
            ),
        },
        asset_base=asset_base,
    )
    configuration_digest = canonical_digest(configuration)
    workflow_key = [
        producer_module,
        "workflow",
        "nested",
        [],
        [],
        [],
        [],
        [],
        {"params": [], "result": deepcopy(INT)},
    ]
    reference = {
        "target": workflow_key,
        "externs": {
            "providers": [
                [name, deepcopy(row)]
                for name, row in configuration["providers"].items()
            ],
            "prompts": [
                [name, deepcopy(row)]
                for name, row in configuration["prompts"].items()
            ],
        },
    }
    producer_key = [
        producer_module,
        "workflow",
        "producer",
        [],
        [],
        [["nested", reference]],
        [],
        [],
        {"params": [], "result": deepcopy(INT)},
    ]
    producer_name = canonical_callee_name_from_key(producer_key)
    tree = _tree(_halt(_lit(0)))
    tree["configuration"]["imports"] = {configuration_digest: configuration}
    tree["definitions"] = {
        producer_name: {
            "key": producer_key,
            "params": [],
            "result": deepcopy(INT),
            "body": _halt(_lit(0)),
            "configuration": configuration_digest,
        }
    }
    return tree, configuration_digest, producer_name, asset_base


def test_digest_omits_ast_provenance_but_keeps_it_in_the_artifact() -> None:
    opaque = {"@": {"span": "semantic data"}, "k": "perform", "site": "literal"}
    tree = _tree(_halt(_lit(opaque, VALUE)), result=VALUE)
    tree["body"]["@"]= {"span": "/first/main.orc:1:1", "form": ["halt"]}
    tree["body"]["value"]["@"]= {"span": "/first/main.orc:1:2", "form": ["lit"]}
    validate(tree)

    moved = deepcopy(tree)
    moved["body"]["@"]["span"] = "/elsewhere/main.orc:8:2"
    moved["body"]["value"]["@"]["span"] = "/elsewhere/main.orc:8:3"

    assert program_digest(tree) == program_digest(moved)
    assert _closed(tree).artifact() != _closed(moved).artifact()
    assert strip_provenance(tree)["body"]["value"]["v"] == opaque
    assert "/first/main.orc" in _closed(tree).artifact()

    changed_data = deepcopy(tree)
    changed_data["body"]["value"]["v"]["@"]["span"] = "changed semantic data"
    assert program_digest(changed_data) != program_digest(tree)


def test_digest_strips_provenance_from_case_select_and_prefix_rows_only() -> None:
    selected = {
        "k": "select",
        "cond": _lit(True, BOOL),
        "then": {
            "prefix": [{"name": "picked", "value": _lit(1)}],
            "value": _lit({"@": {"semantic": True}}, VALUE),
        },
        "else": {"prefix": [], "value": _lit({"@": {"semantic": False}}, VALUE)},
    }
    select_tree = _tree(_halt(selected), result=VALUE)
    validate(select_tree)
    select_tree["body"]["@"] = {"span": "halt"}
    select_tree["body"]["value"]["@"] = {"span": "select"}
    select_tree["body"]["value"]["then"]["@"] = {"span": "then"}
    select_tree["body"]["value"]["then"]["prefix"][0]["@"] = {"span": "prefix"}
    select_before = program_digest(select_tree)
    stripped_select = strip_provenance(select_tree)

    assert program_digest(stripped_select) == select_before
    assert "@" not in stripped_select["body"]
    assert "@" not in stripped_select["body"]["value"]["then"]
    assert "@" not in stripped_select["body"]["value"]["then"]["prefix"][0]
    assert stripped_select["body"]["value"]["then"]["value"]["v"]["@"] == {
        "semantic": True
    }

    choice = {
        "kind": "union",
        "name": "sample::Choice",
        "variants": [
            {"name": "Some", "fields": [{"name": "value", "type": deepcopy(INT)}]},
            {"name": "None", "fields": []},
        ],
    }
    case = {
        "k": "case",
        "subject": {
            "k": "inject",
            "type": deepcopy(choice),
            "variant": "Some",
            "fields": [["value", _lit(3)]],
        },
        "arms": [
            {
                "variant": "Some",
                "bind": "some_case",
                "body": _halt({"k": "field", "base": _name("some_case"), "path": ["value"]}),
            },
            {"variant": "None", "bind": "none_case", "body": _halt(_lit(0))},
        ],
    }
    case_tree = _tree(case)
    case_tree["types"] = {choice["name"]: deepcopy(choice)}
    validate(case_tree)
    case_tree["body"]["@"] = {"span": "case"}
    case_tree["body"]["arms"][0]["@"] = {"span": "case-arm"}
    case_before = program_digest(case_tree)
    stripped_case = strip_provenance(case_tree)

    assert program_digest(stripped_case) == case_before
    assert "@" not in stripped_case["body"]
    assert "@" not in stripped_case["body"]["arms"][0]


def test_artifact_round_trip_checks_the_tree_and_rebuilds_sites() -> None:
    tree, _ = _command_result_tree()
    before = deepcopy(tree)
    program = _closed(tree)

    expected = json.dumps(
        tree,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ) + "\n"
    assert program.artifact() == expected

    readback = ClosedProgram.from_artifact(program.artifact())
    assert readback.tree == tree
    assert readback.sites == program.sites
    assert readback.digest == program.digest
    assert tree == before
    assert canonical_digest({"unicode": "áλ"}).startswith("sha256:")


def test_task5_boundary_fixtures_round_trip_through_artifact_readback() -> None:
    fills, document, output = _provider_prompt_fills()
    provider_tree, _provider = _provider_prompt_tree(
        "Read the document; write {title} with score {score} to {output}", fills
    )
    provider_tree["types"].update(
        {document["name"]: deepcopy(document), output["name"]: deepcopy(output)}
    )

    caller = _record("sample::Pair", [("x", INT), ("y", INT)])
    boundary_tree, _call = _boundary_tree(
        [("pair", caller)], [("pair__x", INT), ("pair__y", INT)], INT, INT
    )
    run_ref_tree, _effect, _config = _run_ref_tree()

    for tree in (provider_tree, run_ref_tree, boundary_tree):
        validate(tree)
        program = _closed(tree)
        readback = ClosedProgram.from_artifact(program.artifact())
        assert readback.tree == tree
        assert readback.sites == program.sites
        assert readback.digest == program.digest


def test_wref_extern_artifact_round_trip_matches_its_selected_producer_configuration() -> None:
    tree, configuration_digest, producer_name, asset_base = (
        _wref_extern_configuration_tree()
    )
    physical_sources = (
        "/checkout-a/cp/workflows/producer.orc",
        "/tmp/relocated/cp/workflows/producer.orc",
    )
    digests = []

    for physical_source in physical_sources:
        candidate = deepcopy(tree)
        candidate["body"]["@"] = {
            "span": f"{physical_source}:1:1",
            "form": ["halt"],
        }
        validate(candidate)
        program = _closed(candidate)
        readback = ClosedProgram.from_artifact(program.artifact())
        definition = readback.tree["definitions"][producer_name]
        selected = readback.tree["configuration"]["imports"][
            definition["configuration"]
        ]
        reference = definition["key"][5][0][1]

        assert definition["configuration"] == configuration_digest
        assert {
            name: row for name, row in reference["externs"]["providers"]
        } == selected["providers"]
        assert {name: row for name, row in reference["externs"]["prompts"]} == selected[
            "prompts"
        ]
        assert selected["providers"]["reviewer"] == {
            "provider_id": "provider:review"
        }
        assert selected["prompts"]["asset-prompt"] == {
            "source_kind": "asset_file",
            "path": "review.md",
            "asset_base": asset_base,
        }
        assert selected["prompts"]["input-prompt"] == {
            "source_kind": "input_file",
            "path": "input.md",
        }
        assert physical_source not in json.dumps(selected)
        digests.append(readback.digest)

    assert digests[0] == digests[1]


@pytest.mark.parametrize(
    ("surface", "category", "formal", "change", "rule"),
    [
        ("wref", "providers", "reviewer", "missing_provider_id", "definition_key"),
        ("wref", "providers", "reviewer", "extra_provider_key", "definition_key"),
        ("wref", "prompts", "asset-prompt", "missing_prompt_path", "definition_key"),
        ("wref", "prompts", "asset-prompt", "missing_asset_base", "definition_key"),
        ("wref", "prompts", "input-prompt", "input_has_asset_base", "definition_key"),
        ("wref", "prompts", "input-prompt", "extra_prompt_key", "definition_key"),
        ("wref", "prompts", "input-prompt", "invalid_prompt_source", "definition_key"),
        (
            "configuration",
            "providers",
            "reviewer",
            "missing_provider_id",
            "configuration_scope",
        ),
        (
            "configuration",
            "providers",
            "reviewer",
            "extra_provider_key",
            "configuration_scope",
        ),
        (
            "configuration",
            "prompts",
            "asset-prompt",
            "missing_prompt_path",
            "configuration_scope",
        ),
        (
            "configuration",
            "prompts",
            "asset-prompt",
            "missing_asset_base",
            "configuration_scope",
        ),
        (
            "configuration",
            "prompts",
            "input-prompt",
            "input_has_asset_base",
            "configuration_scope",
        ),
        (
            "configuration",
            "prompts",
            "input-prompt",
            "extra_prompt_key",
            "configuration_scope",
        ),
        (
            "configuration",
            "prompts",
            "input-prompt",
            "invalid_prompt_source",
            "configuration_scope",
        ),
    ],
    ids=[
        "wref-provider-missing-id",
        "wref-provider-extra-key",
        "wref-asset-prompt-missing-path",
        "wref-asset-prompt-missing-base",
        "wref-input-prompt-rejects-base",
        "wref-prompt-extra-key",
        "wref-prompt-invalid-source",
        "config-provider-missing-id",
        "config-provider-extra-key",
        "config-asset-prompt-missing-path",
        "config-asset-prompt-missing-base",
        "config-input-prompt-rejects-base",
        "config-prompt-extra-key",
        "config-prompt-invalid-source",
    ],
)
def test_readback_rejects_malformed_wref_and_configuration_extern_rows(
    surface, category, formal, change, rule
) -> None:
    tree, configuration_digest, producer_name, _asset_base = (
        _wref_extern_configuration_tree()
    )
    validate(tree)
    if surface == "wref":
        producer_key = tree["definitions"][producer_name]["key"]
        reference = producer_key[5][0][1]
        row = next(row for name, row in reference["externs"][category] if name == formal)
    else:
        selected = tree["configuration"]["imports"][configuration_digest]
        row = selected[category][formal]

    if change == "missing_provider_id":
        row.pop("provider_id")
    elif change == "extra_provider_key":
        row["alias"] = "unexpected"
    elif change == "missing_prompt_path":
        row.pop("path")
    elif change == "missing_asset_base":
        row.pop("asset_base")
    elif change == "input_has_asset_base":
        row["asset_base"] = "pkg/workflows"
    elif change == "extra_prompt_key":
        row["template"] = "unexpected"
    else:
        assert change == "invalid_prompt_source"
        row["source_kind"] = "remote_file"

    if surface == "wref":
        definition = tree["definitions"].pop(producer_name)
        producer_name = canonical_callee_name_from_key(definition["key"])
        tree["definitions"][producer_name] = definition
    else:
        imports = tree["configuration"]["imports"]
        selected = imports.pop(configuration_digest)
        configuration_digest = canonical_digest(selected)
        imports[configuration_digest] = selected
        tree["definitions"][producer_name]["configuration"] = configuration_digest

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(_closed(tree).artifact())

    assert (excinfo.value.code, excinfo.value.rule) == ("closed_program_invalid", rule)


def test_artifact_round_trips_unequal_producer_scopes_and_deduplicates_equal_rows() -> None:
    _command_tree, command = _command_result_tree()
    binding = ExternalToolBinding(
        name="fetch",
        stable_command=tuple(command["command"]),
        closure=("probe.py",),
    )
    first = canonical_configuration(
        {"fetch": binding, "unused": ExternalToolBinding(
            name="unused", stable_command=("python", "unused.py"), closure=("unused.py",)
        )},
        origins={"fetch": "workspace", "unused": "workspace"},
        externs={
            "providers.review": ProviderExtern(name="providers.review", provider_id="provider-a"),
            "prompts.review": PromptExtern(
                name="prompts.review", source_kind="asset_file", path="review.md"
            ),
        },
        asset_base=logical_asset_base_for_module("cp/producer"),
    )
    unequal = canonical_configuration(
        {
            "fetch": replace(binding, stable_command=("python", "other-fetch.py")),
            "unused": ExternalToolBinding(
                name="unused", stable_command=("python", "unused.py"), closure=("unused.py",)
            ),
        },
        origins={"fetch": "workspace", "unused": "workspace"},
        externs={
            "providers.review": ProviderExtern(name="providers.review", provider_id="provider-b"),
            "prompts.review": PromptExtern(
                name="prompts.review", source_kind="asset_file", path="other-review.md"
            ),
        },
        asset_base=logical_asset_base_for_module("cp/other_producer"),
    )
    first_digest = canonical_digest(first)
    unequal_digest = canonical_digest(unequal)
    imports = {canonical_digest(config): config for config in (first, first, unequal)}
    assert len(imports) == 2

    tree, _call = _effectful_call_tree()
    tree["configuration"]["commands"] = {}
    tree["configuration"]["imports"] = imports
    worker = next(iter(tree["definitions"].values()))
    worker["configuration"] = first_digest
    validate(tree)
    artifact = _closed(tree).artifact()
    readback = ClosedProgram.from_artifact(artifact)

    assert readback.tree["configuration"]["imports"] == imports
    assert readback.digest == program_digest(tree)

    wrong_scope = deepcopy(tree)
    wrong_scope["definitions"][next(iter(wrong_scope["definitions"]))]["configuration"] = (
        unequal_digest
    )
    with pytest.raises(ClosedProgramInvalid) as scope_error:
        ClosedProgram.from_artifact(_closed(wrong_scope).artifact())
    assert scope_error.value.rule == "configuration_scope"

    changed_key_row = deepcopy(tree)
    changed_key_row["configuration"]["imports"][first_digest]["providers"][
        "providers.unused"
    ] = {"provider_id": "tampered-without-rekeying"}
    with pytest.raises(ClosedProgramInvalid) as key_error:
        ClosedProgram.from_artifact(json.dumps(changed_key_row))
    assert key_error.value.rule == "configuration_scope"

    changed_unused = deepcopy(first)
    changed_unused["commands"]["unused"]["stable_command"] = ["python", "changed-unused.py"]
    changed_digest = canonical_digest(changed_unused)
    assert changed_digest != first_digest
    changed_tree = deepcopy(tree)
    changed_tree["configuration"]["imports"].pop(first_digest)
    changed_tree["configuration"]["imports"][changed_digest] = changed_unused
    changed_tree["definitions"][next(iter(changed_tree["definitions"]))]["configuration"] = (
        changed_digest
    )
    validate(changed_tree)
    changed_readback = ClosedProgram.from_artifact(_closed(changed_tree).artifact())
    assert changed_readback.digest != readback.digest


def test_readback_refuses_invalid_operator_payload_before_digesting() -> None:
    tree = _tree(
        _halt(
            {
                "k": "op",
                "payload": {
                    "pure_expr_schema_version": 2,
                    "result_type": deepcopy(INT),
                    "bindings": {
                        "a0": {"type": deepcopy(INT)},
                        "a1": {"type": deepcopy(INT)},
                    },
                    "expr": {
                        "kind": "op",
                        "operator": "+",
                        "args": [
                            {"kind": "binding", "name": "a0"},
                            {"kind": "binding", "name": "a1"},
                        ],
                    },
                },
                "args": [_lit(1), _lit(2)],
            }
        )
    )
    validate(tree)
    tree["body"]["value"]["payload"]["result_type"] = deepcopy(STRING)

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(json.dumps(tree))

    assert (excinfo.value.code, excinfo.value.rule) == (
        "closed_program_invalid",
        "payload_invalid",
    )


@pytest.mark.parametrize(
    ("field", "value", "rule"),
    [
        ("schema", "workflow-lisp/closed-program/0", "representation"),
        ("representation", "other/1", "representation"),
        ("sites", [], "sites"),
    ],
)
def test_readback_refuses_schema_representation_and_site_table_changes(field, value, rule) -> None:
    tree, _ = _command_result_tree()
    tree[field] = value

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(json.dumps(tree))

    assert (excinfo.value.code, excinfo.value.rule) == ("closed_program_invalid", rule)


@pytest.mark.parametrize("target", ["2.35", "2.36"])
def test_readback_accepts_registered_evaluated_source_targets(target) -> None:
    tree, _ = _command_result_tree()
    tree["target"] = target

    readback = ClosedProgram.from_artifact(json.dumps(tree))

    assert readback.tree["target"] == target


@pytest.mark.parametrize(
    "target",
    [
        pytest.param("2.34", id="known-flat-target"),
        pytest.param("99.99", id="unknown-string"),
        pytest.param(236, id="integer"),
        pytest.param(None, id="null"),
        pytest.param([], id="array"),
        pytest.param({}, id="object"),
    ],
)
def test_readback_refuses_old_unknown_and_malformed_targets(target) -> None:
    tree, _ = _command_result_tree()
    tree["target"] = target

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(json.dumps(tree))

    assert (excinfo.value.code, excinfo.value.rule) == (
        "closed_program_invalid",
        "program_target",
    )


def test_readback_rejects_duplicate_json_keys() -> None:
    tree, _ = _command_result_tree()
    text = json.dumps(tree, separators=(",", ":"))
    text = text.replace('"target":"2.35"', '"target":"2.34","target":"2.35"')

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(text)

    assert excinfo.value.code == "closed_program_invalid"


def test_readback_rejects_duplicate_keys_inside_opaque_literal_data() -> None:
    tree = _tree(_halt(_lit({"key": 1}, VALUE)), result=VALUE)
    text = json.dumps(tree)
    tampered = text.replace('"v": {"key": 1}', '"v": {"key": 1, "key": 2}')
    assert tampered != text

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(tampered)

    assert excinfo.value.code == "closed_program_invalid"


def test_readback_refuses_unencodable_unicode_instead_of_leaking_encode_errors() -> None:
    tree = _tree(_halt(_lit("\ud800", VALUE)), result=VALUE)

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(json.dumps(tree))

    assert excinfo.value.code == "closed_program_invalid"


@pytest.mark.parametrize(
    ("builder", "mutation", "rule"),
    [
        (
            lambda: _command_result_tree()[0],
            lambda tree: tree["body"]["value"].__setitem__("result", deepcopy(STRING)),
            "effect_result",
        ),
        (
            lambda: _tree(_halt(_lit(1))),
            lambda tree: tree.__setitem__("result", deepcopy(STRING)),
            "entry_result",
        ),
        (
            _list_map_tree,
            lambda tree: tree["body"]["value"]["type"].__setitem__(
                "item", deepcopy(STRING)
            ),
            "type_mismatch",
        ),
        (
            _nested_record_tree,
            lambda tree: tree["body"]["value"]["fields"][0][1]["fields"][0].__setitem__(
                1, _lit("wrong type", STRING)
            ),
            "type_mismatch",
        ),
        (
            _typed_call_tree,
            lambda tree: tree["body"]["value"].__setitem__("type", deepcopy(STRING)),
            "call_signature",
        ),
        (
            _typed_call_tree,
            lambda tree: tree["body"]["value"]["args"].__setitem__(
                0, _lit("wrong type", STRING)
            ),
            "call_signature",
        ),
    ],
)
def test_readback_rejects_non_operator_type_tampering(builder, mutation, rule) -> None:
    tree = builder()
    validate(tree)
    mutation(tree)
    artifact = _closed(tree).artifact()

    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(artifact)

    assert (excinfo.value.code, excinfo.value.rule) == ("closed_program_invalid", rule)


@pytest.mark.parametrize("tamper", ["forwarded-input", "direct-pair"])
def test_source_free_readback_rejects_forged_command_capture_routes(tmp_path, tamper):
    from orchestrator.workflow_lisp.closed.build import Builder, build_closed_program
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    from tests.test_workflow_lisp_closed_command_transport import _command, _commands, _compile

    declaration = '(defproc helper ((flag Bool)) -> Int '
    declaration += _command('"${inputs.x}"') + ')'
    closed = build_closed_program(_compile(tmp_path, '(helper other)',
        params='(x Bool) (other Bool)', declarations=declaration))
    assert ClosedProgram.from_artifact(closed.artifact()).tree == closed.tree
    tree = deepcopy(closed.tree)
    (command,) = _commands(tree)
    assert command['class'] == 'command'
    (call,) = [node for node in _ast_nodes(tree['body']) if node.get('k') == 'call']
    assert call['args'][0] != call['args'][1]
    if tamper == 'forwarded-input':
        call['args'][0] = deepcopy(call['args'][1])
        rule = 'command_transport'
    else:
        # A checked relation gate on actual endpoints; this same-type source
        # call does not need to emit a boundary of its own.
        native = tree['definitions'][call['callee']]
        call['boundary'] = Builder._boundary_relation(native['params'], native['params'],
            call['type'], native['result'], direct_capture_count=1)
        control = ClosedProgram(tree=tree, sites=closed.sites, digest=program_digest(tree))
        assert ClosedProgram.from_artifact(control.artifact()).tree == tree
        capture_pair = next(pair for pair in call['boundary']['direct'] if pair[1] == 0)
        assert capture_pair == [0, 0]
        capture_pair[0] = 1
        rule = 'call_boundary'
    altered = ClosedProgram(tree=tree, sites=closed.sites, digest=program_digest(tree))
    with pytest.raises(ClosedProgramInvalid, match=rule):
        ClosedProgram.from_artifact(altered.artifact())


def test_source_free_readback_rejects_command_index_without_its_loop_body(tmp_path):
    from orchestrator.workflow_lisp.closed.build import build_closed_program
    from orchestrator.contracts.closed_program.sites import _ast_nodes
    from tests.test_workflow_lisp_closed_command_transport import _command, _commands, _compile

    source = '(loop/recur :max 1 :state 0 :on-exhausted 0 (fn (state) '
    source += '(let* ((result ' + _command('"${loop.index}"') + ')) (done result))))'
    closed = build_closed_program(_compile(tmp_path, source))
    tree = deepcopy(closed.tree)
    (command,) = _commands(tree)
    (loop,) = [node for node in _ast_nodes(tree['body']) if node.get('k') == 'loop']
    assert command['argv_transport'][0]['parts'][0]['value']['n'] == loop['index']
    del loop['index']
    altered = ClosedProgram(tree=tree, sites=closed.sites, digest=program_digest(tree))
    with pytest.raises(ClosedProgramInvalid, match='command_index'):
        ClosedProgram.from_artifact(altered.artifact())


def _projected_k6_negative_target(tree):
    old_name = None
    definition = None
    for name, item in tree["definitions"].items():
        if item["key"][2] == "extract":
            old_name, definition = name, item
            break
    assert old_name is not None and definition is not None

    key = definition["key"]
    label_row, tag_row = _projected_k6_projection_rows(key)
    assert len(key[8]["params"]) == 2
    assert key[8]["params"][0] == key[8]["params"][1]
    assert label_row[0][2] == 0
    assert label_row[1] == STRING
    assert label_row[2] == _lit("before", STRING)
    assert tag_row[2]["v"] == "YES"
    assert "shared" not in label_row[0][3]
    return old_name, definition, key, label_row


def _refresh_projected_k6_negative_name_and_sites(tree, old_name, definition):
    from orchestrator.contracts.closed_program.sites import assign_sites
    from tests.test_workflow_lisp_closed_program_build import _walk_dataclasses

    key = definition["key"]
    key[6].sort(
        key=lambda row: (0, row[0])
        if isinstance(row[0], str)
        else (1, row[0][2], row[0][1], tuple(row[0][3]["path"]))
    )
    new_name = canonical_callee_name_from_key(key)
    assert new_name != old_name
    tree["definitions"].pop(old_name)
    tree["definitions"][new_name] = definition

    for node in _walk_dataclasses(tree):
        if (
            isinstance(node, dict)
            and node.get("k") == "call"
            and node.get("callee") == old_name
        ):
            node["callee"] = new_name
    tree["sites"] = [list(row) for row in assign_sites(tree)]


@pytest.mark.parametrize(
    ("mutation", "diagnostic_term"),
    [
        ("boolean_index", "residual"),
        ("out_of_range_index", "root"),
        ("formal_position_mismatch", "formal"),
        ("duplicate_path_different_shared", "duplicate"),
        ("whole_projection_overlap", "bound"),
        ("projected_descriptor_type", "type"),
        ("projected_literal_type", "literal"),
    ],
)
def test_projected_k6_rejects_invalid_rows_after_valid_round_trip(
    tmp_path, mutation: str, diagnostic_term: str
) -> None:
    from tests.workflow_lisp_closed_program_helpers import build

    program = _projected_k6_negative_program(tmp_path)
    baseline = ClosedProgram.from_artifact(_closed(program.tree).artifact())
    assert baseline.tree == program.tree
    tree = deepcopy(baseline.tree)
    old_name, definition, key, label_row = _projected_k6_negative_target(tree)

    if mutation == "boolean_index":
        label_row[0][2] = True
    elif mutation == "out_of_range_index":
        label_row[0][2] = len(key[8]["params"])
    elif mutation == "formal_position_mismatch":
        label_row[0][2] = 1
    elif mutation == "duplicate_path_different_shared":
        duplicate = deepcopy(label_row)
        duplicate[0][3]["shared"] = [deepcopy(label_row[1])]
        key[6].append(duplicate)
    elif mutation == "whole_projection_overlap":
        choice_type = deepcopy(key[8]["params"][0])
        key[6].append(
            [
                "value",
                choice_type,
                {
                    "k": "inject",
                    "type": deepcopy(choice_type),
                    "variant": "YES",
                    "fields": [
                        ["n", _lit(2)],
                        ["label", _lit("complete", STRING)],
                    ],
                },
            ]
        )
    elif mutation == "projected_descriptor_type":
        label_row[1] = deepcopy(INT)
    elif mutation == "projected_literal_type":
        label_row[2]["v"] = 7
    else:
        raise AssertionError(f"unknown projected K6 mutation: {mutation}")

    _refresh_projected_k6_negative_name_and_sites(tree, old_name, definition)
    with pytest.raises(ClosedProgramInvalid) as excinfo:
        ClosedProgram.from_artifact(_closed(tree).artifact())

    assert (excinfo.value.code, excinfo.value.rule) == (
        "closed_program_invalid",
        "definition_key",
    )
    assert diagnostic_term in str(excinfo.value).lower()


def _projected_k6_negative_program(tmp_path):
    from tests.workflow_lisp_closed_program_helpers import build

    source = '''(workflow-lisp (:language "0.1") (:target-dsl "TARGET")
      (defmodule cp/projected_k6_negative)
      (export run)
      (defunion Choice (YES (n Int) (label String))
                       (NO (n Int) (label String)))
      (defproc extract
        :forall (ChoiceT)
        ((value ChoiceT) (other ChoiceT))
        :where ((ChoiceT is-union)
                (ChoiceT has-shared-union-field n Int)
                (ChoiceT has-shared-union-field label String))
        -> Int
        (command-result fetch
          :argv ("python" "probe.py" value.label other.n)
          :returns Int))
      (defworkflow run ((runtime Choice)) -> Int
        (let* ((saved (variant Choice YES :n 1 :label "before")))
          (extract saved runtime))))'''
    return build(tmp_path, source)


@pytest.mark.parametrize('lane', ['K4', 'K5', 'PRef.bound'])
def test_projected_selector_cannot_enter_reference_binding_rows(lane):
    from tests.test_workflow_lisp_closed_program_check import _captured_reference_tree

    tree, key = _captured_reference_tree()
    assert ClosedProgram.from_artifact(_closed(tree).artifact()).tree == tree
    old_name = canonical_callee_name_from_key(key)
    definition = tree['definitions'][old_name]
    selector = ['projection', 'captured', 0, {'path': ['n']}]
    if lane == 'K4':
        key[4][0][0] = selector
    elif lane == 'K5':
        key[5] = [[selector, {'target': deepcopy(key[4][0][1]['target']), 'externs': {}}]]
    else:
        key[4][0][1]['bound'][0][0] = selector
    _refresh_projected_k6_negative_name_and_sites(tree, old_name, definition)
    with pytest.raises(ClosedProgramInvalid) as error:
        ClosedProgram.from_artifact(_closed(tree).artifact())
    assert error.value.rule == 'definition_key'
    assert 'formal' in str(error.value)


@pytest.mark.parametrize('mutation', ['empty_path', 'invalid_shared', 'redundant_shared', 'uniform_without_tag'])
def test_projected_path_and_shared_relation_require_checked_types(tmp_path, mutation):
    program = _projected_k6_negative_program(tmp_path)
    tree = ClosedProgram.from_artifact(program.artifact()).tree
    old_name, definition, key, label = _projected_k6_negative_target(tree)
    if mutation == 'empty_path':
        label[0][3]['path'] = []
    elif mutation == 'invalid_shared':
        label[0][3]['shared'] = [True]
    elif mutation == 'redundant_shared':
        label[0][3]['shared'] = [deepcopy(STRING)]
    else:
        key[6] = [row for row in key[6] if row[0][3]['path'] != ['variant']]
    _refresh_projected_k6_negative_name_and_sites(tree, old_name, definition)
    artifact = _closed(tree).artifact()
    if mutation == 'uniform_without_tag':
        assert ClosedProgram.from_artifact(artifact).tree == tree
    else:
        with pytest.raises(ClosedProgramInvalid) as error:
            ClosedProgram.from_artifact(artifact)
        assert error.value.rule == 'definition_key'


def test_projected_nonuniform_payload_requires_its_same_root_tag(tmp_path):
    from tests.workflow_lisp_closed_program_helpers import build

    source = '''(workflow-lisp (:language "0.1") (:target-dsl "TARGET")
      (defmodule cp/projected_k6_tag) (export run)
      (defunion Choice (YES (n Int)) (NO (text String)))
      (defproc extract ((value Choice)) -> Int
        (match value
          ((YES payload) (command-result fetch :argv ("python" "probe.py" payload.n) :returns Int))
          ((NO payload) 0)))
      (defworkflow run () -> Int
        (let* ((saved (variant Choice YES :n 1))) (extract saved))))'''
    program = build(tmp_path, source)
    tree = ClosedProgram.from_artifact(program.artifact()).tree
    (old_name, definition), = tree['definitions'].items()
    key = definition['key']
    assert {tuple(row[0][3]['path']) for row in key[6]} == {('n',), ('variant',)}
    key[6] = [row for row in key[6] if row[0][3]['path'] != ['variant']]
    _refresh_projected_k6_negative_name_and_sites(tree, old_name, definition)
    with pytest.raises(ClosedProgramInvalid) as error:
        ClosedProgram.from_artifact(_closed(tree).artifact())
    assert error.value.rule == 'definition_key'
    assert 'variant' in str(error.value)


def _projected_k6_projection_rows(key):
    label_row = None
    tag_row = None
    for row in key[6]:
        selector = row[0]
        if isinstance(selector, list) and selector[:2] == ["projection", "value"]:
            if selector[3].get("path") == ["label"]:
                label_row = row
            elif selector[3].get("path") == ["variant"]:
                tag_row = row
    assert label_row is not None and tag_row is not None
    return label_row, tag_row
