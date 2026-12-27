"""Recovery lines printed after a refusal's unchanged `[code] message` line.

One function per refusal code says what changed and which command continues;
specs/cli.md ("Diagnostics") owns the table. Commands are printed on their own
lines, indented by four spaces, each starting with `cd <workspace> && ` so it
runs from any directory.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

COMMAND_INDENT = "    "
_REPEAT_WARNING = "that step and every later one run again; workspace files are not rolled back"
_MANIFEST_FLAGS = (
    ("provider_externs_path", "--provider-externs-file"),
    ("prompt_externs_path", "--prompt-externs-file"),
    ("imported_workflow_bundles_path", "--imported-workflow-bundles-file"),
    ("command_boundaries_path", "--command-boundaries-file"),
)


def state_dir_flag(state_dir: str | None) -> str:
    return f" --state-dir {shlex.quote(state_dir)}" if state_dir else ""


def in_workspace(workspace: str) -> str:
    """The prefix that lets a printed command run from any directory."""
    return f"cd {shlex.quote(workspace)} && "


@dataclass(frozen=True)
class _Context:
    run_id: str
    launcher: str
    workspace: str          # absolute: the directory the refused command ran in
    state_dir: str | None
    header: Mapping[str, Any] | None
    stored_program: Any
    snapshot: Any = None
    plan: Any = None        # rebase.Plan, or the error that says why no plan can be accepted
    authority: Any = None

    @property
    def source_pinned(self) -> bool:
        return self.header is not None and "source_revision" in self.header

    def command(self, *words: str) -> str:
        return COMMAND_INDENT + in_workspace(self.workspace) + self.launcher + " " + " ".join(shlex.quote(word) for word in words) + state_dir_flag(self.state_dir)

    def resume(self, *flags: str) -> str:
        return self.command("resume", self.run_id, *flags)

    def fresh_run(self, why: str) -> list[str]:
        if self.header is None or "resume_request" not in self.header:
            return []
        return [why, COMMAND_INDENT + in_workspace(self.workspace)
                + run_command(self.header, launcher=self.launcher, state_dir=self.state_dir)]


def run_command(header: Mapping[str, Any], *, launcher: str, state_dir: str | None) -> str:
    """A fresh `run` with the source, roots, entry, manifests and inputs the header recorded."""
    recipe = header["resume_request"]
    words = ["run", header["workflow_file"]]
    for root in recipe["source_roots"]:
        words += ["--source-root", root]
    if recipe["entry_workflow"]:
        words += ["--entry-workflow", recipe["entry_workflow"]]
    words += [word for field, flag in _MANIFEST_FLAGS if recipe[field] for word in (flag, recipe[field])]
    if recipe["input_file"]:
        words += ["--input-file", recipe["input_file"]]
    for name, value in recipe["input_overrides"].items():
        words += ["--input", f"{name}={value}"]
    if header.get("run_ref_root"):
        words += ["--run-ref-root", header["run_ref_root"]]
    return launcher + " " + " ".join(shlex.quote(word) for word in words) + state_dir_flag(state_dir)


def _names(keys) -> list[str]:
    """Implementation-file keys are JSON `[root, path, line]` rows; each path once, in order."""
    names = []
    for key in keys:
        try:
            name = json.loads(key)[1]
        except (ValueError, TypeError, IndexError, KeyError):
            name = key
        if name not in names:
            names.append(name)
    return names


def _unfinished_users(snapshot, identity: str, changed: list[str]) -> list[str]:
    """Other steps whose latest attempt is pending or failed and whose files include a changed one (any, if unknown).

    An invalidated step is not one: it has no attempt to retry, so invalidating and resuming runs it afresh.
    """
    from orchestrator.workflow.evaluated.memo import _uncommitted_state

    return [other for other, start in snapshot.latest_starts.items()
            if other != identity and other not in snapshot.active_commits
            and _uncommitted_state(snapshot, other) in {"pending", "failed"}
            and (not changed or set(changed) & set(_names(start.data.get("implementation_files") or {})))]


def _changed_sites(stored_program, fresh_program) -> list[str]:
    from orchestrator.workflow.evaluated.machine import site_nodes
    from orchestrator.workflow_lisp.closed.build import _strip_provenance

    def semantic(program):
        return {identity: json.dumps(_strip_provenance(node), sort_keys=True)
                for identity, node in site_nodes(program).items()}

    stored, fresh = semantic(stored_program), semantic(fresh_program)
    return ([f"  added   {identity}" for identity in fresh if identity not in stored]
            + [f"  removed {identity}" for identity in stored if identity not in fresh]
            + [f"  changed {identity}" for identity in stored if identity in fresh and stored[identity] != fresh[identity]])


def _program_changed(exc, context: _Context) -> list[str]:
    fresh = getattr(exc, "fresh_program", None)
    if fresh is None or context.stored_program is None:
        lines = ["the source or a manifest differs from the run's program in force"]
    else:
        changed = _changed_sites(context.stored_program, fresh)
        lines = (["effect sites that differ from the recorded program:", *changed] if changed
                 else ["no effect site changed: only code between effects differs"])
    if context.source_pinned:
        return [*lines, "this run rebuilds from pinned source; restore changed external configuration and resume:",
                context.resume(), *context.fresh_run("or start a new run from the checkout:")]
    return [*lines, *_plan(context), *_restore(context),
            *context.fresh_run("or start a new run, in which every step runs again:")]


def _pinned_program_changed(exc, context: _Context) -> list[str]:
    return ["the run's pinned source does not match the program in force; offline acceptance is unavailable",
            *context.fresh_run("start a new run from the checkout; it repeats every effect:")]


def _pinned_configuration_changed(exc, context: _Context) -> list[str]:
    files = ", ".join(getattr(exc, "paths", ())) or "the launch configuration"
    return [f"launch configuration changed since this editable run: {files}",
            "restore the configuration files and resume:", context.resume(),
            *context.fresh_run("or start a new run from the checkout; it repeats every effect:")]


def _restore(context: _Context) -> list[str]:
    """How to resume under the run's own program: restore the source; not when the installed orchestrator changed
    under a run reference, whose recorded identity no source edit restores."""
    if context.stored_program is not None and _compiler_changed(context.stored_program):
        return ["the installed orchestrator differs from the one this run's run references recorded, so restoring "
                "the source does not restore the run's program"]
    return ["restore the source as it was and resume:", context.resume()]


def _compiler_changed(program) -> bool:
    from orchestrator.workflow.run_ref.contracts import compute_compiler_runtime_identity

    recorded = set(_values_of(program.tree, "compiler_runtime_identity_digest"))
    return bool(recorded) and recorded != {compute_compiler_runtime_identity().digest}


def _values_of(node, key: str):
    """Every value stored under `key` anywhere in a JSON tree."""
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, Mapping):
            if key in item:
                yield item[key]
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)


def _plan(context: _Context) -> list[str]:
    return [] if context.plan is None else plan_lines(context)


def _inputs_changed(exc, context: _Context) -> list[str]:
    names = ", ".join(getattr(exc, "changed_inputs", ())) or "unknown"
    return [f"inputs whose value differs from the recorded run: {names}",
            "restore them and resume:", context.resume(),
            *context.fresh_run("or start a new run with the new values:")]


def _effect_diverged(exc, context: _Context) -> list[str]:
    """Committed or not is read from the memo; a committed step's change shared by an unfinished step that no
    clean failure covers adds `--accept-changes` to the `resume` after `invalidate`."""
    from orchestrator.workflow.evaluated.attempts import proven_unchanged

    identity = getattr(exc, "identity", None)
    changed = _names(getattr(exc, "changed_files", ()))
    files = ", ".join(changed) or "none recorded"
    snapshot = context.snapshot
    if identity is None or snapshot is None:
        return ["an effect's inputs differ from what this run recorded",
                "restore what changed and resume:", context.resume(),
                *context.fresh_run("otherwise start a new run:")]
    if identity not in snapshot.active_commits:
        if context.source_pinned:
            protected = _unfinished_repeat_refusal(context)
            if protected is not None:
                return [f"step {identity} did not finish, and its files changed since: {files}",
                        f"this unfinished attempt cannot be retried: {protected}",
                        *context.fresh_run("starting a new run repeats every effect; check whether it took effect first:")]
            return [f"step {identity} did not finish, and its files changed since: {files}",
                    "restore the files as they were and resume:", context.resume(),
                    *context.fresh_run("or start a new run from the checkout:")]
        return _unfinished_step(identity, changed, files, context)
    unfinished = _unfinished_users(snapshot, identity, changed)
    unproven = [other for other in unfinished if not proven_unchanged(snapshot, snapshot.latest_starts[other])]
    parts = ", ".join(getattr(exc, "changed_parts", ())) or "unknown"
    shared = ([f"the change also affects {', '.join(unfinished)}, whose last attempt did not finish"
               + ("; restore those files before resuming" if unproven and context.source_pinned else
                  "; resuming accepts its changed files" if unproven else "")] if unfinished else [])
    if context.source_pinned:
        summary = ([f"the change also affects {', '.join(unfinished)}, whose last attempt did not finish"]
                   if unfinished else [])
        return _pinned_committed_effect(context, identity, parts, files, shared, summary, unproven)
    plan = context.plan     # a committed never-repeat step later on refuses this invalidate (design D8)
    blocked = isinstance(plan, Exception) and getattr(plan, "committed", False)
    return [f"step {identity} was committed with other inputs; changed: {parts}; files: {files}", *shared,
            *(_flag_accepts(context, unproven) if unproven else []), *_plan(context),
            *([] if blocked else [
                "to run this step and every later one again (workspace files are not rolled back):",
                context.command("invalidate", context.run_id, identity),
                context.resume("--accept-changes") if unproven else context.resume()])]


def _pinned_committed_effect(context: _Context, identity: str, parts: str, files: str, shared: list[str],
                             blocked_shared: list[str], unproven: list[str]) -> list[str]:
    diagnosis = f"step {identity} was committed with other inputs; changed: {parts}; files: {files}"
    protected = _unfinished_repeat_refusal(context)
    if protected is not None:
        return _pinned_effect_lines(
            context, diagnosis, blocked_shared,
            detail=[f"an unfinished protected attempt blocks retry: [{protected.code}] {protected}"],
            fresh_reason="starting a new run repeats every effect; check whether it took effect first:",
        )
    if unproven:
        return _pinned_effect_lines(
            context, diagnosis, shared,
            detail=["restore the changed files before resuming; the unfinished attempts share those files:"],
            commands=[context.resume()],
            fresh_reason="or start a new run from the checkout:",
        )
    plan = context.plan
    plan_code = getattr(plan, "code", None)
    failure = _invalidation_refusal(context, identity)
    own_repeat = (isinstance(plan, Exception) and plan_code == "lexical_restore_pending_effect_unsafe"
                  and getattr(plan, "committed", False) and getattr(plan, "identity", None) == identity)
    if failure is None and isinstance(plan, Exception) and not own_repeat:
        failure = plan
    if failure is not None:
        specific = _pinned_plan_refusal(context, failure, diagnosis, blocked_shared)
        if specific is not None:
            return specific
        reason = ("there is no active commit to invalidate" if
                  getattr(failure, "code", None) == "invalidate_not_committed" else
                  f"invalidation is blocked: [{getattr(failure, 'code', 'invalidate_not_committed')}] {failure}")
        return _pinned_effect_lines(
            context, diagnosis, blocked_shared,
            detail=[reason, "restore the changed files and resume:"], commands=[context.resume()],
            fresh_reason="starting a new run repeats every effect; check whether it took effect first:",
        )
    return _pinned_effect_lines(
        context, diagnosis, shared,
        detail=[f"to run this step and every later one again ({_REPEAT_WARNING}):"],
        commands=[context.command("invalidate", context.run_id, identity), context.resume()],
        fresh_reason="or start a new run from the checkout:",
    )


def _pinned_effect_lines(context: _Context, diagnosis: str, shared: list[str], *, detail: list[str],
                         commands: list[str] | None = None, fresh_reason: str) -> list[str]:
    return [diagnosis, *shared, *detail, *(commands or []), *context.fresh_run(fresh_reason)]


def _unfinished_step(identity: str, changed: list[str], files: str, context: _Context) -> list[str]:
    """An uncommitted step: changed files can be accepted, since its last attempt is not proven clean (§8.1)."""
    if not changed:
        return [f"the inputs of step {identity} changed since its last attempt (see the message above)",
                "restore what changed and resume:", context.resume(),
                *context.fresh_run("otherwise start a new run:")]
    return [f"step {identity} did not finish, and its files changed since: {files}",
            *_flag_accepts(context, [identity]), context.resume("--accept-changes"),
            "or restore the files as they were and resume:", context.resume(),
            *context.fresh_run("or start a new run:")]


def _pinned_plan_refusal(context: _Context, failure: Exception, diagnosis: str,
                         shared: list[str]) -> list[str] | None:
    plan = context.plan
    if not isinstance(plan, Exception) or plan is not failure:
        return None
    code = getattr(plan, "code", None)
    if code == "resume_program_changed":
        return _pinned_effect_lines(
            context, diagnosis, shared,
            detail=[f"the pinned program cannot be accepted offline: [{code}] {plan}"],
            fresh_reason="start a new run from the current checkout; it repeats every effect:",
        )
    if code == "lexical_restore_pending_effect_unsafe":
        committed = getattr(plan, "committed", False)
        blocker = "a committed protected effect blocks invalidation" if committed else \
            "an unfinished protected attempt blocks retry"
        return _pinned_effect_lines(
            context, diagnosis, shared,
            detail=[f"{blocker}: [{code}] {plan}"],
            fresh_reason="starting a new run repeats every effect; check whether it took effect first:",
        )
    return None


def _invalidation_refusal(context: _Context, identity: str) -> Exception | None:
    """Run C8's read-only suffix checks before offering an invalidation command."""
    if context.authority is None or context.snapshot is None:
        return ValueError("the run authority or memo snapshot could not be checked")
    from orchestrator.workflow.evaluated.memo import validate_invalidation_snapshot
    try:
        validate_invalidation_snapshot(context.snapshot, identity, run_files=context.authority.run_files,
                                       checked_authority=context.authority, check_live_processes=True)
    except Exception as exc:
        return exc
    return None


