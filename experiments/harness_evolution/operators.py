"""Semantic operators over a stage-style harness program's source, and crossover of two programs.

Each unary operator reads a module's source with the repository's reader and yields every mutation of its kind in
document order, as character-range edits (`experiments.mutants.operators.Mutation`, applied by its `apply`). Most edits
splice at node spans; an operator that regenerates a region (the candidate block, the tail, a wrapped stage value)
replaces that region's span with generated text laid out like the seeds. Nothing here compiles, runs or reads a file,
and the module holds no state.

Stage style (the kit's seeds). The entry `run ((task String) (repo String)) -> Outcome` has one `let*` body, the top
let*, whose bindings are the stages, followed by one tail expression. A `provider-result` has the role
`providers.<vendor>`, `:prompt (P :task task :repo repo :notes X)` and literal `:model`, `:effort`, `:timeout-sec`. The
stage that makes the change is the top binding `draft`, alone or closing a candidate block (`block`). On a source that
does not match the pattern an operator needs, the operator yields nothing.

Closed tables: `VENDORS`, `EFFORTS`, `TIMEOUTS`, `THRESHOLDS` live here; a caller may narrow them, never widen them.
Every operator here, and `crossover`, raises ValueError for a source holding a `:model` string literal outside
`VENDORS` (on first use: the operators are generators). `rounds` here replaces `experiments.mutants.operators.rounds`
(the same edit and the same bounds, 1 to 4): that one refuses any source holding `gpt-6-luna`, which its closed model
set predates.

An operator inserts the declarations its edit needs and the module lacks (`DECLARATIONS`, texts from the seeds) before
the entry `defworkflow`. No operator yields a mutation equal to its source, and none changes the module name, its
exports, the entry's parameters or a declaration the module has.

Depends on: `orchestrator.workflow_lisp.reader.read_sexpr_text`, the node types of `sexpr`, and
`experiments.mutants.operators` (`Mutation`, `apply`, and the reader helpers `_head`, `_lists`, `_operand`,
`_range`).
"""

import hashlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from experiments.mutants.operators import Mutation, _head, _lists, _operand, _range, apply
from orchestrator.workflow_lisp.reader import read_sexpr_text
from orchestrator.workflow_lisp.sexpr import IntAtom, ListExpr, SExpr, StringAtom, SymbolAtom

VENDORS = {"claude": ("claude-haiku-5-5", "claude-sonnet-5-5"), "codex": ("gpt-6-luna",)}
EFFORTS = ("low", "medium", "high")
TIMEOUTS = (600, 1200, 2400)
THRESHOLDS = (10, 20)
SELECTORS = ("first-passing", "last-passing")
ROUNDS = (1, 2, 3, 4)
SLOTS = "abc"
_MODELS = frozenset(model for models in VENDORS.values() for model in models)
_DRAFTS = ("draft", "draft-a", "draft-b", "draft-c")
_FILLS = "(:fills (task :text) (repo :text) (notes :text))"
_RECORDS = {"Plan": "(summary String) (steps String)", "Change": "(summary String) (detail String)",
            "Fix": "(summary String) (cause String)",
            "CheckReport": "(passed Bool) (failing List[String]) (excerpt String)",
            "Review": "(ok Bool) (findings String)", "Signal": "(files Int)"}
_PROMPTS = {
    "plan-prompt": ("Plan", r"Read the git repository at {repo} and plan the change below, without editing any "
                    r"file.\n\n{task}\n\n{notes}\n\nReport `summary`, one sentence, and `steps`, the plan: which files "
                    r"to change and what to do in each."),
    "repair-prompt": ("Fix", r"Work in the git repository at {repo} and nowhere else. Your change for the task below "
                      r"fails its check; fix the cause.\n\nTask: {task}\n\nCheck output:\n{notes}\n\nReport `summary`, "
                      r"one sentence, and `cause`, what was wrong."),
    "review-prompt": ("Review", r"Review the uncommitted change in the git repository at {repo} for the task below, "
                      r"without editing any file.\n\n{task}\n\n{notes}\n\nReport `ok`, whether the change does the "
                      r"task, and `findings`, what is missing or wrong."),
}
DECLARATIONS = {**{name: f"(defrecord {name} {fields})" for name, fields in _RECORDS.items()},
                **{name: f'(defprompt {name} {_FILLS} -> {returns}\n  "{body}")'
                   for name, (returns, body) in _PROMPTS.items()}}
