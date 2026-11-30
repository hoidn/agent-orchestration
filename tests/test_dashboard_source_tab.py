"""The run page's Source tab (plan docs/plans/2026-11-30-dashboard-source-tab-plan.md): the `.orc` file of the selected
step's form, coloured, that form marked, each run site's head linking its latest step. Runs come from the real
compiler and runtime with Python command stand-ins; pages are read through `DashboardApp.handle`."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import pytest

from orchestrator.dashboard.preview import DASHBOARD_CSP
from orchestrator.dashboard.scanner import RunScanner
from orchestrator.dashboard.server import DashboardApp
from orchestrator.dashboard.source_view import lex
from orchestrator.workflow_lisp.compiler import _builtin_stdlib_source_root
from tests.dashboard_html import panel, refreshes, source, step_rows, step_sites, walk
from tests.test_dashboard_pages import held  # noqa: F401 - the live stand-in run fixture
from tests.test_workflow_evaluated_edit_resume_accept import accept_command
from tests.test_workflow_evaluated_invalidate import _tree_bytes
from tests.workflow_inprocess_cli_helpers import cli_inprocess

STEP = '''import json, os, sys
from pathlib import Path
arg = sys.argv[2]
Path(os.environ["ORCHESTRATOR_OUTPUT_BUNDLE_PATH"]).write_text(json.dumps(int(arg) + 1 if arg.isdigit() else 0))
'''
MAIN = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule main) (import helper :as h) (export run)
  ; <script>alert(1)</script> & co: a step, a loop, a map, a call into helper
  (defworkflow run ((n Int :default 0)) -> Int
    (let* ((pre (command-result step ; a ( in a comment
                  :argv ("python" "t.py" "pre)" n) :returns Int))
           (acc (loop/recur ((s pre)) :max 2 :on-exhausted s
                  (let* ((a (command-result step :argv ("python" "t.py" "a" s) :returns Int)))
                    (if (> a 100) (done a) (continue a)))))
           (each (list/map-effect ((x (list "d1" "d2"))) :max 2 :parallel 1 :workspace x
                   (command-result mapped :argv ("python" "../t.py" "m" x) :returns Int)))
           (c (h.twice acc)))
      (if (> c 1000)
        (command-result step :argv ("python" "t.py" "never" c) :returns Int)
        c))))
'''
HELPER = '''(workflow-lisp (:language "0.1") (:target-dsl "2.40")
  (defmodule helper) (export twice)
  (defproc twice ((x Int)) -> Int
    (let* ((u (command-result step :argv ("python" "t.py" "u" x) :returns Int)))
      u)))
'''
COMMANDS = {"step": {"stable_command": ["python", "t.py"], "closure": ["t.py"]},
            "mapped": {"stable_command": ["python", "../t.py"], "closure": []}}
# The selected form of each step, by the identity's ending: (file, its first line's text from the form on, its text).
PRE = '(command-result step ; a ( in a comment\n:argv ("python" "t.py" "pre)" n) :returns Int)'
LOOP = '(command-result step :argv ("python" "t.py" "a" s) :returns Int)'
MAP = '(command-result mapped :argv ("python" "../t.py" "m" x) :returns Int)'
CALL = '(command-result step :argv ("python" "t.py" "u" x) :returns Int)'
FORMS = {" / pre": ("main.orc", PRE), "loop:s[1] / a": ("main.orc", LOOP), "loop:s[2] / a": ("main.orc", LOOP),
         "par-map:x[0] / #1": ("main.orc", MAP), "par-map:x[1] / #1": ("main.orc", MAP), " / u": ("helper.orc", CALL)}


def _workspace(root: Path, *, main: str = MAIN, helper: str = HELPER, step: str = STEP, code: int = 0) -> Path:
    """A run of `main` (exit status `code`), its files written byte for byte."""
    root.mkdir(parents=True, exist_ok=True)
    for name, text in (("t.py", step), ("main.orc", main), ("helper.orc", helper), ("commands.json", json.dumps(COMMANDS))):
        (root / name).write_bytes(text.encode("utf-8"))
    for name in ("d1", "d2"):
        (root / name).mkdir()
    done = cli_inprocess(root, "run", "main.orc", "--command-boundaries-file", "commands.json")
    assert done.returncode == code, done.stderr
    return root


@pytest.fixture(scope="module")
def looped(tmp_path_factory):
    """A completed run of `MAIN` (read only by the tests that take it)."""
    return _workspace(tmp_path_factory.mktemp("looped") / "ws")


def _run(root: Path) -> str:
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    return f"/runs/w0/{run_root.name}"


def _get(root: Path, step: str | None = None, tab: str = "source") -> str:
    target = _run(root) + (f"?step={quote(step, safe='')}&tab={tab}" if step else f"?tab={tab}")
    response = DashboardApp(RunScanner([root])).handle("GET", target)
    assert response.status == 200, response.body
    return response.body.decode()


def _identity(root: Path, ending: str) -> str:
    return next(row["name"] for row in step_rows(_get(root, tab="activity")) if row["name"].endswith(ending))


def _position(text: str, form: str) -> tuple[int, int]:
    """(line, column) from 1 of the first line of `form` in `text`."""
    before = text[:text.index(form.split("\n", 1)[0])]
    return before.count("\n") + 1, len(before) - before.rfind("\n")


def _selected(page: str) -> dict:
    (form,) = [form for form in source(page)["forms"].values() if "selected" in form["classes"]]
    return form


# Task 1: step to form

@pytest.mark.parametrize("ending", list(FORMS))
def test_each_step_marks_its_form_from_its_start_to_its_closing_parenthesis(looped, ending):
    name, form = FORMS[ending]
    page = _get(looped, _identity(looped, ending))
    text = (looped / name).read_text()
    selected = _selected(page)
    assert (source(page)["lines"], selected["start"], selected["text"], selected["anchor"]) == (
        dict(enumerate(text.splitlines(), 1)), _position(text, form), form, True)


def test_a_step_without_a_recorded_position_shows_the_entry_file_unmarked(tmp_path):
    root = _workspace(tmp_path / "ws")
    program = next((root / ".orchestrate" / "runs").iterdir()) / "closed_program.json"
    tree = json.loads(program.read_text())
    tree["body"]["value"].pop("@")      # the `pre` perform node: its provenance is not part of the program digest
    program.write_text(json.dumps(tree, sort_keys=True, separators=(",", ":")) + "\n")
    facts = source(_get(root, _identity(root, " / pre")))
    assert (len(facts["notes"]), facts["lines"][4].strip().startswith("(defworkflow run"),
            any("selected" in form["classes"] for form in facts["forms"].values())) == (1, True, False)


# Task 2: the tab and its links

def test_source_is_a_tab_and_the_step_list_keeps_it_with_the_fragment(looped):
    page = _get(looped, _identity(looped, " / pre"))
    links = [row["href"] for row in step_rows(page)]
    assert (panel(page)["selected"], panel(page)["tabs"]["Source"].endswith("&tab=source#form"),
            all(link.endswith("&tab=source#form") for link in links)) == ("Source", True, True)


def test_a_site_s_head_links_its_latest_step_and_a_site_not_run_has_no_link(looped):
    forms = source(_get(looped, _identity(looped, " / pre")))["forms"]
    by_text = {form["text"]: form for form in forms.values()}
    never = next(form for text, form in by_text.items() if '"never"' in text)
    latest = by_text[LOOP]["href"].split("?step=", 1)[1]
    assert (latest == quote(_identity(looped, "loop:s[2] / a"), safe="") + "&tab=source#form",
            never["href"], "not-run" in never["classes"], "is-completed" in by_text[LOOP]["classes"]) == (
        True, None, True, True)


def test_each_site_that_has_run_has_hover_rules_naming_its_step_rows(looped):
    page = _get(looped, _identity(looped, "par-map:x[0] / #1"))
    facts, sites = source(page), step_sites(page)
    run_sites = {site for identity, site in sites.items() if site}
    map_site = sites[_identity(looped, "par-map:x[0] / #1")]
    assert (sorted(facts["hover"]) == sorted(run_sites), sites[_identity(looped, "par-map:x[1] / #1")] == map_site,
            len(run_sites)) == (True, True, 3)


def test_the_other_tabs_carry_no_site_classes(looped):
    assert set(step_sites(_get(looped, _identity(looped, " / pre"), tab="activity")).values()) == {""}


def test_a_running_run_s_source_tab_marks_sites_not_yet_run_and_reloads(held):
    kit, run_root = held
    response = DashboardApp(RunScanner([kit.ws])).handle("GET", f"/runs/w0/{run_root.name}?tab=source")
    page = response.body.decode()
    forms = list(source(page)["forms"].values())
    (selected,) = [form for form in forms if "selected" in form["classes"]]
    assert (response.status, refreshes(page), "is-running" in selected["classes"], "not-run" in forms[-1]["classes"]) == (
        200, True, True, True)


def test_a_failed_step_s_form_is_marked_failed(tmp_path):
    root = _workspace(tmp_path / "ws", step=STEP.replace("arg = sys.argv[2]\n", "arg = sys.argv[2]\nif sys.argv[1] == 'u':\n    sys.exit(3)\n"),
                      code=1)
    assert "is-failed" in _selected(_get(root))["classes"]


def test_a_crlf_tab_indented_source_marks_each_form_where_the_reader_puts_it(tmp_path):
    main = MAIN.replace("  ", "\t").replace("\n", "\r\n")
    root = _workspace(tmp_path / "ws", main=main, helper=HELPER.replace("\n", "\r\n"))
    text = main.replace("\r\n", "\n")
    selected = _selected(_get(root, _identity(root, "loop:s[2] / a")))
    assert (selected["start"], selected["text"]) == (_position(text, LOOP), LOOP)


# Task 7 of the revision: walking the steps in page order

def test_the_walk_links_keep_the_tab_and_stop_at_the_ends(looped):
    order = [row["name"] for row in step_rows(_get(looped, tab="activity"))]
    walks = [walk(_get(looped, order[index])) for index in (0, 2, len(order) - 1)]
    href = [quote(name, safe="") + "&tab=source#form" for name in order]
    ends = [(None if step["previous"] is None else step["previous"].split("?step=", 1)[1],
             None if step["next"] is None else step["next"].split("?step=", 1)[1], step["position"].split(" · ")[0])
            for step in walks]
    assert ends == [(None, href[1], f"1 of {len(order)}"), (href[1], href[3], f"3 of {len(order)}"),
                    (href[-2], None, f"{len(order)} of {len(order)}")]


# A rebased run: each row is read in the program that ran it

def test_a_step_of_a_later_program_is_marked_in_the_edited_file(tmp_path):
    root = _workspace(tmp_path / "ws")
    new = '(command-result step :argv ("python" "t.py" "extra" n) :returns Int)'
    text = MAIN.replace("           (acc ", f"           (extra {new})\n           (acc ", 1)
    (root / "main.orc").write_text(text)
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    refused = cli_inprocess(root, "resume", run_root.name)
    assert refused.returncode == 2, refused.stderr
    accepted = cli_inprocess(root, *accept_command(refused.stderr))
    assert accepted.returncode == 0, accepted.stderr
    later, earlier = source(_get(root, _identity(root, " / extra"))), source(_get(root, _identity(root, " / pre")))
    (selected,) = [form for form in later["forms"].values() if "selected" in form["classes"]]
    assert ((selected["start"], selected["text"]), len(later["notes"]), earlier["forms"], len(earlier["notes"])) == (
        (_position(text, new), new), 1, {}, 1)


# Task 3: confinement and staleness

def _edit_span(root: Path, new_path: str, *, line: int = 1, column: int = 1) -> None:
    """Point the `pre` node's span at `new_path` (written into the JSON text as it is given); provenance is outside the
    program digest, so the run still loads."""
    program = next((root / ".orchestrate" / "runs").iterdir()) / "closed_program.json"
    text = program.read_text()
    old = f"{root.resolve() / 'main.orc'}:5:17"
    assert old in text
    program.write_text(text.replace(old, f"{new_path}:{line}:{column}"))


def test_a_span_outside_the_workspace_is_named_and_not_read(tmp_path):
    root = _workspace(tmp_path / "ws")
    _edit_span(root, "/etc/hostname")
    facts = source(_get(root, _identity(root, " / pre")))
    assert (facts["lines"], any("/etc/hostname" in note and "not read" in note for note in facts["notes"])) == ({}, True)


def test_a_symbolic_link_out_of_the_workspace_is_not_followed(tmp_path):
    root = _workspace(tmp_path / "ws")
    (tmp_path / "secret.orc").write_text("(secret-text)\n")
    (root / "link.orc").symlink_to(tmp_path / "secret.orc")
    _edit_span(root, str(root / "link.orc"))
    page = _get(root, _identity(root, " / pre"))
    assert ("secret-text" in page, any("not read" in note for note in source(page)["notes"])) == (False, True)


def test_a_changed_entry_file_is_shown_without_marks_and_says_so(tmp_path):
    root = _workspace(tmp_path / "ws")
    with (root / "main.orc").open("a") as handle:
        handle.write("; edited after the run\n")
    facts = source(_get(root, _identity(root, " / pre")))
    assert (len(facts["notes"]), facts["forms"], facts["lines"][16]) == (1, {}, "; edited after the run")


def test_an_imported_file_says_its_text_is_the_current_file_s(looped):
    facts = source(_get(looped, _identity(looped, " / u")))
    assert (len(facts["notes"]), len(facts["forms"])) == (1, 1)


def test_a_nul_in_a_span_is_no_span(tmp_path):
    root = _workspace(tmp_path / "ws")
    _edit_span(root, f"{root.resolve()}/x\\u0000y")
    pages = [_get(root, _identity(root, ending)) for ending in (" / pre", " / u")]
    assert (len(source(pages[0])["notes"]), len(source(pages[1])["forms"])) == (1, 1)


def test_a_relative_span_is_read_and_marked_against_the_workspace_root(tmp_path):
    root = _workspace(tmp_path / "ws")
    _edit_span(root, "main.orc", line=5, column=17)
    selected = _selected(_get(root, _identity(root, " / pre")))
    assert (selected["start"], selected["text"]) == ((5, 17), PRE)


def test_a_standard_library_file_is_read(tmp_path):
    root = _workspace(tmp_path / "ws")
    library = _builtin_stdlib_source_root() / "std" / "phase.orc"
    _edit_span(root, str(library))
    assert source(_get(root, _identity(root, " / pre")))["lines"] == dict(enumerate(library.read_text().splitlines(), 1))


def test_a_file_above_the_preview_limit_is_named_and_linked(tmp_path):
    root = _workspace(tmp_path / "ws")
    (root / "big.orc").write_text(";" * (64 * 1024) + "\n")
    _edit_span(root, str(root.resolve() / "big.orc"))
    page = _get(root, _identity(root, " / pre"))
    assert (source(page)["lines"], len(source(page)["notes"]), f'href="{_run(root)}/files/workspace/big.orc"' in page) == (
        {}, 1, True)


@pytest.mark.parametrize("escape", ["directory link", "parent component"])
def test_a_directory_link_or_a_parent_component_out_of_the_workspace_is_not_followed(tmp_path, escape):
    root = _workspace(tmp_path / "ws")
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "secret.orc").write_text("(secret-text)\n")
    (root / "linked").symlink_to(tmp_path / "outside", target_is_directory=True)
    target = root / "linked" / "secret.orc" if escape == "directory link" else root / ".." / "outside" / "secret.orc"
    _edit_span(root, str(target))
    page = _get(root, _identity(root, " / pre"))
    assert ("secret-text" in page, source(page)["lines"], len(source(page)["notes"])) == (False, {}, 1)


def test_an_entry_file_outside_the_workspace_is_not_read(tmp_path):
    """A step without a position shows the entry file; a header naming one outside the workspace is not read."""
    root = _workspace(tmp_path / "ws")
    (run_root,) = (root / ".orchestrate" / "runs").iterdir()
    tree = json.loads((run_root / "closed_program.json").read_text())
    tree["body"]["value"].pop("@")
    (run_root / "closed_program.json").write_text(json.dumps(tree, sort_keys=True, separators=(",", ":")) + "\n")
    header = json.loads((run_root / "run.json").read_text())
    (tmp_path / "secret.orc").write_text("(secret-text)\n")
    header["workflow_file"] = str(tmp_path / "secret.orc")
    (run_root / "run.json").write_text(json.dumps(header, sort_keys=True, separators=(",", ":")))
    page = _get(root, _identity(root, " / pre"))
    assert ("secret-text" in page, source(page)["lines"], len(source(page)["notes"])) == (False, {}, 2)


def test_an_unclosed_form_and_string_are_shown_to_the_end(tmp_path):
    """An imported file is shown as it is now, so an edit that leaves it unreadable for the compiler still renders."""
    root = _workspace(tmp_path / "ws")
    broken = HELPER.split("\n")[:3] + ['    (let* ((u (command-result step :argv ("python" "t.py', "      ; ( not closed"]
    (root / "helper.orc").write_text("\n".join(broken) + "\n")
    facts = source(_get(root, _identity(root, " / u")))
    (selected,) = [form for form in facts["forms"].values() if "selected" in form["classes"]]
    assert (facts["lines"], selected["start"], selected["text"]) == (
        dict(enumerate(broken, 1)), (4, 15), '(command-result step :argv ("python" "t.py\n; ( not closed')


def test_a_nul_in_the_source_is_shown_as_a_replacement_character(tmp_path):
    root = _workspace(tmp_path / "ws")
    (root / "helper.orc").write_text(HELPER.replace("(defmodule helper)", "; a\x00b\n  (defmodule helper)"))
    page = _get(root, _identity(root, " / u"))
    assert ("\x00" in page, source(page)["lines"][2]) == (False, "  ; a\ufffdb")


def test_a_missing_source_file_shows_a_line(tmp_path):
    root = _workspace(tmp_path / "ws")
    (root / "helper.orc").unlink()
    facts = source(_get(root, _identity(root, " / u")))
    assert (facts["lines"], ["helper.orc: missing"] == facts["notes"]) == ({}, True)


# Task 4: escaping and the policy

def test_source_text_is_escaped_and_the_policy_is_unchanged(looped):
    response = DashboardApp(RunScanner([looped])).handle(
        "GET", f"{_run(looped)}?step={quote(_identity(looped, ' / pre'), safe='')}&tab=source")
    page = response.body.decode()
    assert ("<script>" in page, "&lt;script&gt;alert(1)&lt;/script&gt; &amp; co" in page,
            source(page)["lines"][3].startswith("  ; <script>alert(1)</script> & co"),
            response.headers["Content-Security-Policy"]) == (False, True, True, DASHBOARD_CSP)


def test_the_source_tab_reads_without_changing_the_workspace(looped):
    before = _tree_bytes(looped)
    _get(looped, _identity(looped, " / u"))
    assert _tree_bytes(looped) == before


# Task 5: colours

@pytest.mark.parametrize(("line", "rows"), [
    ("; a comment (", [("; a comment (", "orcComment")]),
    ('"a\\"b\\n"', [('"a', "orcString"), ('\\"', "orcEscape"), ("b", "orcString"), ("\\n", "orcEscape"),
                    ('"', "orcString")]),
    ("-1.5 :max", [("-1.5", "orcNumber"), (" ", None), (":max", "orcKeyword")]),
    ("(defworkflow run", [("(", None), ("defworkflow", "orcDefine"), (" ", None), ("run", None)]),
    ("(let* (if", [("(", None), ("let*", "orcSpecial"), (" ", None), ("(", None), ("if", "orcSpecial")]),
    ("(+ (list", [("(", None), ("+", "orcBuiltin"), (" ", None), ("(", None), ("list", "orcBuiltin")]),
    ("(provider-result x)", [("(", None), ("provider-result", "orcEffect"), (" ", None), ("x", None), (")", None)]),
    ("(review-revise-loop", [("(", None), ("review-revise-loop", "orcMacro")]),
    ('("open', [("(", None), ('"open', "orcString")]),
])
def test_lex_classes(line, rows):
    assert lex(line) == rows


def test_lex_gives_back_the_whole_text():
    assert "".join(text for text, _kind in lex(MAIN)) == MAIN
