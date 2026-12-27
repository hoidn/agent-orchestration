"""Main CLI entry point for orchestrator."""

import argparse
import math
import sys
from typing import Optional

from orchestrator._common.retry_policy import DEFAULT_DELAY_MS, MAX_DELAY_MS, MAX_RETRIES
from orchestrator.observability.summary import DEFAULT_SUMMARY_TIMEOUT_SEC

PUBLIC_COMMANDS = ("run", "py", "compile", "repl", "resume", "invalidate", "fork", "tune", "input", "live",
                   "join", "message", "report", "review", "dashboard", "monitor")
# Accepted and not read by evaluated execution (specs/cli.md); hidden from help.
HIDDEN_RUN_FLAGS = ("--context", "--clean-processed", "--archive-processed", "--on-error", "--step-summaries",
                    "--summary-", "--live-agent-", "--backup-state", "--repair", "--force-restart", "--stream-output")


def _hide_flags(parser: argparse.ArgumentParser, prefixes: tuple[str, ...]) -> None:
    for action in parser._actions:
        if any(option.startswith(prefixes) for option in action.option_strings):
            action.help = argparse.SUPPRESS


def usd(value: str) -> float:
    cost = float(value)
    if not math.isfinite(cost) or cost < 0:
        raise argparse.ArgumentTypeError("must be a finite number of USD, zero or more")
    return cost


def _plan_token(value: str) -> str:
    from orchestrator.workflow.evaluated.rebase import plan_token_argument
    return plan_token_argument(value)


def _add_spend_cap(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--max-cost-usd',
        type=usd,
        metavar='USD',
        help='Stop before a provider call once the priced usage of the run reaches USD (metered templates only)'
    )


def snapshots_dir(value: str):
    """`--snapshots DIR`, absolute; refused inside the workspace, the working directory (S3)."""
    from pathlib import Path
    from orchestrator.workflow.evaluated.snapshots import SnapshotRootError, snapshot_root
    try:
        return snapshot_root(value, Path.cwd())
    except SnapshotRootError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def _add_snapshots(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--snapshots',
        type=snapshots_dir,
        metavar='DIR',
        help='Copy the workspace into DIR/<run id>/ before the run\'s first effect and before each provider step, '
             'for `fork`; DIR lies outside the workspace'
    )