"""Declaration texts an operator may insert, by name, with continuation lines indented relative to the form."""
SIGNAL = '(signal (command-result signal :argv ("python" "ws.py" "signal") :returns Signal))'


@dataclass(frozen=True)
class _Stage:
    """The entry workflow `run` of a stage-style module: its top let*'s binding pairs and their names, its tail, and
    the offset of the `)` that closes the binding list."""

    workflow: ListExpr
    bindings: tuple[ListExpr, ...]
    names: tuple[str, ...]
    tail: SExpr
    close: int


def _read(text: str) -> ListExpr:
    """The source read. Raises ValueError for a `:model` string literal outside `VENDORS`."""
    root = read_sexpr_text(text, source_path="<mutant>")
    outside = [(site.value, site.span.start.line, site.span.start.column) for form in _lists(root)
               if isinstance(site := _operand(form, ":model"), StringAtom) and site.value not in _MODELS]
    if outside:
        raise ValueError(f"the source holds a :model literal outside VENDORS, as (value, line, column): {outside}")
    return root


def _parse(text: str) -> tuple[ListExpr, "_Stage | None"]:
    """The source read (`_read`) and its stage, None when the entry is not in the stage style."""
    root = _read(text)
    entry = next((form for form in _lists(root) if _head(form) == "defworkflow" and len(form.items) > 2
                  and getattr(form.items[1], "value", None) == "run"), None)
    body = entry.items[-1] if entry else None
    if _head(body) != "let*" or len(body.items) != 3 or not isinstance(body.items[1], ListExpr):
        return root, None
    pairs = body.items[1].items
    if not pairs or not all(isinstance(pair, ListExpr) and len(pair.items) == 2
                            and isinstance(pair.items[0], SymbolAtom) for pair in pairs):
        return root, None
    names = tuple(pair.items[0].value for pair in pairs)
    return root, _Stage(entry, pairs, names, body.items[2], _range(body.items[1])[1] - 1)


# Layout: a "relative" text is a node's text with its later lines' indentation taken relative to the node's column.

def _column(text: str, offset: int) -> int:
    return offset - text.rfind("\n", 0, offset) - 1


def _dedent(segment: str, column: int) -> str:
    return "\n".join(line.removeprefix(" " * column) for line in segment.split("\n"))


def _placed(relative: str, column: int) -> str:
    return relative.replace("\n", "\n" + " " * column)


def _relative(text: str, node: SExpr) -> str:
    start, end = _range(node)
    return _dedent(text[start:end], _column(text, start))


def _binding(name: str, value: str, column: int) -> str:
    """A binding pair at `column` whose value is the relative text `value`."""
    return f"({name} {_placed(value, column + len(name) + 2)})"


def _call(role: str, prompt: str, notes: str, model: str, effort: str, timeout: int) -> str:
    """A `provider-result` (relative text); every argument but `timeout` is source text."""
    return (f"(provider-result {role} :prompt ({prompt} :task task :repo repo :notes {notes})\n"
            f"  :model {model} :effort {effort} :timeout-sec {timeout})")


def _variant(text: str, node: SExpr, changes: Sequence[tuple[SExpr, str]]) -> str:
    """The node's relative text with each `(part, replacement)` of `changes` (parts inside the node) spliced in."""
    start, end = _range(node)
    edits = tuple((low - start, high - start, new) for part, new in changes for low, high in [_range(part)])
    return _dedent(apply(text[start:end], Mutation("", "", edits)), _column(text, start))


# Reading calls, declarations and types.

def _calls(node: SExpr) -> list[ListExpr]:
    return [form for form in _lists(node) if _head(form) == "provider-result"]


def _prompt(call: ListExpr) -> str | None:
    """The head of a call's `:prompt` form."""
    form = _operand(call, ":prompt")
    return _head(form) if isinstance(form, ListExpr) else None


def _notes(call: ListExpr) -> SExpr | None:
    """The operand of `:notes` in a call's `:prompt` form."""
    form = _operand(call, ":prompt")
    return _operand(form, ":notes") if isinstance(form, ListExpr) else None


def _role(call: ListExpr) -> SymbolAtom | None:
    role = call.items[1] if len(call.items) > 1 else None
    return role if isinstance(role, SymbolAtom) and role.value.startswith("providers.") else None


def _vendor(call: ListExpr) -> str | None:
    role = _role(call)
    vendor = role.value.removeprefix("providers.") if role else None
    return vendor if vendor in VENDORS else None


