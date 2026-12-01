"""Facts read back from the dashboard's run list and run page (design D1 to D3), for tests.

The parsers return the text a person reads and assert nothing about layout or styling. They find regions by their
`aria-label` (`Runs`, `Filter by status`, `Run summary`, `Steps`, `Selected step`, `Step output`, `Chat commands`), a row's status by
its icon's `role="img"` name, labelled figures by `<dt>`/`<dd>` pairs, the selected tab by `aria-current`, and
attempt-file links by their `/files/` route and `title`. Where the markup gives no accessible name they key on the
page's own hooks: the class `chip` (status chip), `meta` (the workspace/start line), `what`, `sub` and `time` (a step
row's label, second line and time), and the `<strong>`/`<h1>` holding the workflow.
"""
from __future__ import annotations

import html
import re
import shlex
from urllib.parse import quote

_TAG = re.compile(r"<[^>]+>")
_PAIR = re.compile(r"<dt>(.*?)</dt><dd>(.*?)</dd>", re.S)
_CHIP = re.compile(r'<span class="chip[^"]*">([^<]*)</span>')


def text(fragment: str) -> str:
    """The fragment's text without tags, unescaped."""
    return html.unescape(_TAG.sub("", fragment))


def _section(body: str, name: str) -> str:
    """The `<section>` whose `aria-label` is `name`."""
    return body.split(f'aria-label="{name}">', 1)[1].split("</section>", 1)[0]


def _pairs(fragment: str) -> dict[str, str]:
    return {text(term): text(value) for term, value in _PAIR.findall(fragment)}


def list_rows(body: str) -> dict[str, dict[str, str]]:
    """Run-list rows keyed by the run page each links: status chip, workflow, the workspace and start line, and the
    labelled fields (`Now`, `Failed at`, `Result`, `Steps`, `Elapsed`, ...)."""
    rows = {}
    for href, inner in re.findall(r'<a [^>]*href="([^"]+)">(.*?)</a>\n', _section(body, "Runs")):
        rows[html.unescape(href)] = {"status": text(_CHIP.search(inner)[1]),
                                     "workflow": text(re.search(r"<strong>(.*?)</strong>", inner)[1]),
                                     "meta": text(re.search(r'<span class="meta">(.*?)</span>', inner)[1]),
                                     **_pairs(inner)}
    return rows