def _unfinished_repeat_refusal(context: _Context) -> Exception | None:
    """Use C10's shared guard so another protected attempt cannot be hidden behind this target's commit."""
    if context.snapshot is None or context.authority is None:
        return None
    from orchestrator.workflow.evaluated.rebase import unfinished_repeat_refusal
    return unfinished_repeat_refusal(context.authority, context.snapshot, context.authority.program)


def _flag_accepts(context: _Context, named: list[str]) -> list[str]:
    """Every attempt `--accept-changes` would accept, each with why it is not proven clean (all, not only `named`)."""
    from orchestrator.workflow.evaluated.attempts import accepted_attempt_lines, unproven_command_retries

    snapshot = context.snapshot
    every = [] if context.stored_program is None else unproven_command_retries(snapshot)
    listed = [*named, *(identity for identity in every if identity not in named)]
    return ["with --accept-changes, each of these unfinished steps is retried with its files as they are now:",
            *accepted_attempt_lines(snapshot, listed)]


_NOT_COMMITTED = {
    "pending": "step {} has an attempt that has not finished; resume settles it:",
    "failed": "step {} failed and has no commit to invalidate; resume runs it again:",
    "invalidated": "step {} was invalidated and has no active commit; resume runs it again:",
}
_LISTED_COMMITS = 20