def _implementer(text: str, root: ListExpr) -> tuple[str, str, str] | None:
    """Role, model and effort source texts of the first `implement` call, or None."""
    for call in _calls(root):
        parts = (_role(call), _operand(call, ":model"), _operand(call, ":effort"))
        if _prompt(call) == "implement" and None not in parts:
            return tuple(text[slice(*_range(part))] for part in parts)
    return None


def _declared(root: ListExpr) -> dict[str, ListExpr]:
    """The module's `defrecord`, `defprompt` and `defunion` forms by name, in document order."""
    return {form.items[1].value: form for form in _lists(root)
            if _head(form) in ("defrecord", "defprompt", "defunion") and len(form.items) > 1
            and isinstance(form.items[1], SymbolAtom)}


def _before_workflow(text: str, stage: _Stage, texts: Sequence[str]) -> tuple[tuple[int, int, str], ...]:
    """The edit inserting relative `texts` before the entry `defworkflow`, or none."""
    if not texts:
        return ()
    start = stage.workflow.span.start.offset
    column = _column(text, start)
    return ((start, start, "".join(_placed(item, column) + "\n\n" + " " * column for item in texts)),)


def _declare(text: str, root: ListExpr, stage: _Stage, names: Sequence[str]) -> tuple[tuple[int, int, str], ...]:
    """The edit inserting the `DECLARATIONS` among `names` that the module lacks."""
    have = _declared(root)
    return _before_workflow(text, stage, [DECLARATIONS[name] for name in names if name not in have])


def _returns(root: ListExpr) -> dict[str, str]:
    """Each prompt's declared return type, by prompt name."""
    found = {}
    for name, form in _declared(root).items():
        after = [b.value for a, b in zip(form.items, form.items[1:])
                 if getattr(a, "value", None) == "->" and isinstance(b, SymbolAtom)]
        if _head(form) == "defprompt" and after:
            found[name] = after[0]
    return found


def _string_fields(root: ListExpr) -> dict[str, list[str]]:
    """Each record's fields of type String, by record name."""
    return {name: [field.items[0].value for field in form.items[2:] if isinstance(field, ListExpr)
                   and len(field.items) == 2 and getattr(field.items[1], "value", None) == "String"]
            for name, form in _declared(root).items() if _head(form) == "defrecord"}


def _type(value: SExpr, prompts: dict[str, str]) -> str | None:
    """A binding value's result type: a call's prompt return type, a command's `:returns`, an `if`'s first branch's
    when that is a call or command form; else None."""
    head = _head(value)
    if head == "if" and len(value.items) > 2 and _head(value.items[2]) in ("provider-result", "command-result"):
        return _type(value.items[2], prompts)
    if head == "provider-result":
        return prompts.get(_prompt(value))
    returns = _operand(value, ":returns") if head == "command-result" else None
    return returns.value if isinstance(returns, SymbolAtom) else None


def _scoped(node: SExpr, scope: tuple) -> Iterator[tuple[ListExpr, tuple]]:
    """Each `provider-result` at or under `node`, in document order, with the `(name, value)` let* bindings that
    precede it lexically (outermost first)."""
    if not isinstance(node, ListExpr):
        return
    if _head(node) == "provider-result":
        yield node, scope
    if _head(node) != "let*" or len(node.items) < 2 or not isinstance(node.items[1], ListExpr):
        for item in node.items:
            yield from _scoped(item, scope)
        return
    bound = [(pair.items[0].value, pair.items[1]) for pair in node.items[1].items
             if isinstance(pair, ListExpr) and len(pair.items) == 2 and isinstance(pair.items[0], SymbolAtom)]
    for k, (_, value) in enumerate(bound):
        yield from _scoped(value, scope + tuple(bound[:k]))
    for item in node.items[2:]:
        yield from _scoped(item, scope + tuple(bound))


def _drop(stage: _Stage, names: Sequence[str]) -> tuple[tuple[int, int, str], ...]:
    """Edits deleting the named top bindings with the white space that separates them from their neighbours."""
    groups: list[list[int]] = []
    for index in sorted(stage.names.index(name) for name in names):
        if groups and groups[-1][1] == index - 1:
            groups[-1][1] = index
        else:
            groups.append([index, index])
    starts = [pair.span.start.offset for pair in stage.bindings]
    ends = [pair.span.end.offset for pair in stage.bindings]
    last = len(stage.bindings) - 1
    return tuple((starts[i], starts[j + 1], "") if j < last else (ends[i - 1], ends[j], "") if i else
                 (starts[i], ends[j], "") for i, j in groups)


