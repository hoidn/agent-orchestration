from copy import deepcopy
import json

import pytest

from orchestrator.contracts.closed_program.program import ClosedProgram, ClosedProgramInvalid
from orchestrator.contracts.closed_program.node_walk import _ast_nodes
from tests.workflow_lisp_closed_program_helpers import build


def source(body, declarations=""):
    return f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
      (defmodule observer) (export run)
      (defrecord Observed (value String) (reviews List[String]))
      (defprompt write-guide (:fills) -> String "Write.")
      (defprompt consistency-check (:fills) -> String "Review.")
      {declarations}
      (defworkflow run () -> Observed
        (let* ((monitor (agent provider))
               (observed {body}))
          (record Observed :value observed.value :reviews observed.reviews))))'''


SHORT = '(with-observer (monitor :every "5m" :max 4) (consistency-check) (writer (write-guide)))'
LONG = '''(parallel ((work (writer (write-guide)))
    (reviews (watch (ctx work) :every "5m" :max 4 (monitor (consistency-check) :context ctx))))
    (record Observed :value work :reviews reviews))'''


def groups(program):
    return [node for body in (program.tree['body'], *(row['body'] for row in program.tree['definitions'].values()))
            for node in _ast_nodes(body) if node['k'] == 'par-group']


def test_observer_expansion(tmp_path):
    signatures = []
    for index, body in enumerate((SHORT, LONG, LONG.replace('(monitor (consistency-check) :context ctx)',
            '(provider-result monitor :prompt (consistency-check) :context ctx)'))):
        program = build(tmp_path / str(index), source(body), providers={"provider": "probe-provider", "writer": "writer-provider"})
        loaded = ClosedProgram.from_artifact(program.artifact())
        group, = groups(loaded)
        assert group['version'] == 1
        assert group['watch']['source'] == group['source']['name']
        assert (group['watch']['every_ms'], group['watch']['max']) == (300000, 4)
        turn, = [node for node in _ast_nodes(group['watch']['body']) if node.get('class') == 'agent_turn']
        assert turn['observation'] == {'source': group['source']['name'], 'site': group['source']['site']}
        assert 'watch[*]' in turn['site']
        writer, = [node for node in _ast_nodes(group['source']['body']) if node.get('class') == 'provider']
        signatures.append((writer['result'], writer['site'], turn['result'], turn['site'],
            [row['type'] for row in group['result']['fields']]))
    assert signatures[0] == signatures[1] == signatures[2]


def compile_observer(tmp_path, body=SHORT, declarations="", text=None):
    return build(tmp_path, text or source(body, declarations),
        providers={"provider": "probe-provider", "writer": "writer-provider"})


@pytest.mark.parametrize('through_helper', [False, True])
@pytest.mark.parametrize('artifact', [False, True])
def test_lead_refuses_nested_version_one_observation(tmp_path, monkeypatch, through_helper, artifact):
    from orchestrator.contracts.closed_program import check_live
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError

    declarations = (f'(defproc follow ((monitor Agent)) -> Observed (let* ((draft {SHORT})) '
                    '(record Observed :value draft.value :reviews draft.reviews)))') if through_helper else ''
    observation = '(follow monitor)' if through_helper else SHORT
    body = f'(with-lead monitor {observation})'
    if artifact:
        with monkeypatch.context() as patch:
            patch.setattr(check_live, 'check_live_boundaries', lambda *_: None)
            forged = compile_observer(tmp_path, body, declarations).artifact()
        with pytest.raises(ClosedProgramInvalid) as raised:
            ClosedProgram.from_artifact(forged)
        assert raised.value.rule == 'lead_observer_boundary'
    else:
        with pytest.raises(LispFrontendCompileError) as raised:
            compile_observer(tmp_path, body, declarations)
        assert any(item.code == 'lead_observer_boundary' for item in raised.value.diagnostics)


def test_relocated_and_whitespace_identity(tmp_path):
    first = compile_observer(tmp_path / 'a')
    second = compile_observer(tmp_path / 'b', text='\n\n' + source(SHORT).replace('Review.', 'Review.'))
    assert first.digest == second.digest
    assert first.sites == second.sites


@pytest.mark.parametrize('name', ['watch', 'parallel', 'with-observer'])
def test_existing_procedure_names(tmp_path, name):
    text = f'''(workflow-lisp (:language "0.1") (:target-dsl "2.41")
       (defmodule names) (export run)
       (defproc {name} ((x Int)) -> Int (+ x 1))
       (defworkflow run () -> Int ({name} 1)))'''
    assert build(tmp_path, text).tree['result'] == {'kind': 'primitive', 'name': 'Int'}


def test_named_prompt_preserves_result(tmp_path):
    observed = SHORT.replace('(consistency-check)', 'p')
    declarations = f'''(defrecord Review (needed Bool))
      (defproc observe ((monitor Agent) (p Prompt[Review])) -> Observed
        (let* ((r {observed})) (record Observed :value r.value :reviews r.reviews)))'''
    text = source('(observe monitor (consistency-check))', declarations).replace(
        '(reviews List[String])', '(reviews List[Review])').replace(
        '(defprompt consistency-check (:fills) -> String', '(defprompt consistency-check (:fills) -> Review')
    group, = groups(compile_observer(tmp_path, text=text))
    assert group['watch']['result']['kind'] == 'record'
    assert group['watch']['result']['name'].endswith('::Review')
    assert group['result']['fields'][1]['type']['item'] == group['watch']['result']


@pytest.mark.parametrize('body', [
    SHORT.replace('"5m"', '"0s"'),
    SHORT.replace(':max 4', ':max 0'),
    SHORT.replace(':max 4', ':max (+ 1 3)'),
    SHORT.replace('"5m"', '"forever"'),
    LONG.replace('(ctx work)', '(ctx reviews)'),
    LONG.replace('(ctx work)', '(ctx absent)'),
    LONG.replace(':context ctx', ':context "bytes"'),
    LONG.replace(':context ctx', ''),
    LONG.replace('(monitor (consistency-check) :context ctx)', '(let* ((alias ctx)) (monitor (consistency-check) :context alias))'),
    LONG.replace('(monitor (consistency-check) :context ctx)', '(monitor (consistency-check) :context ctx :capture-context :portable)'),
    LONG.replace('(record Observed :value work :reviews reviews)', '(writer (write-guide))'),
    SHORT.replace('(writer (write-guide))', '(monitor (write-guide))'),
    SHORT.replace('(writer (write-guide))', '"pure"'),
    SHORT.replace('(monitor :every', '(writer :every'),
])
def test_refuses_unsupported_observation(tmp_path, body):
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    with pytest.raises(LispFrontendCompileError) as raised:
        compile_observer(tmp_path, body)
    assert all(diagnostic.code != 'compiler_defect' for diagnostic in raised.value.diagnostics)


@pytest.mark.parametrize('mutation', ['source', 'scope', 'reviewer-scope', 'reference', 'zero-cap',
    'string-cap', 'extra-cap', 'helper-source', 'helper-reviewer', 'join-effect', 'escaped-reference'])
def test_artifact_mutations_rechecked(tmp_path, mutation):
    program = compile_observer(tmp_path)
    tree = deepcopy(program.tree)
    group, = [node for node in _ast_nodes(tree['body']) if node['k'] == 'par-group']
    turn, = [node for node in _ast_nodes(group['watch']['body']) if node.get('class') == 'agent_turn']
    if mutation == 'source':
        group['watch']['source'] = 'other'
    elif mutation == 'scope':
        group['source']['site'] = 'other'
        turn['observation']['site'] = 'other'
    elif mutation == 'reviewer-scope':
        group['watch']['site'] = group['source']['site']
    elif mutation == 'reference':
        turn['observation']['source'] = 'other'
    elif mutation == 'zero-cap':
        group['watch']['max'] = 0
    elif mutation == 'string-cap':
        group['watch']['max'] = '4'
    elif mutation == 'extra-cap':
        turn['observation']['max'] = 99
    elif mutation in {'helper-source', 'helper-reviewer'}:
        branch = group['source' if mutation == 'helper-source' else 'watch']
        branch['body']['value'] = {'k': 'call', 'callee': 'forged', 'args': [], 'type': branch['result']}
    elif mutation == 'join-effect':
        group['join'] = deepcopy(group['source']['body'])
    else:
        allocation = next(node for node in _ast_nodes(tree['body']) if node.get('class') == 'agent')
        allocation['observation'] = deepcopy(turn['observation'])
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_sibling_names_do_not_capture_outer_prompt_fills(tmp_path):
    body = '(let* ((work "outer") (seed work)) ' + LONG.replace(
        '(consistency-check)', '(inspect :brief seed)') + ')'
    declarations = '(defprompt inspect (:fills (brief :text)) -> String "Inspect {brief}.")'
    program = compile_observer(tmp_path, body, declarations)
    group, = groups(program)
    turn, = [node for node in _ast_nodes(group['watch']['body']) if node.get('class') == 'agent_turn']
    fill, = turn['prompt']['fills']
    assert fill['value'].get('n') != group['source']['name']
    assert group['watch']['source'] == turn['observation']['source']


def test_observation_cannot_fill_a_prompt(tmp_path):
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    body = LONG.replace('(consistency-check)', '(inspect :brief ctx)')
    with pytest.raises(LispFrontendCompileError) as raised:
        compile_observer(tmp_path, body,
            '(defprompt inspect (:fills (brief :text)) -> String "Inspect {brief}.")')
    assert raised.value.diagnostics[0].code == 'observer_context'


def test_checked_group_refuses_real_helper_ownership(tmp_path):
    declaration = '(defproc review ((who Agent)) -> String (who "Review."))'
    body = '(let* ((before (review monitor))) ' + SHORT + ')'
    program = compile_observer(tmp_path, body, declaration)
    tree = deepcopy(program.tree)
    helper = next(node for node in _ast_nodes(tree['body']) if node['k'] == 'call')
    group, = [node for node in _ast_nodes(tree['body']) if node['k'] == 'par-group']
    group['watch']['body']['value'] = deepcopy(helper)
    with pytest.raises(ClosedProgramInvalid):
        ClosedProgram.from_artifact(json.dumps(tree))


@pytest.mark.parametrize('branch', ['source', 'watch'])
def test_checked_branch_result_cannot_be_shadowed(tmp_path, branch):
    tree = deepcopy(compile_observer(tmp_path).tree)
    group, = [node for node in _ast_nodes(tree['body']) if node['k'] == 'par-group']
    binding = next(node for node in _ast_nodes(group[branch]['body'])
        if node['k'] == 'let' and node['value'].get('k') == 'perform')
    binding['body'] = {'k': 'let', 'name': binding['name'],
        'value': {'k': 'lit', 'v': 'replacement', 'type': {'kind': 'primitive', 'name': 'String'}},
        'body': binding['body']}
    with pytest.raises(ClosedProgramInvalid, match='observer_body'):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_checked_source_delivery_matches_frontend_admission(tmp_path):
    tree = deepcopy(compile_observer(tmp_path).tree)
    group, = [node for node in _ast_nodes(tree['body']) if node['k'] == 'par-group']
    writer = next(node for node in _ast_nodes(group['source']['body']) if node.get('class') == 'provider')
    writer['policy']['delivery'] = {'k': 'lit', 'v': 'two-turn',
        'type': {'kind': 'primitive', 'name': 'String'}}
    with pytest.raises(ClosedProgramInvalid, match='observer_source'):
        ClosedProgram.from_artifact(json.dumps(tree))


def test_sequential_spellings_share_checked_sites(tmp_path):
    sequence = '(let* ((draft (writer (write-guide))) (finished (writer (write-guide)))) (if true finished "unused"))'
    short = compile_observer(tmp_path / 'short', SHORT.replace('(writer (write-guide))', sequence))
    explicit = compile_observer(tmp_path / 'explicit', LONG.replace('(writer (write-guide))', sequence))
    for program in (short, explicit):
        ClosedProgram.from_artifact(program.artifact())
        group, = groups(program)
        assert len([node for node in _ast_nodes(group['source']['body']) if node.get('class') == 'provider']) == 2
    assert short.sites == explicit.sites


@pytest.mark.parametrize('sequence', [
    '(if true (writer (write-guide)) (writer (write-guide)))',
    '(let* ((draft (writer (write-guide)))) (monitor (write-guide)))',
    '(let* ((draft (writer (write-guide)))) (with-observer (monitor :every "5m" :max 2) (consistency-check) (writer (write-guide))))',
])
def test_sequential_source_keeps_other_ownership_exclusions(tmp_path, sequence):
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError
    with pytest.raises(LispFrontendCompileError):
        compile_observer(tmp_path, SHORT.replace('(writer (write-guide))', sequence))


@pytest.mark.parametrize('body', [SHORT, LONG])
def test_text_observation_source_is_distinct_from_checked_reviewer(tmp_path, body):
    from orchestrator.workflow_lisp.diagnostics import LispFrontendCompileError

    text = source(body).replace('(defprompt write-guide (:fills) -> String', '(defprompt write-guide (:fills)')
    program = compile_observer(tmp_path, text=text)
    group, = groups(program)
    writer, = [node for node in _ast_nodes(group['source']['body']) if node.get('class') == 'provider']
    reviewer, = [node for node in _ast_nodes(group['watch']['body']) if node.get('class') == 'agent_turn']
    assert writer['result_mode'] == 'text' and reviewer['result_mode'] == 'checked'

    reviewer['result_mode'] = 'text'
    del reviewer['contract']
    with pytest.raises(ClosedProgramInvalid, match='observer_result_mode'):
        ClosedProgram.from_artifact(program.artifact())

    text = text.replace('(defprompt consistency-check (:fills) -> String', '(defprompt consistency-check (:fills)')
    with pytest.raises(LispFrontendCompileError) as stopped:
        compile_observer(tmp_path, text=text)
    assert stopped.value.diagnostics[0].code == 'observer_result_mode'