def _not_committed(exc, context: _Context) -> list[str]:
    identity = getattr(exc, "identity", None) or str(exc)
    state = getattr(exc, "state", None)
    if state == "pending":
        return [_NOT_COMMITTED[state].format(identity), context.resume()]
    lines = ([_NOT_COMMITTED[state].format(identity), context.resume()] if state in _NOT_COMMITTED
             else [f"no step has the identity {identity}"])
    committed = list(getattr(exc, "committed", ()))
    if not committed:
        return [*lines, "this run has no committed step"]
    shown = committed[:_LISTED_COMMITS]
    more = [f"    ... and {len(committed) - len(shown)} more"] if len(committed) > len(shown) else []
    return [*lines, f"to run a committed step again instead, invalidate it ({_REPEAT_WARNING}); in order:",
            *(context.command("invalidate", context.run_id, item) for item in shown), *more]


def _coordinator_committed(exc, context: _Context) -> list[str]:
    names = ", ".join(getattr(exc, "coordinators", ())) or "unknown"
    return [f"the steps from this one on include a committed run reference or agent turn: {names}",
            *context.fresh_run("they cannot be invalidated; start a new run:")]


def _never_repeat_committed(exc, context: _Context) -> list[str]:
    steps = list(getattr(exc, "steps", ()))
    lines = [f"the steps from this one on include a committed step that must not be repeated: {', '.join(steps)}"]
    identity = getattr(exc, "identity", None)
    if steps and identity:      # the latest one has no never-repeat commit after it, so its own invalidate is admitted
        lines += ["to run them again, invalidate the latest of them explicitly:",
                  context.command("invalidate", context.run_id, steps[-1]),
                  "then repeat this invalidate (it names the next one, if any is left):",
                  context.command("invalidate", context.run_id, identity)]
    return lines + context.fresh_run("or start a new run, which performs every step again:")