def bounded_count(limit: int):
    """The parser type of an integer from 0 to `limit` (`--max-retries`, `--retry-delay`)."""
    def count(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            number = -1
        if not 0 <= number <= limit:
            raise argparse.ArgumentTypeError(f"must be an integer from 0 to {limit}")
        return number
    return count


def _add_provider_slots(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('--provider-slots', type=int, choices=range(1, 5), default=3,
                        help='Maximum concurrent managed provider calls for this invocation (default 3)')


def _add_retry(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--max-retries',
        type=bounded_count(MAX_RETRIES),
        default=0,
        metavar='N',
        help='Try a provider call whose process exited non-zero or timed out again, up to N more times, as its next '
             'attempt; 0 turns retry off'
    )
    parser.add_argument(
        '--retry-delay',
        type=bounded_count(MAX_DELAY_MS),
        default=DEFAULT_DELAY_MS,
        metavar='MS',
        help='Milliseconds to wait before the first retry of a call, at most a day; each later wait doubles, up to '
             'ten minutes'
    )


def _add_chat(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--chat',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='Without either flag, each plain call of claude_unrestricted_workspace or agy, and the task turn of a '
             'two-turn call of either, runs headless with its input kept open for messages (the call ends when its '
             'turn ends). --chat also runs the task turn of a two-turn call of claude_unrestricted_workspace, '
             'codex_unrestricted_workspace, codex_gpt55_unrestricted_workspace or agy (agy: with a :timeout-sec) '
             'in its CLI\'s own terminal in a private tmux server when it can, and prints a line per call with the '
             'command to attach or the reason it did not. --no-chat launches every call with its input closed, as '
             'an experiment launcher does'
    )


def _add_frontend_flags(
    parser: argparse.ArgumentParser,
    *,
    include_form: bool = False,
    include_emit_artifact_exports: bool = False,
    require_entry_workflow: bool = False,
) -> None:
    if include_form:
        parser.add_argument(
            '--form',
            type=str,
            help='Form/workflow/procedure name to explain'
        )
    parser.add_argument(
        '--entry-workflow',
        type=str,
        required=require_entry_workflow,
        help='Entry workflow name for .orc entrypoints'
    )
    parser.add_argument(
        '--source-root',
        action='append',
        help='Workflow Lisp source root (repeatable)'
    )
    parser.add_argument(
        '--provider-externs-file',
        type=str,
        help='Path to JSON provider extern manifest for .orc compilation'
    )
    parser.add_argument(
        '--prompt-externs-file',
        type=str,
        help='Path to JSON prompt extern manifest for .orc compilation'
    )
    parser.add_argument(
        '--imported-workflow-bundles-file',
        type=str,
        help='Path to JSON imported workflow bundle manifest for .orc compilation'
    )
    parser.add_argument(
        '--command-boundaries-file',
        type=str,
        help='Path to JSON command boundary manifest for .orc compilation'
    )
    if include_emit_artifact_exports:
        parser.add_argument(
            '--emit-executable-ir',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export canonical executable IR JSON to PATH or cwd default filename'
        )
        parser.add_argument(
            '--emit-core-ast',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export canonical Core Workflow AST JSON to PATH or cwd default filename'
        )
        parser.add_argument(
            '--emit-runtime-plan',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export canonical runtime plan JSON to PATH or cwd default filename'
        )
        parser.add_argument(
            '--emit-semantic-ir',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export canonical Semantic IR JSON to PATH or cwd default filename'
        )
        parser.add_argument(
            '--emit-source-map',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export canonical source map JSON to PATH or cwd default filename'
        )
        parser.add_argument(
            '--emit-debug-yaml',
            action='append',
            nargs='?',
            const=None,
            metavar='PATH',
            help='Export non-authoritative debug YAML to PATH or cwd default filename'
        )


def _add_run_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--context',
        action='append',
        metavar='KEY=VALUE',
        help='Context variables (can be specified multiple times)'
    )
    parser.add_argument(
        '--context-file',
        type=str,
        help='Path to JSON file containing context variables'
    )
    parser.add_argument(
        '--input',
        action='append',
        metavar='NAME=VALUE',
        help='Workflow signature inputs (can be specified multiple times)'
    )
    parser.add_argument(
        '--input-file',
        type=str,
        help='Path to JSON file containing workflow signature inputs'
    )
    parser.add_argument(
        '--clean-processed',
        action='store_true',
        help='Empty processed directory before run'
    )
    parser.add_argument(
        '--archive-processed',
        type=str,
        metavar='DEST',
        help='Archive processed directory to destination on success'
    )
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug logging'
    )
    parser.add_argument(
        '--stream-output',
        action='store_true',
        help='Stream provider stdout/stderr live without enabling full debug mode'
    )
    _add_spend_cap(parser)
    _add_chat(parser)
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Validate without execution'
    )
    parser.add_argument(
        '--backup-state',
        action='store_true',
        help='Backup state before each step'
    )
    parser.add_argument(
        '--state-dir',
        type=str,
        help='Override default state directory'
    )
    parser.add_argument(
        '--run-ref-root',
        type=str,
        help='Canonical absolute runtime root for run-ref child workspaces'
    )
    parser.add_argument(
        '--on-error',
        choices=['stop', 'continue'],
        default='stop',
        help='Error handling strategy'
    )
    _add_retry(parser)
    parser.add_argument(
        '--quiet',
        action='store_true',
        help='Suppress non-error output'
    )
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Enable verbose output'
    )
    parser.add_argument(
        '--log-level',
        choices=['debug', 'info', 'warn', 'error'],
        default='info',
        help='Set log level'
    )
    parser.add_argument(
        '--step-summaries',
        action='store_true',
        help='Enable per-step summaries (advisory only)'
    )
    parser.add_argument(
        '--summary-mode',
        choices=['async', 'sync'],
        help='Summary mode (default: async when summaries are enabled)'
    )
    parser.add_argument(
        '--summary-provider',
        type=str,
        default='claude_sonnet_summary',
        help='Provider template name for summaries'
    )
    parser.add_argument(
        '--summary-timeout-sec',
        type=int,
        default=DEFAULT_SUMMARY_TIMEOUT_SEC,
        help='Timeout for a single summary request'
    )
    parser.add_argument(
        '--summary-max-input-chars',
        type=int,
        default=12000,
        help='Maximum snapshot chars passed to summarizer'
    )
    parser.add_argument(
        '--summary-profile',
        choices=['basic', 'phase-performance'],
        help='Summary prompt/snapshot profile'
    )
    parser.add_argument(
        '--live-agent-notes',
        action='store_true',
        help='Generate live current-step notes from provider transport tails'
    )
    parser.add_argument(
        '--live-agent-note-provider',
        type=str,
        help='Provider template name for live current-step notes'
    )
    parser.add_argument(
        '--live-agent-note-interval-sec',
        type=float,
        default=15.0,
        help='Minimum interval between live note refreshes'
    )
    parser.add_argument(
        '--live-agent-note-timeout-sec',
        type=int,
        default=30,
        help='Timeout for a single live note request'
    )
    parser.add_argument(
        '--live-agent-note-max-tail-chars',
        type=int,
        default=6000,
        help='Maximum provider transport tail chars passed to live note provider'
    )


