"""Checked when-ready inputs. Reads happen only at capture on the run writer."""

from base64 import b64decode, b64encode
from dataclasses import replace
import errno
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath

from orchestrator._common.safe_tree import SafeTreeRejectionError, read_regular_file
from orchestrator.providers.types import WAIT_PROFILE
from orchestrator.workflow.pure_expr import _validate_pure_path_value
from orchestrator.workflow.run_ref.contracts import canonical_sha256

from .agent_sessions import resolve_agent_reference
from .agent_turns import provider_view
from .memo_reducer import MemoError
from .observer import EVIDENCE_LIMIT
from .providers import FILE_DELIVERY_NAME, resolve_provider_input
from .values import _thaw


def capture(root_fd: int, paths: tuple[str, ...]) -> tuple[bytes | None, ...]:
    remaining = EVIDENCE_LIMIT
    contents = []
    for path in paths:
        try:
            data = read_regular_file(root_fd, path, max_bytes=remaining)
        except SafeTreeRejectionError as exc:
            if not isinstance(exc.__cause__, OSError) or exc.__cause__.errno != errno.ENOENT:
                raise
            data = None
        if data is not None:
            remaining -= len(data)
        contents.append(data)
    return tuple(contents)


def split(node, operands):
    count = len(node['show'])
    return (operands[:-count], operands[-count:]) if count else (operands, ())


def instruction(node, agent, operands):
    view = provider_view(node, agent)
    del view['show']
    provider = resolve_provider_input(view, operands[1:], workspace=Path('.'), reader=None,
                                      result_path='result.json', delivery_name=FILE_DELIVERY_NAME)
    return provider.canonical_cut.task_slice.decode('utf-8')


def binding(authority, snapshot, node, operands, workspace, releases):
    agent = resolve_agent_reference(snapshot, operands[0].json_value(), run_id=authority.header['run_id'])
    ordinary, paths = split(node, operands)
    evidence = []
    for operand in paths:
        path, contract = operand.json_value(), _thaw(operand.descriptor)
        _validate_pure_path_value(path, contract)
        if path == '.' or any(part.startswith('.') for part in PurePosixPath(path).parts):
            raise MemoError('wait_evidence_unsafe', 'private or unbounded evidence path')
        evidence.append(dict(path=path, contract=contract))
    return dict(agent=agent.identity, profile=WAIT_PROFILE, condition=instruction(node, agent, ordinary),
                inputs=canonical_sha256([operand.json_value() for operand in operands]), paths=evidence,
                workspace=None if workspace is None else workspace.json_value(), releases=sorted(releases),
                dependencies=sorted(set(releases) | {d for v in operands for d in v.dependencies}
                                    | (workspace.dependencies if workspace is not None else set())))


def root(files):
    info = os.fstat(files.root_fd)
    return [info.st_dev, info.st_ino]


def frozen(reservation, files):
    from .authority import _require_retained_root

    _require_retained_root(files)
    if reservation['root'] != root(files):
        raise MemoError('wait_evidence_unsafe', 'evidence root changed')
    paths = tuple(row['path'] for row in reservation['binding']['paths'])
    contents = capture(files.root_fd, paths)
    _require_retained_root(files)
    return [None if data is None else dict(data=b64encode(data).decode('ascii'),
            digest='sha256:' + sha256(data).hexdigest()) for data in contents]


def verify(reservation, rows):
    if not isinstance(rows, list) or len(rows) != len(reservation['binding']['paths']):
        raise MemoError('memo_inconsistent', 'snapshot paths differ from the reservation')
    total = 0
    for row in rows:
        if row is None:
            continue
        if not isinstance(row, dict) or set(row) != {'data', 'digest'} or type(row['data']) is not str:
            raise MemoError('memo_inconsistent', 'invalid evidence encoding')
        try:
            content = b64decode(row['data'], validate=True)
        except ValueError as exc:
            raise MemoError('memo_inconsistent', 'invalid evidence encoding') from exc
        total += len(content)
        if (total > EVIDENCE_LIMIT or b64encode(content).decode('ascii') != row['data']
                or row['digest'] != 'sha256:' + sha256(content).hexdigest()):
            raise MemoError('memo_inconsistent', 'snapshot digest or size differs from its bytes')


def attach(provider, snapshot, identity):
    """Preserve the instruction-only cut for display and bind the private evidence separately."""
    reserved = snapshot.deadlines.reserved[identity].data
    captured = snapshot.deadlines.captured[identity].data
    if (provider.canonical_cut.task_slice.decode('utf-8') != reserved['binding']['condition']
            or None in captured['contents']):
        raise MemoError('memo_inconsistent', 'predicate differs from its frozen instruction or evidence')
    evidence = []
    for path, row in zip(reserved['binding']['paths'], captured['contents'], strict=True):
        data = b64decode(row['data'])
        try:
            evidence.append(dict(path=path['path'], text=data.decode('utf-8')))
        except UnicodeDecodeError:
            evidence.append(dict(path=path['path'], base64=row['data']))
    return replace(provider, wait_evidence=json.dumps(evidence, ensure_ascii=False),
                   input_parts={**provider.input_parts, 'wait_snapshot': captured['digest']})