# 1. setting

def _alternatives(call: ListExpr) -> list[tuple[str, tuple[tuple[int, int, str], ...]]]:
    vendor, model = _vendor(call), _operand(call, ":model")
    effort, timeout = _operand(call, ":effort"), _operand(call, ":timeout-sec")
    found = []
    if vendor and isinstance(model, StringAtom):
        found += [(f"model={m}", ((*_range(model), f'"{m}"'),)) for m in VENDORS[vendor] if m != model.value]
    if isinstance(effort, StringAtom):
        found += [(f"effort={e}", ((*_range(effort), f'"{e}"'),)) for e in EFFORTS if e != effort.value]
    if isinstance(timeout, IntAtom):
        found += [(f"timeout={t}", ((*_range(timeout), str(t)),)) for t in TIMEOUTS if t != timeout.value]
    if vendor and isinstance(model, StringAtom):
        found += [(f"vendor={v}:{m}", ((*_range(call.items[1]), f"providers.{v}"), (*_range(model), f'"{m}"')))
                  for v in VENDORS if v != vendor for m in VENDORS[v]]
    return found


def setting(text: str) -> Iterator[Mutation]:
    """One setting of one call.

    Input: a module's source. Edit, for `provider-result` number i (document order): its `:model` literal set to
    another model of its vendor (`site<i>.model=M`); its `:effort` literal to another of `EFFORTS` (`site<i>.effort=E`);
    its `:timeout-sec` integer to another of `TIMEOUTS` (`site<i>.timeout=T`); or its role set to another vendor of
    `VENDORS` together with `:model` set to each model of that vendor (`site<i>.vendor=V:M`).

    Must not produce: a value outside the tables; an edit of a name (an input) in those positions; a model or vendor
    change of a call whose role is not `providers.<vendor>` of `VENDORS`.
    """
    for number, call in enumerate(_calls(_read(text))):
        for label, edits in _alternatives(call):
            yield Mutation("setting", f"site{number}.{label}", edits)


# 3. context

def rounds(text: str) -> Iterator[Mutation]:
    """The bound of a repair loop: the integer literal after `:max` of one `loop/recur`, set to each other value of
    `ROUNDS`. Params `loop0=3` (the loop's number among the `loop/recur` forms). Never 0, never above 4, never a
    bound that is not a literal, never the cap of a map."""
    loops = [form for form in _lists(_read(text)) if _head(form) == "loop/recur"]
    for number, loop in enumerate(loops):
        bound = _operand(loop, ":max")
        if isinstance(bound, IntAtom):
            for n in ROUNDS:
                if n != bound.value:
                    yield Mutation("rounds", f"loop{number}={n}", ((*_range(bound), str(n)),))


def context(text: str) -> Iterator[Mutation]:
    """The one context slot of one call.

    Input: a module's source. Edit: the operand of `:notes` in the prompt form of `provider-result` number i replaced
    by `""` or by `B.f`, for every let* binding B (top or inner) that lexically precedes the call and whose value's
    result type (`_type`) is a record with a String field f. Parameters `site<i>.notes=B.f`, `site<i>.notes=`.

    Must not produce: a binding that is not in scope; a field that is not a String; an inserted `:notes`.
    """
    root = _read(text)
    prompts, records = _returns(root), _string_fields(root)
    for number, (call, scope) in enumerate(_scoped(root, ())):
        notes = _notes(call)
        if notes is None:
            continue
        options = dict.fromkeys(['""', *(f"{name}.{field}" for name, value in scope
                                         for field in records.get(_type(value, prompts), ()))])
        for option in options:
            if option != text[slice(*_range(notes))]:
                label = "" if option == '""' else option
                yield Mutation("context", f"site{number}.notes={label}", ((*_range(notes), option),))


# 4. plan

def _draft_start(stage: _Stage) -> int | None:
    """Where the draft stage begins: the candidate block's `base`, else the first `draft-a` or `draft` binding."""
    index = next((k for k, name in enumerate(stage.names) if name in ("base", "draft-a", "draft")), None)
    return None if index is None else stage.bindings[index].span.start.offset


def _plan_notes(root: ListExpr, stage: _Stage) -> tuple[tuple[int, int, str], ...]:
    """Edits setting every `:notes plan.<field>` outside the `plan` binding to `""`."""
    low, high = _range(stage.bindings[stage.names.index("plan")])
    return tuple((*_range(notes), '""') for call in _calls(root) if isinstance(notes := _notes(call), SymbolAtom)
                 and notes.value.startswith("plan.") and not low <= notes.span.start.offset < high)