def create_parser() -> argparse.ArgumentParser:
    """Create the argument parser for the orchestrator CLI."""
    access_help = (
        "Provider dispatch warns on stderr about host access, even with --quiet. "
        "A future release will require an operator access decision. Shell commands retain host access. "
        "See specs/security.md#provider-access-threat-model."
    )
    parser = argparse.ArgumentParser(
        prog='orchestrator',
        description='Multi-Agent Orchestration System'
    )

    subparsers = parser.add_subparsers(dest='command', help='Commands', metavar='{' + ','.join(PUBLIC_COMMANDS) + '}')

    # Run command
    run_parser = subparsers.add_parser(
        'run',
        help='Run a workflow',
        epilog=access_help,
    )
    run_parser.add_argument(
        'workflow',
        type=str,
        help='Path to a Workflow Lisp .orc source file'
    )
    _add_run_options(run_parser)
    run_parser.add_argument('--editable', action='store_true', help='Pin workflow source for live editing and resume')
    _add_provider_slots(run_parser)
    run_parser.add_argument('--join', action='store_true', help='Start an independent run and attach a navigator')
    _add_snapshots(run_parser)
    _add_frontend_flags(run_parser)
    _hide_flags(run_parser, HIDDEN_RUN_FLAGS)

    python_parser = subparsers.add_parser('py', help='Build and run Python-authored workflows', allow_abbrev=False)
    python_subparsers = python_parser.add_subparsers(dest='py_command', required=True)
    for name in ('build', 'check'):
        command_parser = python_subparsers.add_parser(name, allow_abbrev=False)
        command_parser.add_argument('workflow', type=str, help='Path to a Python workflow source file')
        _add_frontend_flags(command_parser)
        command_parser.add_argument('--frozen', action='store_true', help='Require the pinned authoring snapshot')

    python_run_parser = python_subparsers.add_parser('run', allow_abbrev=False, epilog=access_help)
    python_run_parser.add_argument('workflow', type=str, help='Path to a Python workflow source file')
    _add_run_options(python_run_parser)
    _add_frontend_flags(python_run_parser)
    _hide_flags(python_run_parser, HIDDEN_RUN_FLAGS)
    python_run_parser.add_argument('--frozen', action='store_true', help='Require the pinned authoring snapshot')

    # `plan` and `apply` (design agent_plan_and_apply, proposed): unlisted in the top-level help until specs/cli.md
    # documents them.
    plan_parser = subparsers.add_parser('plan', allow_abbrev=False)
    plan_parser.add_argument('job', type=str, help='The job, in one argument')
    plan_parser.add_argument('--bindings', type=str, metavar='FILE',
                             help='The roles, commands and limit a plan may use (default: plan-bindings.json)')
    plan_parser.add_argument('--out', type=str, metavar='DIR', help='Plan directory (default: .orchestrate/plans/<id>)')
    _add_spend_cap(plan_parser)

    apply_parser = subparsers.add_parser('apply', allow_abbrev=False)
    apply_parser.add_argument('plan_dir', type=str, metavar='DIR', help='The plan directory `plan` printed')
    apply_parser.add_argument('--approve', type=str, required=True, metavar='DIGEST',
                              help='The digest `plan` printed; any other plan is refused')
    apply_parser.add_argument('--allow-prompt-commands', action='store_true',
                              help='Run a plan whose card flags a prompt naming a command the bindings do not grant')
    _add_spend_cap(apply_parser)
    _add_chat(apply_parser)
    apply_parser.add_argument('--quiet', action='store_true', help='Suppress non-error output')

    prompt_parser = subparsers.add_parser(
        'prompt',
        allow_abbrev=False,
    )
    prompt_subparsers = prompt_parser.add_subparsers(
        dest='prompt_command',
        help='Prompt subcommands',
    )
    prompt_run_parser = prompt_subparsers.add_parser(
        'run',
        help='Generate (or rerun) a scaffold and execute the task run',
        allow_abbrev=False,
    )
    prompt_run_parser.add_argument(
        '--prompt',
        action='append',
        metavar='TEXT',
        help='Exact prompt text (repeatable flag, but exactly one value)',
    )
    prompt_run_parser.add_argument(
        '--prompt-file',
        action='append',
        metavar='PATH',
        help='Path to a UTF-8 prompt file (repeatable flag, but exactly one value)',
    )
    prompt_run_parser.add_argument(
        '--provider',
        choices=['omp', 'omp_no_tools', 'omp_conf', 'omp_unrestricted_workspace'],
        action='append',
        metavar='NAME',
        help='Public OMP provider (repeatable flag, but exactly one value)',
    )
    prompt_run_parser.add_argument(
        '--conf',
        action='append',
        metavar='PATH',
        help='Conf directory root; required iff --provider omp_conf',
    )
    prompt_run_parser.add_argument(
        '--model',
        action='append',
        metavar='MODEL',
        help='Concrete model selector (repeatable flag, but exactly one value)',
    )
    prompt_run_parser.add_argument(
        '--returns',
        action='append',
        metavar='JSON',
        help='Exact semantic contract document (mutually exclusive with --output)',
    )
    prompt_run_parser.add_argument(
        '--output',
        action='append',
        metavar='TEXT',
        help='Natural-language output request; infer the contract (closed provider mapping)',
    )
    prompt_run_parser.add_argument(
        '--scaffold',
        action='append',
        metavar='PATH',
        help='Rerun an existing scaffold root; mutually exclusive with generation flags',
    )

    prompt_import_parser = prompt_subparsers.add_parser(
        'import',
        help='Import one exact linked active primary OMP session',
        allow_abbrev=False,
    )
    prompt_import_parser.add_argument('session_id', metavar='ID')
    prompt_import_parser.add_argument(
        '--provider',
        choices=['omp', 'omp_no_tools', 'omp_conf', 'omp_unrestricted_workspace'],
        action='append',
        metavar='NAME',
    )
    prompt_import_parser.add_argument('--conf', action='append', metavar='PATH')
    prompt_import_parser.add_argument('--model', action='append', metavar='MODEL')
    prompt_import_parser.add_argument('--returns', action='append', metavar='JSON')
    prompt_import_parser.add_argument('--output', action='append', metavar='TEXT')
    prompt_import_parser.add_argument(
        '--reuse-run-contract',
        action='count',
        default=0,
        help='Reuse only the fully verified source private run contract',
    )

    prompt_resume_parser = prompt_subparsers.add_parser(
        'resume',
        help='Fork or resume one exact linked primary OMP session on this TTY',
        allow_abbrev=False,
    )
    prompt_resume_parser.add_argument('session_id', metavar='ID')
    prompt_resume_parser.add_argument(
        '--in-place',
        action='count',
        default=0,
        help='Resume the primary journal in place instead of forking a new one',
    )

    compile_parser = subparsers.add_parser('compile', help='Compile a Workflow Lisp entrypoint')
    compile_parser.add_argument(
        'workflow',
        type=str,
        help='Path to workflow .orc file'
    )
    _add_frontend_flags(compile_parser, include_emit_artifact_exports=True)
    _hide_flags(compile_parser, ('--emit-',))
    compile_parser.add_argument(
        '--diagnostics-json',
        action='store_true',
        help='Emit one versioned machine-readable compile diagnostics document'
    )

    repl_parser = subparsers.add_parser(
        'repl', help='Inspect Workflow Lisp expressions and evaluated runs'
    )
    repl_parser.add_argument(
        'workflow', nargs='?', help='Optional Workflow Lisp .orc source file'
    )
    _add_frontend_flags(repl_parser)
    repl_parser.add_argument('--run-id', help='Attach to an evaluated run at startup')
    repl_parser.add_argument('--state-dir', help='Override the default runs directory')

    explain_parser = subparsers.add_parser('explain')
    explain_parser.add_argument(
        'workflow',
        type=str,
        help='Path to workflow .orc file'
    )
    _add_frontend_flags(explain_parser, include_form=True, include_emit_artifact_exports=True)

    # Resume command (minimal for now)
    resume_parser = subparsers.add_parser('resume', help='Resume a workflow run', epilog=access_help)
    resume_parser.add_argument(
        'run_id',
        type=str,
        help='Run ID to resume'
    )
    resume_parser.add_argument(
        '--repair',
        action='store_true',
        help='Attempt state recovery from backup'
    )
    resume_parser.add_argument(
        '--force-restart',
        action='store_true',
        help='Ignore existing state and start new run'
    )
    resume_parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug logging and state backups'
    )
    _add_spend_cap(resume_parser)
    _add_snapshots(resume_parser)
    _add_chat(resume_parser)
    resume_parser.add_argument(
        '--stream-output',
        action='store_true',
        help='Stream provider stdout/stderr live without enabling full debug mode'
    )
    resume_parser.add_argument(
        '--backup-state',
        action='store_true',
        help='Backup state before each step'
    )
    resume_parser.add_argument(
        '--state-dir',
        type=str,
        help='Override default state directory'
    )
    resume_parser.add_argument(
        '--accept-changes',
        nargs='?', const=True, default=False, type=_plan_token, metavar='TOKEN',
        help='Alone: retry unfinished steps whose declared files changed although their last attempt '
             'was interrupted or changed them itself. =TOKEN: accept the plan a refusal printed with that '
             'token (an edited program, or a committed step whose input changed). Write it after the run id'
    )
    resume_parser.add_argument(
        '--quiet',
        action='store_true',
        help='Print only failures, the resume command and the result'
    )
    resume_parser.add_argument(
        '--run-ref-root',
        type=str,
        help='Canonical absolute runtime root matching the persisted run binding'
    )
    _add_retry(resume_parser)
    _add_provider_slots(resume_parser)
    resume_parser.add_argument(
        '--summary-mode',
        choices=['async', 'sync'],
        help='Override summary mode for this resume run'
    )
    resume_parser.add_argument(
        '--summary-provider',
        type=str,
        help='Override summary provider for this resume run'
    )
    resume_parser.add_argument(
        '--summary-timeout-sec',
        type=int,
        help='Override summary timeout for this resume run'
    )
    resume_parser.add_argument(
        '--summary-max-input-chars',
        type=int,
        help='Override summary max input chars for this resume run'
    )
    resume_parser.add_argument(
        '--summary-profile',
        choices=['basic', 'phase-performance'],
        help='Override summary prompt/snapshot profile for this resume run'
    )
    resume_parser.add_argument(
        '--live-agent-notes',
        action='store_true',
        default=None,
        help='Enable live current-step notes for this resume run'
    )
    resume_parser.add_argument(
        '--live-agent-note-provider',
        type=str,
        help='Override provider template name for live current-step notes (default: claude_haiku_summary)'
    )
    resume_parser.add_argument(
        '--live-agent-note-interval-sec',
        type=float,
        help='Override minimum interval between live note refreshes'
    )
    resume_parser.add_argument(
        '--live-agent-note-timeout-sec',
        type=int,
        help='Override timeout for a single live note request'
    )
    resume_parser.add_argument(
        '--live-agent-note-max-tail-chars',
        type=int,
        help='Override maximum tmux pane tail chars passed to live note provider'
    )
    _hide_flags(resume_parser, HIDDEN_RUN_FLAGS)

    invalidate_parser = subparsers.add_parser(
        'invalidate',
        help='Invalidate an evaluated effect commit and its active suffix',
    )
    invalidate_parser.add_argument('run_id', type=str, help='Run ID to invalidate')
    invalidate_parser.add_argument('identity', type=str, help='Full canonical evaluated effect identity')
    invalidate_parser.add_argument('--state-dir', type=str, help='Override default state directory')

    fork_parser = subparsers.add_parser(
        'fork', help='Continue a copy of a finished run from one provider step with one setting changed')
    fork_parser.add_argument('run_id', metavar='RUN_ID', nargs='?')
    fork_parser.add_argument('--at', metavar='SITE', help='The provider site, as the site table spells it')
    fork_parser.add_argument('--provider', metavar='ROLE', help='The provider role to put at the site')
    fork_parser.add_argument('--model', metavar='M', help='The model to put at the site')
    fork_parser.add_argument('--effort', metavar='E', help='The effort to put at the site')
    fork_parser.add_argument('--rerun', action='store_true', help='Change no setting: run the site again')
    fork_parser.add_argument('--snapshots', type=snapshots_dir, metavar='DIR',
                             help='The --snapshots DIR of the parent run')
    fork_parser.add_argument('--into', metavar='FORK_DIR', help='The new fork directory')
    fork_parser.add_argument('--no-run', action='store_true', help='Make the fork and print how to continue it')
    fork_parser.add_argument('--hide', action='append', default=[], metavar='DIR',
                             help='A directory no step of the fork can see (an empty one in its place); repeatable')
    fork_parser.add_argument('--continue', dest='continue_dir', metavar='FORK_DIR',
                             help='Continue a fork made earlier, in its namespace')

    tune_parser = subparsers.add_parser(
        'tune', help='Screen cheaper settings per provider step on forks of a finished run, against its own check')
    tune_parser.add_argument('run_id', metavar='RUN_ID')
    tune_parser.add_argument('--snapshots', required=True, type=snapshots_dir, metavar='DIR',
                             help='The --snapshots DIR of the parent run')
    tune_parser.add_argument('--candidates', required=True, metavar='FILE',
                             help='JSON list of {"provider", "model", "effort"} settings, in order of preference')
    tune_parser.add_argument('--out', required=True, metavar='OUT', help='The new directory for the log and forks')
    tune_parser.add_argument('--check', metavar='SITE[:FIELD]', help='The command site and Bool field that decide')
    tune_parser.add_argument('--verify', metavar='CMD',
                             help='A command that must also exit 0 in a run\'s final workspace; no step sees it')
    tune_parser.add_argument('--repeats', type=int, default=1, metavar='K', help='Forks per setting (default 1)')
    tune_parser.add_argument('--confirm', type=int, default=1, metavar='N',
                             help='Whole runs of the combined choice (default 1)')
    tune_parser.add_argument('--max-calls', type=int, metavar='N', help='Stop before a run past N own provider calls')
    tune_parser.add_argument('--max-cost-usd', type=usd, metavar='USD', help='Stop once own priced usage reaches USD')

    input_parser = subparsers.add_parser(
        'input',
        help='Query or settle a pending human-input request',
    )
    input_subparsers = input_parser.add_subparsers(
        dest='input_command',
        required=True,
    )
    input_get_parser = input_subparsers.add_parser(
        'get', help='Read a request'
    )
    input_get_parser.add_argument('run_id', metavar='RUN_ID')
    input_get_parser.add_argument('--state-dir', type=str)
    input_answer_parser = input_subparsers.add_parser(
        'answer', help='Answer a request'
    )
    input_answer_parser.add_argument('run_id', metavar='RUN_ID')
    input_answer_parser.add_argument('request_id', metavar='REQUEST_ID')
    input_answer_parser.add_argument('--value', type=str, help='Strict JSON answer value')
    input_answer_parser.add_argument('--by', type=str, help='Principal recorded with the answer')
    input_answer_parser.add_argument('--attestation', type=str)
    input_answer_parser.add_argument('--accept-changed-evidence', action='store_true')
    input_answer_parser.add_argument('--text', type=str, help=argparse.SUPPRESS)
    input_answer_parser.add_argument('--state-dir', type=str)
    input_cancel_parser = input_subparsers.add_parser(
        'cancel', help='Cancel a request'
    )
    input_cancel_parser.add_argument('run_id', metavar='RUN_ID')
    input_cancel_parser.add_argument('request_id', metavar='REQUEST_ID')
    input_cancel_parser.add_argument('--by', type=str, help='Principal recorded with the cancellation')
    input_cancel_parser.add_argument('--attestation', type=str)
    input_cancel_parser.add_argument('--accept-changed-evidence', action='store_true')
    input_cancel_parser.add_argument('--state-dir', type=str)

    live_parser = subparsers.add_parser('live', help='Submit a control to a managed workflow')
    live_actions = live_parser.add_subparsers(dest='live_action', required=True)
    for action, target, description in (
        ('answer', 'REQUEST', 'Answer a live request with checked JSON'),
        ('steer', 'TURN', 'Steer a managed turn with plain text'),
        ('converse', 'SCOPE', 'Send plain text to an idle lead'),
    ):
        control = live_actions.add_parser(action, help=description)
        control.add_argument('run_id', metavar='RUN')
        control.add_argument('key', metavar=target, help='Exact key from report --format json')
        control.add_argument('--stdin', action='store_true', required=True, help='Read the payload from stdin')
        control.add_argument('--nonce', help='Unique command ID within this writer generation')
        control.add_argument('--state-dir', type=str)
    join_parser = subparsers.add_parser('join', help='Inspect a run and interact with an exact live occurrence')
    join_parser.add_argument('run_id', metavar='RUN')
    join_parser.add_argument('--state-dir', metavar='DIR')
    join_parser.add_argument('--select', metavar='KEY', help='Open an occurrence by its selection key')
    message_parser = subparsers.add_parser(
        'message',
        help='Send a message to a live call launched with its input open (not under --no-chat)',
    )
    message_parser.add_argument('run_id', metavar='RUN_ID')
    message_parser.add_argument('text', metavar='TEXT')
    message_parser.add_argument('--step', metavar='IDENTITY', help='The step to send it to (default: the only one '
                                'that accepts messages)')
    message_parser.add_argument('--by', metavar='NAME', help='Who sends it (default: the login name)')
    message_parser.add_argument('--state-dir', type=str)

    report_parser = subparsers.add_parser('report', help='Render workflow run status')
    report_parser.add_argument(
        '--run-id',
        type=str,
        help='Run ID (defaults to latest run)'
    )
    report_parser.add_argument(
        '--runs-root',
        type=str,
        default='.orchestrate/runs',
        help='Runs root directory'
    )
    report_parser.add_argument(
        '--format',
        choices=['md', 'json'],
        default='md',
        help='Output format'
    )
    report_parser.add_argument(
        '--output',
        type=str,
        help='Optional output file path'
    )
    report_parser.add_argument(
        '--price-table',
        type=str,
        help='Price table JSON used instead of the packaged one'
    )

    review_parser = subparsers.add_parser(
        'review', help='Referee one document with a panel of agents from different vendors; writes an HTML report')
    review_parser.add_argument('subject', metavar='SUBJECT', nargs='?', help='The document to review: UTF-8 text, '
                               'a PDF (converted once with pdftotext), or - to read it from standard input')
    review_parser.add_argument('--diff', nargs='?', const='', metavar='RANGE',
                               help='Review the output of git diff RANGE instead of a file (default: the working tree '
                                    'against HEAD)')
    review_parser.add_argument('--standard', metavar='NAME|FILE', help='What the referees judge against: a UTF-8 '
                               'Markdown file, or paper, change or memo (default: paper, or change with --diff)')
    review_parser.add_argument('--seat', action='append', metavar='NAME=VENDOR:MODEL[:EFFORT]',
                               help='A referee (repeatable, at most 5; VENDOR claude, codex or gemini); replaces the '
                                    'default panel of one seat per vendor whose CLI is on PATH, which seats each '
                                    "vendor's strongest model at effort high, the costliest choice per call")
    review_parser.add_argument('--rounds', type=int, default=1, metavar='R',
                               help='Rounds of review, 1 to 4 (default 1); from 2 on an author revises the document '
                                    'as a new file between rounds, until every seat accepts')
    review_parser.add_argument('--author', metavar='VENDOR:MODEL[:EFFORT]',
                               help='Who writes the revisions (default: the first seat\'s vendor and model)')
    review_parser.add_argument('--cross-examine', action='store_true',
                               help='After the last round, give each seat every verdict and record its position '
                                    '(uphold, dispute, no_view) on the other seats\' findings: one more call per seat')
    review_parser.add_argument('--single-vendor', action='store_true',
                               help='Run a panel whose referees are all from one vendor')
    review_parser.add_argument('--out', metavar='DIR', help='The review folder (default: ./<subject stem>.review)')
    review_parser.add_argument('--no-prompts', action='store_true',
                               help="Leave the prompts as sent, the results as delivered, the diffs between rounds "
                                    "and failed calls' error output out of the report; what the referees and the "
                                    "author wrote stays and can quote the document at any length")
    _add_spend_cap(review_parser)
    review_parser.add_argument('--resume', metavar='DIR', help='Continue the review in DIR (no committed call is '
                               'launched again) and rewrite its report; takes only --no-prompts and --max-cost-usd')
    review_parser.add_argument('--check', action='store_true',
                               help='Print, per vendor, whether its CLI is on PATH and its version; review nothing')

    dashboard_parser = subparsers.add_parser('dashboard', help='Serve local workflow dashboard')
    dashboard_parser.add_argument(
        '--workspace',
        action='append',
        required=True,
        help='Workspace root to scan; can be specified multiple times'
    )
    dashboard_parser.add_argument(
        '--host',
        default='127.0.0.1',
        help='Host interface to bind (default: 127.0.0.1)'
    )
    dashboard_parser.add_argument(
        '--port',
        type=int,
        default=8765,
        help='Port to bind (default: 8765)'
    )
    dashboard_parser.add_argument(
        '--terminal',
        action='store_true',
        help='Also start ttyd on loopback: the Chat tab of an ended call links to its continued conversation, and '
             'that of a live interactive task turn (run --chat) to its terminal'
    )
    dashboard_parser.add_argument(
        '--write',
        action='store_true',
        help='Turn the write path on: the Chat tab of a call that accepts messages gets a message form; loopback '
             'only, every page asks for the secret the dashboard prints at startup'
    )

    monitor_parser = subparsers.add_parser('monitor', help='Monitor workflow runs and send notifications')
    monitor_parser.add_argument(
        '--config',
        required=True,
        help='Path to monitor JSON config'
    )
    monitor_parser.add_argument(
        '--once',
        action='store_true',
        help='Scan once and exit instead of polling forever'
    )
    monitor_parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Render notifications without sending email'
    )
    monitor_parser.add_argument(
        '--dry-run-mark-sent',
        action='store_true',
        help='With --dry-run, update the ledger after rendering notifications'
    )
    monitor_parser.add_argument(
        '--ledger',
        help='Override notification ledger path'
    )

    route_readiness_parser = subparsers.add_parser('workflow-lisp-route-readiness')
    route_readiness_parser.add_argument(
        '--registry',
        default='docs/workflow_lisp_route_readiness_registry.json',
        help='Path to Workflow Lisp route/readiness registry JSON'
    )
    route_readiness_parser.add_argument(
        '--check',
        action='store_true',
        help='Validate registry and exit nonzero on stale or invalid labels'
    )

    subparsers.add_parser('provider-materialization-submit')

    provider_manifest_parser = subparsers.add_parser('provider-isolation-environment-manifest')
    provider_manifest_parser.add_argument(
        '--root',
        required=True,
        help='Absolute provider environment source root',
    )
    provider_manifest_parser.add_argument(
        '--provider-prefix',
        required=True,
        help='Absolute provider-visible environment prefix',
    )
    provider_manifest_parser.add_argument(
        '--output',
        required=True,
        help='Absolute path for the new canonical manifest',
    )

    return parser