def _result_root_changed(exc, context: _Context) -> list[str]:
    recorded = (context.header or {}).get("result_root")
    if recorded is None:
        return ["the run root differs from where this run was recorded"]
    parent = str(PurePosixPath(recorded).parent)
    flags = () if parent == ".orchestrate/runs" else ("--state-dir", parent)
    command = context.launcher + " " + " ".join(shlex.quote(w) for w in ("resume", context.run_id, *flags))
    workspace = getattr(exc, "recorded_workspace", None)
    if workspace is None:
        return [f"this run was recorded at {recorded} relative to its workspace, which the current run root does "
                "not name; from that workspace run:", COMMAND_INDENT + command]
    return [f"this run was recorded at {recorded} relative to its workspace {workspace}; run:",
            COMMAND_INDENT + in_workspace(workspace) + command]


def _run_ref_root_changed(exc, context: _Context) -> list[str]:
    recorded = (context.header or {}).get("run_ref_root")
    if recorded is None:
        return ["the run-reference root differs from the one this run recorded"]
    return [f"this run recorded the run-reference root {recorded}:",
            context.command("resume", context.run_id, "--run-ref-root", recorded)]


def _with_fresh_run(reason: str):
    return lambda exc, context: [reason, *context.fresh_run("start a new run instead:")]