def plan(text: str) -> Iterator[Mutation]:
    """A planning stage, added or removed.

    Input: a module's source in the stage style. Edit (`add`, when no top binding `plan`): a binding `plan` calling
    `plan-prompt` with `:notes ""`, role, model and effort of the first `implement` call and `:timeout-sec 1200`,
    inserted before the draft stage (`_draft_start`), and `:notes` of every `implement` call in the draft stage(s)
    (`draft`, `draft-a` to `draft-c`) that holds `""` set to `plan.steps`; `Plan` and `plan-prompt` declared when
    missing. Edit (`remove`, when there is a top binding `plan`): that binding deleted and every `:notes plan.<field>`
    set to `""`.

    Must not produce: a plan when the module has no `implement` call or no draft stage; a change to a declaration.
    """
    root, stage = _parse(text)
    if stage is None:
        return
    if "plan" in stage.names:
        yield Mutation("plan", "remove", _drop(stage, ("plan",)) + _plan_notes(root, stage))
        return
    implementer, start = _implementer(text, root), _draft_start(stage)
    if implementer is None or start is None:
        return
    role, model, effort = implementer
    column = _column(text, start)
    binding = _binding("plan", _call(role, "plan-prompt", '""', model, effort, 1200), column)
    calls = [form for pair, name in zip(stage.bindings, stage.names) if name in _DRAFTS
             for form in _calls(pair.items[1]) if _prompt(form) == "implement"]
    notes = tuple((*_range(note), "plan.steps") for note in map(_notes, calls)
                  if isinstance(note, StringAtom) and note.value == "")
    yield Mutation("plan", "add", (*_declare(text, root, stage, ("Plan", "plan-prompt")),
                                   (start, start, binding + "\n" + " " * column), *notes))


# 5. review

def review(text: str) -> Iterator[Mutation]:
    """A review and a revision, added or removed.

    Input: a module's source in the stage style. Edit (`add=V:M`, when no top binding `review` and there is a top
    binding `draft`): appended to the top bindings, `review`, a `review-prompt` call of role `providers.V` and model M
    on `draft.detail` at effort `medium` and `:timeout-sec 1200`, and `revise`, which keeps `draft` when `review.ok`
    and otherwise calls `implement` on `review.findings` with the first `implement` call's role, model and effort and
    `:timeout-sec 2400`; one mutation per (V, M) of `VENDORS`; `Review` and `review-prompt` declared when missing.
    Edit (`remove`, when top bindings `review` and `revise` exist): both deleted.

    Must not produce: a review without a `draft` binding or an `implement` call; a change to the tail.
    """
    root, stage = _parse(text)
    if stage is None:
        return
    if "review" in stage.names:
        if "revise" in stage.names:
            yield Mutation("review", "remove", _drop(stage, ("review", "revise")))
        return
    implementer = _implementer(text, root)
    if implementer is None or "draft" not in stage.names:
        return
    role, model, effort = implementer
    end, column = stage.bindings[-1].span.end.offset, _column(text, stage.bindings[-1].span.start.offset)
    fix = _call(role, "implement", "review.findings", model, effort, 2400)
    revise = _binding("revise", "(if review.ok draft\n  " + _placed(fix, 2) + ")", column)
    declare, gap = _declare(text, root, stage, ("Review", "review-prompt")), "\n" + " " * column
    for vendor, models in VENDORS.items():
        for m in models:
            check = _call(f"providers.{vendor}", "review-prompt", "draft.detail", f'"{m}"', '"medium"', 1200)
            yield Mutation("review", f"add={vendor}:{m}",
                           (*declare, (end, end, gap + _binding("review", check, column) + gap + revise)))


# 6. check_repair

def _loop(summary: str, role: str, model: str, effort: str) -> str:
    """The check-and-repair loop of `plan_check_repair.orc` with `:max 2` (relative text)."""
    return "\n".join((
        "(loop/recur :max 2",
        f"  :state (loop-state (summary String {summary}))",
        '  :on-exhausted (variant Outcome BLOCKED :reason "round limit reached; the last repair was not checked")',
        "  (fn (state)",
        '    (let* ((report (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport)))',
        "      (if report.passed",
        "        (done (variant Outcome DONE :summary state.summary))",
        f"        (let* ((repair (provider-result {role}",
        "                         :prompt (repair-prompt :task task :repo repo :notes report.excerpt)",
        f"                         :model {model} :effort {effort} :timeout-sec 2400)))",
        "          (continue (loop-state :like state :summary repair.summary)))))))"))