def filters(body: str) -> dict[str, str]:
    """The status filter links above the run list: text (`Running 1`) to href."""
    nav = body.split('aria-label="Filter by status">', 1)[1].split("</nav>", 1)[0]
    return {text(label): html.unescape(href) for href, label in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', nav)}


def summary(body: str) -> dict[str, str]:
    """The run page's summary bar: status, workflow, the workspace/run/start line and its figures."""
    section = _section(body, "Run summary")
    return {"status": text(_CHIP.search(section)[1]), "workflow": text(re.search(r"<h1>(.*?)</h1>", section)[1]),
            "meta": text(re.search(r'<p class="meta">(.*?)</p>', section, re.S)[1]), **_pairs(section)}


_STEP = re.compile(r'<span [^>]*role="img" aria-label="(?P<status>[^"]*)"[^>]*>[^<]*</span>'
                   r'<span class="what">(?:<a href="(?P<href>[^"]*)" title="(?P<identity>[^"]*)"[^>]*>|'
                   r'<span title="(?P<waiting>[^"]*)">)(?P<label>[^<]*)</(?:a|span)>'
                   r'<span class="sub">(?P<sub>.*?)</span></span><span class="time">(?P<time>[^<]*)</span></div>')


def step_rows(body: str) -> list[dict]:
    """Rows of the run page's steps column, in page order: identity (`name`), label, status (lower case), the select
    link, the second line, the files it links, the attempt it names, the program it names and the time."""
    rows = []
    for match in _STEP.finditer(_section(body, "Steps")):
        sub = text(match["sub"])
        attempt = re.search(r"\battempt (\d+)", sub)
        program = re.search(r"\bprogram (\d+)", sub)
        rows.append({"name": html.unescape(match["identity"] or match["waiting"]), "label": html.unescape(match["label"]),
                     "status": match["status"].lower(), "href": html.unescape(match["href"] or ""), "sub": sub,
                     "files": [html.unescape(href) for href in re.findall(r'href="([^"]*)"', match["sub"])],
                     "attempt": int(attempt[1]) if attempt else None,
                     "program": program[1] if program else None, "time": html.unescape(match["time"])})
    return rows


def panel(body: str) -> dict:
    """The selected-step panel: heading, identity, the tab links (name to href), the selected tab, its text, and the
    hrefs of every link in it."""
    section = _section(body, "Selected step")
    tabs = re.search(r'aria-label="Step output">(.*?)</nav>', section, re.S)[1]
    return {"heading": text(re.search(r"<h2>(.*?)</h2>", section)[1]),
            "identity": text(re.search(r"<code>(.*?)</code>", section)[1]),
            "tabs": {text(label): html.unescape(href) for href, label in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', tabs)},
            "selected": text(re.search(r'aria-current="page">(.*?)</a>', tabs)[1]),
            "text": text(section), "links": [html.unescape(href) for href in re.findall(r'href="([^"]+)"', section)]}


def chat(body: str) -> dict:
    """The Chat tab of the selected-step panel: the reason codes of its state line (`data-reason`), each command's argv
    (`shlex.split` of its text) and the notes in the `Chat commands` group."""
    section = _section(body, "Selected step")
    group = section.split('aria-label="Chat commands">', 1)[1].split("</div>", 1)[0]
    return {"reasons": re.findall(r'data-reason="([^"]*)"', section),
            "commands": [shlex.split(text(command)) for command in re.findall(r"<pre>(.*?)</pre>", group, re.S)],
            "notes": [text(note) for note in re.findall(r'<p class="note">(.*?)</p>', group, re.S)]}


def refreshes(body: str) -> bool:
    return '<meta http-equiv="refresh" content="5">' in body


_ATTEMPT_FILE = re.compile(r'<li><a href="([^"]*/files/[^"]*)" title="([^"]*)">([^<]*)</a>(?: \(([^)<]*)\))?</li>')


def attempt_links(body: str) -> list[str]:
    """The hrefs of the attempt-file list of an effect page (or of the run page's selected step)."""
    return [html.unescape(match[0]) for match in _ATTEMPT_FILE.findall(body)]


def attempt_list(body: str) -> list[tuple[str, str, str]]:
    """The attempt-file list as (link text, title, the label shown after it or "")."""
    return [(html.unescape(name), html.unescape(title), html.unescape(label))
            for _href, title, name, label in _ATTEMPT_FILE.findall(body)]


def effect_page(run_name: str, identity: str, workspace_id: str = "w0") -> str:
    """The route of one effect's page."""
    return f"/runs/{workspace_id}/{run_name}/steps/{quote(identity, safe='')}"


def details_elements(body: str) -> list[bool]:
    """Each `<details>` element of the page: whether it is open."""
    return [bool(re.search(r"\bopen\b", attributes)) for attributes in re.findall(r"<details\b([^>]*)>", body)]


def messages(body: str) -> list[dict]:
    """The operator messages the Chat tab lists, in page order: the attempt (from its list's `aria-label`), the number,
    the state and its reason (`data-state`, `data-why`), and the sender and text as shown."""
    found = []
    for attempt, items in re.findall(r'<ol class="messages" aria-label="Messages of attempt (\d+)">(.*?)</ol>', body,
                                     re.S):
        for number, state, why, by, shown in re.findall(
                r'<li data-number="(\d+)" data-state="([^"]*)" data-why="([^"]*)"><span class="by">(.*?)</span>: '
                r'<span class="text">(.*?)</span>', items, re.S):
            found.append({"attempt": int(attempt), "number": int(number), "state": state, "reason": why or None,
                          "by": text(by), "text": text(shown)})
    return found


_LINE = re.compile(r'<div class="line" id="L(\d+)" data-n="\d+"[^>]*>(.*?)</div>')
_MARK = re.compile(r'<mark class="([^"]*)" title="[^"]*"( id="form")?>(.*?)</mark>')


def source(body: str) -> dict:
    """The Source tab of the selected-step panel: its notes, its lines (number to text), its forms by site class (`s3`)
    and the site classes its hover rules name. A form has its classes, the (line, column) where it starts, its text
    (its fragments joined by line ends, the indentation of a continued line left out), its head's link (None when it
    has none) and whether it carries the fragment id."""
    section = _section(body, "Selected step")
    lines, forms = {}, {}
    for number, inner in _LINE.findall(section):
        lines[int(number)] = text(inner)
        for match in _MARK.finditer(inner):
            classes = set(match[1].split())
            site = next(name for name in classes if re.fullmatch(r"s\d+", name))
            form = forms.setdefault(site, {"classes": classes, "start": (int(number), len(text(inner[:match.start()])) + 1),
                                           "fragments": [], "href": None, "anchor": False})
            form["fragments"].append(text(match[3]))
            link = re.search(r'<a href="([^"]*)"', match[3])
            form["href"] = html.unescape(link[1]) if link else form["href"]
            form["anchor"] = form["anchor"] or bool(match[2])
    for form in forms.values():
        form["text"] = "\n".join(form.pop("fragments"))
    return {"notes": [text(note) for note in re.findall(r'<p class="note">(.*?)</p>', section, re.S)],
            "lines": lines, "forms": forms,
            "hover": re.findall(r"\.columns:has\(\.step\.(s\d+):hover\)", section)}


def step_sites(body: str) -> dict[str, str]:
    """Each step row's identity to the site class its row carries on the Source tab."""
    rows = re.findall(r'<div class="([^"]*\bstep\b[^"]*)">.*?title="([^"]*)"', _section(body, "Steps"))
    return {html.unescape(identity): next((name for name in classes.split() if re.fullmatch(r"s\d+", name)), "")
            for classes, identity in rows}


def walk(body: str) -> dict:
    """The Source tab's walk through the steps: the previous and next links (None at an end) and the text between."""
    nav = _section(body, "Selected step").split('aria-label="Walk the steps">', 1)[1].split("</nav>", 1)[0]
    links = dict((rel, html.unescape(href)) for href, rel in re.findall(r'<a href="([^"]*)" rel="(prev|next)"', nav))
    return {"previous": links.get("prev"), "next": links.get("next"),
            "position": text(re.search(r'<span class="where">(.*?)</span>', nav)[1])}