def _not_repeatable(exc, context: _Context) -> list[str]:
    identity = getattr(exc, "identity", None) or "a step"
    if getattr(exc, "committed", False):            # a plan would cancel its commit (a token was given)
        return _invalidate_to_repeat(identity, context)
    return [f"{identity} declares that it must not be repeated, and its last attempt did not finish",
            "check whether that attempt took effect: a new run performs it again",
            *context.fresh_run("start a new run:")]


def _spend_cap_reached(exc, context: _Context) -> list[str]:
    higher = max(getattr(exc, "spent_usd", 0.0), getattr(exc, "cap_usd", 0.0)) * 2
    if higher <= 0:
        return ["no provider call started; to continue, resume without a cap:", context.resume()]
    return ["no provider call started; to continue, resume with a higher cap:",
            context.command("resume", context.run_id, "--max-cost-usd", f"{higher:.6g}")]


def _session_advanced(exc, context: _Context) -> list[str]:
    """A pending agent turn is reconciled by `resume` under the run's own program: with the source edited (a token
    was given), restore it first; otherwise the usual pointer, as before."""
    if getattr(exc, "program_edited", False):
        return [*_restore(context), "then edit again: resume prints a new plan"]
    return [_POINTER.format(code=exc.code)]


_POINTER = "about [{code}]: see \"Diagnostics\" in the CLI contract (specs/cli.md)"


_UNMETERED_FIX = {
    "template_unmetered": "bind the built-in name and start a new run with the cap",
    "model_unpriced": "set the step's `:model` to a model id the price table prices and start a new run with the cap",
    "step_uncapped": "a run reference, phased provider step or Codex /review cannot run under a cap",
    "attempt_unmetered": "an earlier attempt was cut off or has no complete priced usage, so the cap cannot be checked",
}


def _spend_cap_unmetered(exc, context: _Context) -> list[str]:
    cause = getattr(exc, "cause", None) or "unknown"
    fix = _UNMETERED_FIX.get(cause, "the cap prices only metered calls")
    return [f"cause {cause}: {fix}", "to continue this run without a cap:", context.resume()]