def _is_done(tail: SExpr) -> bool:
    """The tail is the plain `(variant Outcome DONE :summary X)`."""
    return (_head(tail) == "variant" and len(tail.items) == 5
            and [getattr(item, "value", None) for item in tail.items[1:4]] == ["Outcome", "DONE", ":summary"])


def _is_repair_loop(tail: SExpr) -> bool:
    """The tail is a `loop/recur` that runs `dev-check` and calls `repair-prompt`."""
    checks = [form for form in _lists(tail) if _head(form) == "command-result"
              and [getattr(item, "value", None) for item in form.items[1:2]] == ["dev-check"]]
    return _head(tail) == "loop/recur" and bool(checks) and any(_prompt(c) == "repair-prompt" for c in _calls(tail))


def check_repair(text: str) -> Iterator[Mutation]:
    """The visible check and repair loop, added or removed.

    Input: a module's source in the stage style. Edit (`add`, when the tail is the plain `(variant Outcome DONE
    :summary X)`): the tail replaced by the loop of `plan_check_repair.orc` with `:max 2`, the state's summary seeded
    from X and the repair call's role, model and effort copied from the first `implement` call; `Fix`, `CheckReport`
    and `repair-prompt` declared when missing. Edit (`remove`, when the tail is such a loop): the tail replaced by
    `(variant Outcome DONE :summary draft.summary)`.

    Must not produce: an edit of a tail of any other shape; a change to the top bindings.
    """
    root, stage = _parse(text)
    if stage is None:
        return
    tail = stage.tail
    if _is_done(tail):
        implementer = _implementer(text, root)
        if implementer is not None:
            loop = _loop(text[slice(*_range(tail.items[4]))], *implementer)
            declare = _declare(text, root, stage, ("Fix", "CheckReport", "repair-prompt"))
            yield Mutation("check_repair", "add",
                           (*declare, (*_range(tail), _placed(loop, _column(text, tail.span.start.offset)))))
    elif _is_repair_loop(tail):
        yield Mutation("check_repair", "remove", ((*_range(tail), "(variant Outcome DONE :summary draft.summary)"),))


# 7. candidates and 8. selector

def _choose(order: str) -> str:
    """The winner: the first slot of `order` whose check passed, else the last of `order`."""
    head = order[0]
    return f'"{head}"' if len(order) == 1 else f'(if check-{head}.passed "{head}" {_choose(order[1:])})'


def _pick(slots: str) -> str:
    """The candidate the winner names."""
    head = slots[0]
    return f"draft-{head}" if len(slots) == 1 else f'(if (= winner "{head}") draft-{head} {_pick(slots[1:])})'


def block(values: Sequence[str], selector: str, column: int = 11) -> str:
    """The candidate block of a top let* for 1 to 3 candidate values (relative texts), as source text whose first
    line starts at `column` and whose bindings are one per line at that column.

    One value: `(draft V)`. Two or three: `base` saves the tree; per slot S (a, b, c) `draft-S` is the candidate,
    `check-S` runs the visible check, `keep-S` saves the tree, and between slots `back-S` restores `base`; `winner`
    names a slot by `selector` (`first-passing`: the first slot whose check passed, else the last; `last-passing`:
    the last slot whose check passed, else the first); `chosen` restores the winner's tree; `draft` is the winner's
    candidate. Raises ValueError for another count of values or another selector.
    """
    if not 1 <= len(values) <= len(SLOTS) or selector not in SELECTORS:
        raise ValueError(f"block: {len(values)} candidates (1 to {len(SLOTS)}), selector {selector!r} ({SELECTORS})")
    if len(values) == 1:
        return _binding("draft", values[0], column)
    slots = SLOTS[:len(values)]
    rows = ['(base (command-result save :argv ("python" "ws.py" "save" "base") :returns String))']
    for n, (slot, value) in enumerate(zip(slots, values)):
        if n:
            rows.append(f'(back-{slots[n - 1]} (command-result restore :argv ("python" "ws.py" "restore" "base") '
                        ':returns String))')
        rows += [_binding(f"draft-{slot}", value, column),
                 f'(check-{slot} (command-result dev-check :argv ("python" "dev_check.py") :returns CheckReport))',
                 f'(keep-{slot} (command-result save :argv ("python" "ws.py" "save" "{slot}") :returns String))']
    order = slots if selector == "first-passing" else slots[::-1]
    rows += [f"(winner {_choose(order)})",
             '(chosen (command-result restore :argv ("python" "ws.py" "restore" winner) :returns String))',
             f"(draft {_pick(slots)})"]
    return ("\n" + " " * column).join(rows)