def main(args: Optional[list] = None, *, published=None) -> int:
    """Main entry point for the CLI. A run or resume ended by Ctrl-C (SIGINT), SIGTERM or SIGHUP returns
    128 plus the signal number without a traceback; the run has ended its calls and printed its `resume` line."""
    from orchestrator.providers.control import RunSignal
    try:
        return _main(args, published=published)
    except RunSignal as interrupt:
        return 128 + interrupt.signum


def entry() -> None:
    """The process entry point (`python -m orchestrator` and the `orchestrator` script)."""
    from orchestrator.providers.control import mark_process_entry
    mark_process_entry()
    sys.exit(main())


def _run(args, argv, published):
    if args.join and published is None:
        from .commands.join import launch_joined
        args.run_argv = sys.argv[1:] if argv is None else argv
        return launch_joined(args)
    from .commands import run_workflow
    from .progress import track_stdout
    track_stdout()
    return run_workflow(args, published=published).exit_code


def _main(args: Optional[list], *, published=None) -> int:
    parser = create_parser()
    parsed_args = parser.parse_args(args)

    if not parsed_args.command:
        parser.print_help()
        return 1
    from .defaults import apply_manifest_defaults
    from .progress import say, track_stdout
    for used in apply_manifest_defaults(parsed_args):
        if not getattr(parsed_args, "quiet", False):
            say(f"using {used} beside {parsed_args.workflow}")
    parsed_args.terminal_lines = True  # library entry points (the SDK) leave it unset and print nothing
    if parsed_args.command in {"resume", "py", "plan", "apply"}:
        track_stdout()

    if parsed_args.command == 'run':
        return _run(parsed_args, args, published)
    elif parsed_args.command == 'py':
        from .commands.python import python_workflow
        return python_workflow(parsed_args)
    elif parsed_args.command == 'plan':
        from .commands import plan_workflow
        return plan_workflow(parsed_args)
    elif parsed_args.command == 'apply':
        from .commands import apply_workflow
        return apply_workflow(parsed_args)
    elif parsed_args.command == 'repl':
        from .commands import repl_workflow
        return repl_workflow(parsed_args)
    elif parsed_args.command == 'prompt':
        from .commands import prompt_workflow
        return prompt_workflow(parsed_args)
    elif parsed_args.command == 'compile':
        from orchestrator.cli.commands import compile_workflow
        return compile_workflow(parsed_args)
    elif parsed_args.command == 'explain':
        from orchestrator.cli.commands import explain_workflow
        return explain_workflow(parsed_args)
    elif parsed_args.command == 'resume':
        from orchestrator.cli.commands import resume_workflow
        return resume_workflow(**vars(parsed_args))
    elif parsed_args.command == 'invalidate':
        from orchestrator.cli.commands.invalidate import invalidate_command
        return invalidate_command(
            parsed_args.run_id,
            parsed_args.identity,
            state_dir=parsed_args.state_dir,
        )
    elif parsed_args.command == 'fork':
        from orchestrator.cli.commands.fork import fork_command
        return fork_command(parsed_args)
    elif parsed_args.command == 'tune':
        from orchestrator.cli.commands.tune import tune_command
        return tune_command(parsed_args)
    elif parsed_args.command in {'input', 'message', 'live', 'join'}:
        from .commands.human_input import human_input_command, message_command
        from .commands.join import join_command
        from .commands.live import live_command
        controls = {'input': human_input_command, 'message': message_command, 'live': live_command,
                    'join': join_command}
        return controls[parsed_args.command](parsed_args)
    elif parsed_args.command == 'report':
        from orchestrator.cli.commands import report_workflow
        return report_workflow(
            run_id=parsed_args.run_id,
            runs_root=parsed_args.runs_root,
            format=parsed_args.format,
            output=parsed_args.output,
            price_table=parsed_args.price_table,
        )
    elif parsed_args.command == 'review':
        from orchestrator.cli.commands.review import review_command
        return review_command(parsed_args)
    elif parsed_args.command == 'dashboard':
        from orchestrator.cli.commands import dashboard_workflow
        return dashboard_workflow(
            workspace=parsed_args.workspace,
            host=parsed_args.host,
            port=parsed_args.port,
            terminal=parsed_args.terminal,
            write=parsed_args.write,
        )
    elif parsed_args.command == 'monitor':
        from orchestrator.cli.commands import monitor_workflows
        return monitor_workflows(
            config=parsed_args.config,
            once=parsed_args.once,
            dry_run=parsed_args.dry_run,
            dry_run_mark_sent=parsed_args.dry_run_mark_sent,
            ledger=parsed_args.ledger,
        )
    elif parsed_args.command == 'workflow-lisp-route-readiness':
        from orchestrator.cli.commands import route_readiness_workflow
        return route_readiness_workflow(parsed_args)
    elif parsed_args.command == 'provider-materialization-submit':
        from orchestrator.cli.commands import (
            provider_materialization_submit_workflow,
        )
        return provider_materialization_submit_workflow()
    elif parsed_args.command == 'provider-isolation-environment-manifest':
        from orchestrator.cli.commands import (
            provider_isolation_environment_manifest_workflow,
        )
        return provider_isolation_environment_manifest_workflow(parsed_args)
    else:
        parser.print_help()
        return 1


if __name__ == '__main__':
    entry()