def _candidates(identities: list[str], snapshot) -> tuple[list[str], bool]:
    """`identities` in journal order of their commits, and whether that order is known (the memo was read)."""
    commits = getattr(snapshot, "active_commits", None)
    if commits is None:
        return sorted(identities), False
    return sorted(identities, key=lambda identity: (identity not in commits,
                                                     getattr(commits.get(identity), "offset", 0))), True


def _timeout_nonpositive(exc, context: _Context) -> list[str]:
    """`resume` would reach the same value. The value's dependencies include steps sequenced before the refused one
    (a serial map's earlier items), not only its data sources, so a route through them is a supposition."""
    lines = [f"{getattr(exc, 'identity', None) or 'the step'}: this step launched nothing"]
    producers = getattr(exc, "producers", None) or []
    fresh_reason = "when the timeout comes from an input, its :default included, start a new run with it corrected:"
    if producers:
        names, known = _candidates(producers, context.snapshot)
        named = names if len(names) <= 3 else names[:1]
        who = " or ".join(named) + ("" if len(names) <= 3 else " or a later step" if known else " or another step")
        order = "" if known else " (the journal could not be read, so their order is not known)"
        if not context.source_pinned:
            lines += [f"if the timeout comes from the result of {who}{order}: correct what that step reads, then "
                      f"invalidate it and resume ({_REPEAT_WARNING}):",
                      *(context.command("invalidate", context.run_id, name) for name in named), context.resume(),
                      "otherwise:"]
        else:
            protected = _unfinished_repeat_refusal(context)
            allowed = []
            blocked = []
            if protected is None:
                for name in names:
                    failure = _invalidation_refusal(context, name)
                    if failure is None:
                        allowed.append(name)
                        if len(names) > 3:
                            break
                    elif len(blocked) < 3:
                        blocked.append((name, failure))
            if protected is not None:
                lines += [f"retrying these candidates is blocked by [{protected.code}] {protected}"]
                fresh_reason = "starting a new run repeats every effect; check whether it took effect first:"
            else:
                if blocked:
                    lines += ["invalidation is blocked for these candidates:",
                              *(f"  {name}: [{getattr(reason, 'code', 'invalidate_not_committed')}] {reason}"
                                for name, reason in blocked)]
                if allowed:
                    allowed_who = (allowed[0] + " or a later step" if len(names) > 3 else " or ".join(allowed))
                    lines += [f"if the timeout comes from the result of {allowed_who}: correct what that step reads, then "
                              f"invalidate it and resume ({_REPEAT_WARNING}):",
                              *(context.command("invalidate", context.run_id, name) for name in allowed),
                              context.resume(), "otherwise:"]
                else:
                    fresh_reason = "starting a new run repeats every effect; check whether it took effect first:"
    source_fix = ("this run uses pinned source, so a checkout edit will not change the timeout; "
                  "start a new run with the corrected source value" if context.source_pinned else
                  "when it is written at or before the step in the source and is not an input's :default, edit it: "
                  "resume then prints the plan and its --accept-changes command")
    return [*lines,
            *context.fresh_run(fresh_reason),
            source_fix]


def _attempt_process_alive(exc, context: _Context) -> list[str]:
    """Design P2: the processes of each unfinished attempt, the command that stops them, then `resume`; where the
    platform cannot show them, a fresh run. An interactive task turn's surviving client adds its type command and
    its tmux server's `kill-server` before the `kill` (design provider_interactive_calls N11 P2)."""
    attempts = getattr(exc, "attempts", ())
    if any(pids is None for _identity, _attempt, pids in attempts):
        return ["this platform cannot show which processes of the run are still running, so resume cannot rule "
                "them out", *context.fresh_run("start a new run instead:")]
    every = [pid for _identity, _attempt, pids in attempts for pid in pids]
    then = getattr(exc, "then", ())
    terminals = getattr(exc, "terminals", ())
    return [*(f"step {identity} attempt {attempt}: processes {' '.join(map(str, pids))} are still running"
              for identity, attempt, pids in attempts),
            *(f"step {identity} attempt {attempt} runs its task turn in a terminal you can reach: {terminal.type}"
              for identity, attempt, terminal in terminals),
            "stop them, then run the command again:" if then else "stop them, then resume, which starts the next attempt:",
            *(COMMAND_INDENT + in_workspace(context.workspace) + terminal.stop
              for _identity, _attempt, terminal in terminals),
            COMMAND_INDENT + in_workspace(context.workspace) + "kill " + " ".join(map(str, every)),
            context.command(*then) if then else context.resume()]