def _block(text: str, stage: _Stage) -> tuple[int, int, list[SExpr], str, int] | None:
    """The top let*'s candidate block as (start, end, candidate value nodes, selector, column), or None.

    A block is the binding `draft` whose value is a `provider-result`, or the bindings from `base` to `draft` when
    their text is exactly `block` of their `draft-S` values for one of the selectors."""
    if "draft" not in stage.names:
        return None
    end_index = stage.names.index("draft")
    draft = stage.bindings[end_index]
    if _head(draft.items[1]) == "provider-result":
        start, end = _range(draft)
        return start, end, [draft.items[1]], SELECTORS[0], _column(text, start)
    if "base" not in stage.names[:end_index]:
        return None
    first = stage.names.index("base")
    nodes = [pair.items[1] for pair, name in zip(stage.bindings[first:end_index], stage.names[first:end_index])
             if name in _DRAFTS]
    start, end = stage.bindings[first].span.start.offset, draft.span.end.offset
    values, column = [_relative(text, node) for node in nodes], _column(text, start)
    for selector in SELECTORS:
        if 2 <= len(values) <= len(SLOTS) and text[start:end] == block(values, selector, column):
            return start, end, nodes, selector, column
    return None


def candidate_block(text: str) -> tuple[int, int, list[str], str] | None:
    """The candidate block of a stage-style source as (start, end, candidate values as relative texts, selector), or
    None. Raises ValueError as every operator does."""
    root, stage = _parse(text)
    found = _block(text, stage) if stage else None
    return None if found is None else (found[0], found[1], [_relative(text, node) for node in found[2]], found[3])


def _grown(text: str, call: SExpr) -> list[tuple[str, str]]:
    """The first candidate with its role and `:model` set to each (vendor, model) of `VENDORS`, as (label, text)."""
    role, model = (_role(call), _operand(call, ":model")) if _head(call) == "provider-result" else (None, None)
    if role is None or model is None:
        return []
    return [(f"{vendor}:{m}", _variant(text, call, ((role, f"providers.{vendor}"), (model, f'"{m}"'))))
            for vendor, models in VENDORS.items() for m in models]


def candidates(text: str) -> Iterator[Mutation]:
    """One candidate more or fewer.

    Input: a module's source with a candidate block (`_block`). Edit: the block regenerated by `block` with its
    selector (`first-passing` for one candidate) from the candidate list grown by one (1 to 2, 2 to 3), the new
    candidate being the first candidate's form with its role and `:model` set to each (vendor, model) of `VENDORS`
    (`add=V:M`; the same model twice is allowed; `CheckReport` declared when missing), or shrunk by dropping slot S
    (`drop=S`; 2 to 1 gives `(draft V)`).

    Must not produce: more than three candidates or none; a block in another shape; a change outside the block but a
    declaration.
    """
    root, stage = _parse(text)
    found = _block(text, stage) if stage else None
    if found is None:
        return
    start, end, nodes, current, column = found
    values = [_relative(text, node) for node in nodes]
    if len(values) < len(SLOTS):
        declare = _declare(text, root, stage, ("CheckReport",))
        for label, value in _grown(text, nodes[0]):
            grown = block([*values, value], current, column)
            yield Mutation("candidates", f"add={label}", (*declare, (start, end, grown)))
    for n in range(len(values) if len(values) > 1 else 0):
        rest = values[:n] + values[n + 1:]
        yield Mutation("candidates", f"drop={SLOTS[n]}", ((start, end, block(rest, current, column)),))


def selector(text: str) -> Iterator[Mutation]:
    """The other selection rule.

    Input: a module's source with a candidate block of two or three candidates. Edit: the block regenerated by
    `block` with the other selector (`first-passing` or `last-passing`, the params).

    Must not produce: a change to a candidate; an edit of a block of one candidate.
    """
    root, stage = _parse(text)
    found = _block(text, stage) if stage else None
    if found is None or len(found[2]) < 2:
        return
    start, end, nodes, current, column = found
    other = SELECTORS[1 - SELECTORS.index(current)]
    yield Mutation("selector", other, ((start, end, block([_relative(text, node) for node in nodes], other, column)),))