def _frozen_changed(exc, context: _Context) -> list[str]:
    """A frozen entry differs from the run's baseline (restore it), or the program's frozen bindings do (a new run)."""
    digest = getattr(exc, "start_digest", None)
    restore = ([f"restore {exc.path} to what it was at the start of the run ({digest}), then resume:", context.resume()]
               if digest is not None else [])
    return [*restore, *context.fresh_run("or, to adopt an edited check, only if the edit is yours, start a new run:")]


def _unresolved_delivery(exc, context: _Context) -> list[str]:
    """A managed offer still lacks evidence. A new run repeats earlier effects."""
    lines = ["inspect the managed report and try resume to reconcile the original delivery",
             "if delivery remains unresolved, a fresh run repeats earlier effects"]
    return [*lines, *context.fresh_run("to start a fresh run, use this command")]


_RECOVERY = {
    "live_delivery_uncertain": _unresolved_delivery,
    "live_recovery_pending": _unresolved_delivery,
    "resume_program_changed": _program_changed,
    "resume_pinned_program_changed": _pinned_program_changed,
    "resume_inputs_changed": _inputs_changed,
    "effect_input_diverged": _effect_diverged,
    "invalidate_not_committed": _not_committed,
    "invalidate_coordinator_committed": _coordinator_committed,
    "invalidate_must_not_repeat_committed": _never_repeat_committed,
    "resume_result_root_changed": _result_root_changed,
    "resume_run_ref_root_changed": _run_ref_root_changed,
    "evaluated_execution_unavailable": _with_fresh_run("evaluated runs cannot be restarted in place"),
    "resume_request_missing": lambda exc, context: [
        "this run was recorded without a rebuild recipe, so it cannot be resumed; start it again with run"],
    "lexical_restore_pending_effect_unsafe": _not_repeatable,
    "invalidate_agent_session_advanced": _session_advanced,
    "spend_cap_reached": _spend_cap_reached,
    "spend_cap_unmetered": _spend_cap_unmetered,
    "provider_timeout_nonpositive": _timeout_nonpositive,
    "resume_attempt_process_alive": _attempt_process_alive,
    "frozen_closure_changed": _frozen_changed,
}
REFUSAL_CODES: tuple[str, ...] = tuple(_RECOVERY)


def recovery_lines(exc: Exception, *, run_id: str, launcher: str, workspace: str, state_dir: str | None,
                   header: Mapping[str, Any] | None = None, stored_program: Any = None,
                   snapshot: Any = None, plan: Any = None, authority: Any = None) -> list[str]:
    """What changed and which command continues; one pointer line for any other code; then the plan, if any.

    `snapshot` is the run's memo, read after the refusal was decided; without it no step is called committed.
    `plan` (computed read-only after the refusal was decided) is a `rebase.Plan` or the reason none can be accepted.
    """
    code = getattr(exc, "code", "resume_preflight_failed")
    context = _Context(run_id, launcher, workspace, state_dir, header, stored_program, snapshot, plan, authority)
    if getattr(exc, "change_in_force", None) is not None:
        return _in_force(exc, context)
    if getattr(exc, "pinned_configuration_changed", False):
        return _pinned_configuration_changed(exc, context)
    recover = _RECOVERY.get(code)
    if recover is None:
        return [_POINTER.format(code=code)]
    return recover(exc, context)


def _in_force(exc, context: _Context) -> list[str]:
    """A failure after an accepted plan's record was appended (window W4) or made durable: nothing was dispatched."""
    state = "may be" if exc.change_in_force == "may" else "is"
    runs_root = ["--runs-root", context.state_dir] if context.state_dir else []
    report = " ".join(shlex.quote(word) for word in ("report", "--run-id", context.run_id, *runs_root))
    return [f"the accepted change {state} in force; nothing was dispatched", "report lists the run's programs:",
            COMMAND_INDENT + in_workspace(context.workspace) + context.launcher + " " + report,
            "resume continues under the program in force:", context.resume()]


def plan_lines(context: _Context) -> list[str]:
    """The plan an acceptance would apply, then the command that accepts it; or why no plan can be accepted
    (design §6)."""
    plan = context.plan
    if isinstance(plan, Exception):
        return _no_plan(plan, context)
    return [("if accepted, this run continues under the edited program:" if plan.record == "rebased"
             else "if accepted, this run cancels from the changed step, as invalidate does:"),
            *_plan_body(plan), "to accept this plan:", context.resume(f"--accept-changes={plan.token}")]


def accepted_lines(plan) -> list[str]:
    """The plan an acceptance applied (printed once its record is durable)."""
    return [("accepted: this run continues under the edited program:" if plan.record == "rebased"
             else "accepted: this run cancels from the changed step, as invalidate does:"),
            *(line for line in _plan_body(plan) if not line.startswith("  question "))]


def _plan_body(plan) -> list[str]:
    costs = {identity: (cost, mark) for identity, cost, mark in plan.costs}
    return [*_plan_section("kept     ", [_id(entry) for entry in plan.kept], ""),
            *_plan_section("cancelled", [_id(entry) + _cost(costs, _id(entry)) for entry in plan.cancelled],
                           ", which run again when reached"),
            *_plan_section("retired  ", [_id(entry) for entry in plan.retired], ", unfinished attempts that are dropped",
                           noun="pending start"),
            f"  the cut is at {plan.cut_reason}" if plan.cut is not None else "  the cut: none, nothing is cancelled",
            "  asked again: " + (", ".join(plan.asked_again) or "none"),
            *(f"  question {identity} cannot be answered until the edit is accepted or the source restored"
              for identity in plan.waiting),
            *_retried(plan),
            "  runs first: " + (", ".join(plan.runs_first) or "nothing: the run is complete"),
            *(["  files that cancelled steps wrote in the workspace are not rolled back"] if plan.cancelled else [])]


def _cost(costs: Mapping[str, tuple[float | None, str]], identity: str) -> str:
    """A cancelled step's cost, marked as `report` marks it (`usage.usage_bound`)."""
    if identity not in costs:
        return ""
    cost, mark = costs[identity]
    return "   (provider cost unknown)" if cost is None else f"   (provider cost USD {mark}{cost:.6g})"


def _retried(plan) -> list[str]:
    """The unfinished command attempts the acceptance covers, each with why it is not proven clean."""
    lines = [f"    {identity}: {reason}, with its files as they are {'now' if evidence is not None else 'when it is reached'}"
             for (identity, _attempt, evidence), reason in zip(plan.unproven, plan.unproven_reasons)]
    return ["  unfinished steps retried:" + ("" if lines else " none"), *_capped(lines)]


def _id(entry) -> str:
    return entry.data["identity"]


def _capped(lines: list[str]) -> list[str]:
    shown = lines[:_LISTED_COMMITS]
    return [*shown, *([f"    ... and {len(lines) - len(shown)} more"] if len(lines) > len(shown) else [])]


def _plan_section(title: str, items: list[str], suffix: str, *, noun: str = "committed step") -> list[str]:
    if not items:
        return [f"  {title} none"]
    count = f"{len(items)} {noun}" + ("" if len(items) == 1 else "s")
    return [f"  {title} {count}{suffix}:", *_capped([f"    {item}" for item in items])]


def _no_plan(failure: Exception, context: _Context) -> list[str]:
    """The reason no plan is shown; a committed `must_not_repeat` step names the command that lets it repeat."""
    code = getattr(failure, "code", "resume_preflight_failed")
    lines = [f"no plan can be accepted: [{code}] {failure}"]
    if code == "lexical_restore_pending_effect_unsafe" and getattr(failure, "committed", False):
        lines += _invalidate_to_repeat(failure.identity, context)
    return lines


def _invalidate_to_repeat(identity: str, context: _Context) -> list[str]:
    return ["to let that step run again, invalidate it explicitly; resume then prints a new plan:",
            context.command("invalidate", context.run_id, identity)]