# 9. route

def _routes(text: str, call: ListExpr) -> list[tuple[str, str]]:
    """The call with one setting changed, as (label, relative text): each other model of its vendor; effort `high`."""
    vendor, model, effort = _vendor(call), _operand(call, ":model"), _operand(call, ":effort")
    found = []
    if vendor and isinstance(model, StringAtom):
        found += [(f"model={m}", _variant(text, call, ((model, f'"{m}"'),)))
                  for m in VENDORS[vendor] if m != model.value]
    if isinstance(effort, StringAtom) and effort.value != "high":
        found.append(("effort=high", _variant(text, call, ((effort, '"high"'),))))
    return found


def route(text: str) -> Iterator[Mutation]:
    """A route on the size of the task.

    Input: a module's source in the stage style without a top binding `signal`. Edit: `SIGNAL` inserted as the first
    top binding (`Signal` declared when missing) and ONE top binding's value X, a `provider-result`, wrapped as
    `(if (> signal.files K) Y X)`, Y being X with one setting changed (`_routes`); one mutation per (binding, K of
    `THRESHOLDS`, Y). Params `<binding>.files><K>.<setting>=<value>`.

    Must not produce: a wrap of a value that is not a plain `provider-result`; a second `signal`.
    """
    root, stage = _parse(text)
    if stage is None or "signal" in stage.names:
        return
    first = stage.bindings[0].span.start.offset
    column = _column(text, first)
    inserted = (*_declare(text, root, stage, ("Signal",)), (first, first, SIGNAL + "\n" + " " * column))
    for pair, name in zip(stage.bindings, stage.names):
        value = pair.items[1]
        if _head(value) != "provider-result":
            continue
        at, plain = _column(text, value.span.start.offset), _placed(_relative(text, value), 4)
        for k in THRESHOLDS:
            for label, other in _routes(text, value):
                wrapped = f"(if (> signal.files {k})\n    {_placed(other, 4)}\n    {plain})"
                edit = (*_range(value), _placed(wrapped, at))
                yield Mutation("route", f"{name}.files>{k}.{label}", (*inserted, edit))


# 10. crossover

def crossover(a: str, b: str) -> Mutation | None:
    """A child of two programs, as a mutation of `a` with one edit replacing its whole text.

    The child has a's text with: b's `defrecord`/`defprompt`/`defunion` forms whose names a lacks inserted before a's
    entry `defworkflow`; a's top bindings after its binding `draft` replaced by b's top bindings after its `draft`;
    a's tail replaced by b's tail. Module name, exports and everything up to a's `draft` are a's. Params `x` and the
    first 8 hexadecimal digits of the SHA-256 of b (UTF-8). None when either lacks a top binding `draft` (or is not in
    the stage style) or the child equals a. Raises ValueError for a `:model` literal outside `VENDORS` in either.
    """
    root_a, stage_a = _parse(a)
    root_b, stage_b = _parse(b)
    if stage_a is None or stage_b is None or "draft" not in stage_a.names or "draft" not in stage_b.names:
        return None
    draft_a = stage_a.bindings[stage_a.names.index("draft")]
    draft_b = stage_b.bindings[stage_b.names.index("draft")]
    have = _declared(root_a)
    declarations = [_relative(b, form) for name, form in _declared(root_b).items() if name not in have]
    after_b = _dedent(b[draft_b.span.end.offset:stage_b.close], _column(b, draft_b.span.start.offset))
    tail = _placed(_relative(b, stage_b.tail), _column(a, stage_a.tail.span.start.offset))
    edits = (*_before_workflow(a, stage_a, declarations),
             (draft_a.span.end.offset, stage_a.close, _placed(after_b, _column(a, draft_a.span.start.offset))),
             (*_range(stage_a.tail), tail))
    child = apply(a, Mutation("crossover", "", edits))
    if child == a:
        return None
    return Mutation("crossover", "x" + hashlib.sha256(b.encode("utf-8")).hexdigest()[:8], ((0, len(a), child),))


OPERATORS: dict[str, Callable[[str], Iterator[Mutation]]] = {
    "setting": setting, "rounds": rounds, "context": context, "plan": plan, "review": review,
    "check_repair": check_repair, "candidates": candidates, "selector": selector, "route": route}
"""The nine unary operators; each yields every mutation of its kind of one source, in document order."""
