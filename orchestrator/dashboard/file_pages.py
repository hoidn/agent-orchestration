"""File and `state.json` preview pages, and the HTML helpers every dashboard page shares: the page shell (header bar
and the one inline stylesheet, design D1 to D5), the status chip and the workflow and start-time texts.

Inputs are a `DashboardRunDetail` (its row's workspace and run roots) and a route path. Every path goes
through `FileReferenceResolver` (confined to the workspace or run root) and every byte shown goes through
`PreviewRenderer` (escaped, capped, inert raw-download headers). Reads only; nothing is written.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree
from datetime import datetime
from pathlib import Path

from latex2mathml import commands as latex_commands
from latex2mathml.converter import convert as latex_to_mathml
from latex2mathml.symbols_parser import convert_symbol
from markdown_it import MarkdownIt
from typing import Mapping
from urllib.parse import quote

from orchestrator.dashboard.files import FileReferenceResolver, UnsafePathError
from orchestrator.dashboard.preview import DASHBOARD_CSP, PreviewRenderer


@dataclass(frozen=True)
class DashboardResponse:
    """Testable dashboard response object."""

    status: int
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)


def e(value: object) -> str:
    return html.escape(str(value), quote=True)


def html_headers() -> dict[str, str]:
    return {
        "Content-Type": "text/html; charset=utf-8",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": DASHBOARD_CSP,
    }


def html_response(body: str, *, status: int = 200) -> DashboardResponse:
    return DashboardResponse(status=status, body=body.encode("utf-8"), headers=html_headers())


def error_response(status: int, text: str) -> DashboardResponse:
    return html_response(page("Dashboard", [f"<h1>{e(text)}</h1>"]), status=status)


# Colors of the approved mock-up (2026-11-29); every text color has at least 4.5:1 contrast on the ground it sits on.
STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#F6F7F9;color:#16181D;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
a{color:#1F56C0}a:hover{color:#163F8F}
code,pre,time,.time,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
pre{background:#F6F7F9;border-radius:6px;padding:10px 12px;overflow:auto;font-size:12.5px;white-space:pre-wrap;word-break:break-word}
header.bar{display:flex;flex-wrap:wrap;align-items:center;gap:16px;padding:14px 32px;background:#FFF;border-bottom:1px solid #DFE2E8}
header.bar .brand{font-weight:600;font-size:15px}
header.bar nav{display:flex;align-items:center;gap:8px;color:#4A5060}
header.bar nav a{padding:10px 4px}
header.bar .live{margin-left:auto;color:#4A5060;font-size:13px}
header.bar .live::before{content:"";display:inline-block;width:8px;height:8px;border-radius:4px;background:#1F56C0;margin-right:8px}
main{max-width:1240px;margin:0 auto;padding:28px 32px 48px;display:flex;flex-direction:column;gap:20px}
h1{margin:0;font-size:22px;font-weight:600}h2{margin:0;font-size:15px;font-weight:600}h3{margin:0;font-size:13px}
.muted,.meta,.sub,dt{color:#4A5060}.meta,.sub{font-size:13px}
.card,.summary,section.panel>.body{background:#FFF;border:1px solid #DFE2E8;border-radius:10px}
.chip{display:inline-block;padding:2px 10px;border-radius:12px;font-size:12px;font-weight:600;background:#E6E9EF;color:#16181D;border:1px solid transparent}
.chip-running{background:#1F56C0;color:#FFF}.chip-failed{background:#8F3206;color:#FFF}
.chip-interrupted{background:#FFF;border-color:#8F3206;color:#8F3206}.chip-waiting{background:#FFF;border-color:#1F56C0;color:#1F56C0}
.chip-retired,.chip-unreadable{background:#FFF;border-color:#4A5060;color:#4A5060}
nav.filters{display:flex;flex-wrap:wrap;gap:8px}
nav.filters a{display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:22px;border:1px solid #C9CEDA;background:#FFF;color:#16181D;text-decoration:none}
nav.filters a[aria-current]{background:#16181D;border-color:#16181D;color:#FFF}
.runs{display:flex;flex-direction:column;gap:10px}
a.run{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(0,3.6fr);gap:6px 20px;align-items:center;padding:16px 20px;background:#FFF;border:1px solid #DFE2E8;border-radius:10px;color:#16181D;text-decoration:none}
a.run:hover{border-color:#1F56C0}
a.run .head{display:flex;flex-wrap:wrap;align-items:center;gap:10px}a.run .meta{grid-column:1}
a.run dl{grid-column:2;grid-row:1/span 2}
a.run dl,.summary dl{margin:0;display:grid;grid-template-columns:minmax(0,2.6fr) minmax(0,1fr) minmax(0,1.1fr);gap:20px}
a.run dl div,.summary dl div{display:flex;flex-direction:column;gap:2px;min-width:0}dt{font-size:12px}dd{margin:0;overflow-wrap:anywhere}
.summary{display:flex;flex-wrap:wrap;align-items:center;gap:24px;padding:20px 24px}
.summary .title{display:flex;align-items:center;gap:12px}.summary>div:first-child{flex:999 1 420px;min-width:0}
.summary dl{grid-template-columns:repeat(3,auto);gap:32px}.summary dd{font-size:18px}
.columns{display:flex;flex-wrap:wrap;gap:20px;align-items:flex-start}
section.steps{flex:1 1 500px;min-width:0;display:flex;flex-direction:column;gap:12px}
section.panel{flex:1.25 1 560px;min-width:0;display:flex;flex-direction:column;gap:12px}
details.card{overflow:hidden}details.card>summary{padding:14px 18px;background:#FAFBFC;border-bottom:1px solid #DFE2E8;cursor:pointer;font-weight:600}
.step{display:grid;grid-template-columns:28px minmax(0,1fr) 112px;gap:12px;align-items:center;padding:12px 18px;border-bottom:1px solid #EDEFF3}
.card.step{border-bottom:1px solid #DFE2E8}.card.next{border-style:dashed;border-color:#C9CEDA}
.step.selected{background:#EEF3FD;box-shadow:inset 3px 0 0 #1F56C0}
.what{display:flex;flex-direction:column;gap:2px;min-width:0;overflow-wrap:anywhere}.what>a{font-weight:500;color:#16181D;text-decoration:none}
.what>a:hover{text-decoration:underline}.what>a[aria-current]{font-weight:600}
.icon{font-size:16px;text-align:center;color:#4A5060}.is-running,.is-settling{color:#1F56C0}.is-failed,.is-interrupted{color:#8F3206}
.time{text-align:right}
.box{display:flex;flex-direction:column;gap:8px;padding:16px 18px}.box pre,.box ul{margin:0}
nav.tabs{display:flex;flex-wrap:wrap;align-items:center;gap:4px;padding:8px 10px;border-bottom:1px solid #DFE2E8}
nav.tabs a{display:inline-flex;align-items:center;min-height:44px;padding:0 14px;border-radius:6px;color:#16181D;text-decoration:none}
nav.tabs a[aria-current]{background:#16181D;color:#FFF}
nav.tabs .note{margin-left:auto;padding-right:8px;color:#4A5060;font-size:12px}
section.panel .content{padding:18px 20px;display:flex;flex-direction:column;gap:10px}
section.panel ul{margin:0;padding-left:20px}li,code{overflow-wrap:anywhere}
.code{max-height:70vh;overflow:auto;padding:8px 0;background:#FAFBFC;border:1px solid #DFE2E8;border-radius:6px;font:12.5px/1.6 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.code .line{position:relative;min-height:1.6em;padding:0 14px 0 calc(4.4em + (var(--i,0) + 2) * 1ch);text-indent:calc((var(--i,0) + 2) * -1ch);white-space:pre-wrap;overflow-wrap:anywhere;
background:repeating-linear-gradient(transparent 0 .45em,#C3C9D4 .45em 1.15em,transparent 1.15em 1.6em) 3.85em 1.6em/2px calc(100% - 1.6em) no-repeat}
.code .line::before{content:attr(data-n);position:absolute;left:0;width:3.4em;padding-right:.3em;text-indent:0;text-align:right;color:#636B78;user-select:none}
.code .line:has(mark.selected)::before{color:#1F56C0;font-weight:600;box-shadow:inset -3px 0 0 #1F56C0}
.columns:has(.code) section.steps{flex:1 1 440px}.columns:has(.code) section.panel{flex:2 1 660px}
.code .line:target{background-color:#FFF7D1}
nav.walk{display:flex;align-items:center;gap:12px;font-size:13px}
nav.walk a,nav.walk .off{flex:none;padding:5px 10px;border:1px solid #C9CEDA;border-radius:6px;text-decoration:none}
nav.walk .off{color:#5F6674;border-style:dashed}
nav.walk .where{flex:1;min-width:0;text-align:center;color:#4A5060;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.orcComment{color:#5B6472;font-style:italic}.orcString{color:#1C6B34}.orcEscape{color:#8A4B08;font-weight:600}
.orcNumber{color:#0B6876}.orcKeyword{color:#7A4F00}.orcDefine{color:#1F56C0;font-weight:600}.orcSpecial{color:#8B2F8F}
.orcBuiltin{color:#2F5A8A}.orcEffect{color:#9E3F06;font-weight:600}.orcMacro{color:#6A4BA0}
mark.form{color:inherit;background:none;border-radius:3px;-webkit-box-decoration-break:clone;box-decoration-break:clone}
mark.is-completed{background:#EDF0F4}mark.is-running{background:#E6EEFC}mark.is-failed,mark.is-interrupted{background:#FBEAE2}
mark.not-run{text-decoration:underline dotted #8A90A0;text-underline-offset:3px}
mark.selected{background:#D7E3FA}
mark.form a{color:inherit;text-decoration:underline;text-underline-offset:2px}
#form{scroll-margin-top:6em}
.markdown-preview>:not(table){max-width:56rem}.markdown-preview code{background:#EDF0F5;padding:.08rem .2rem;border-radius:3px}
.markdown-preview pre code{background:transparent;padding:0}
.markdown-preview h1,.markdown-preview h2,.markdown-preview h3,.markdown-preview h4{margin:1.4em 0 .5em}
.markdown-preview h2{font-size:18px}.markdown-preview h3{font-size:15px}.markdown-preview li{margin:.2em 0}
.markdown-preview table{display:block;overflow-x:auto;border-collapse:collapse;margin:1em 0;font-size:13px}
.markdown-preview th,.markdown-preview td{border:1px solid #DFE2E8;padding:6px 10px;vertical-align:top;text-align:left}
.markdown-preview th{background:#F6F7F9}.markdown-preview hr{border:0;border-top:1px solid #DFE2E8;margin:1.6em 0}
.markdown-preview math{font-size:1.08em}
.markdown-preview blockquote{margin:1em 0;padding-left:14px;border-left:3px solid #C9CEDA;color:#4A5060}
@media (min-width:721px){
body:has(.code){height:100vh;display:flex;flex-direction:column;overflow:hidden}
body:has(.code) main{flex:1 1 0;min-height:0;width:100%;padding-top:20px;padding-bottom:20px;gap:16px}
body:has(.code) .summary{padding:14px 20px;gap:8px 24px}body:has(.code) .summary dd{font-size:15px}
body:has(.code) .columns{flex:1 1 0;min-height:0;flex-wrap:nowrap;align-items:stretch}
body:has(.code) .columns~*{display:none}
body:has(.code) section.steps,body:has(.code) section.panel{min-height:0;overflow:auto}
body:has(.code) section.steps>*,body:has(.code) section.panel>*,body:has(.code) section.panel .content>*{flex-shrink:0}
body:has(.code) section.panel>.body{flex:1 1 0;min-height:12em;display:flex;flex-direction:column}
body:has(.code) section.panel .content{flex:1 1 0;min-height:0}
body:has(.code) section.panel .content>.code{flex:1 1 0;min-height:4em;max-height:none}
body:has(.code) section.panel>h2{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
body:has(.code) section.panel>h3,body:has(.code) section.panel>ul{display:none}
}
@media (max-width:720px){
header.bar,main{padding-left:16px;padding-right:16px}
a.run,a.run dl,.summary dl{grid-template-columns:1fr}a.run dl,a.run .meta{grid-column:1;grid-row:auto}
.step{grid-template-columns:28px minmax(0,1fr)}.step .time{grid-column:2;text-align:left}
}
"""


def page(title: str, body: list[str], *, crumbs: tuple[str, ...] = (), refresh: bool = False) -> str:
    """One dashboard page: the header bar (Runs, then `crumbs`), and `refresh` as a 5-second reload of the same URL
    (design D4; the URL keeps the page's query). `body` is HTML; `title` and `crumbs` are escaped here."""
    trail = "".join(f'<span aria-hidden="true">/</span><span>{e(crumb)}</span>' for crumb in crumbs)
    head = ['<!doctype html>', '<html lang="en"><head><meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">', f"<title>{e(title)}</title>"]
    if refresh:
        head.append('<meta http-equiv="refresh" content="5">')
    return "\n".join([
        *head, f"<style>{STYLE}</style>", "</head><body>",
        '<header class="bar"><span class="brand">Orchestrator</span>'
        f'<nav aria-label="Breadcrumb"><a href="/runs">Runs</a>{trail}</nav>'
        + ('<span class="live">Updating every 5 s</span>' if refresh else "") + "</header>",
        "<main>", *body, "</main></body></html>"])


CHIPS = {"running": ("Running", "running"), "settling": ("Settling", "running"), "suspended": ("Waiting", "waiting"),
         "completed": ("Completed", ""), "failed": ("Failed", "failed"), "interrupted": ("Interrupted", "interrupted"),
         "retired": ("Retired", "retired"), "unreadable": ("Unreadable", "unreadable")}


def chip(status: str) -> str:
    """The status chip of a run: running, completed, failed, interrupted, waiting (suspended), retired, unreadable."""
    text, tone = CHIPS.get(status, (status.capitalize(), ""))
    return f'<span class="chip{" chip-" + tone if tone else ""}">{e(text)}</span>'


def workflow_name(row) -> str:
    """The workflow as `<parent directory>/<file name>`, a relative workflow file read under the workspace root."""
    if not row.workflow_file:
        return "unknown workflow"
    path = Path(row.workspace_root, row.workflow_file)
    return f"{path.parent.name}/{path.name}"


def start_time(started_at, now: datetime) -> str:
    """The local start time as `HH:MM`, with the date when it is not `now`'s local day; empty when unknown."""
    if not isinstance(started_at, str) or not started_at:
        return ""
    started = datetime.fromisoformat(started_at.replace("Z", "+00:00")).astimezone()
    return started.strftime("%H:%M" if started.date() == now.astimezone().date() else "%Y-%m-%d %H:%M")


def json_html(value: object) -> str:
    return html.escape(json.dumps(value, indent=2, default=_json_default, sort_keys=True), quote=False)


def _json_default(value: object) -> object:
    if hasattr(value, "scope") and hasattr(value, "route_path"):
        return {
            "scope": getattr(value, "scope"),
            "route_path": getattr(value, "route_path"),
            "status": getattr(value, "status", None),
        }
    return str(value)


def file_href(row, file_ref) -> str:
    return (
        f"/runs/{quote(row.workspace_id)}/{quote(row.run_dir_id)}"
        f"/files/{quote(file_ref.scope)}/{quote(file_ref.route_path)}"
    )


def state_preview(detail) -> DashboardResponse:
    try:
        resolver = FileReferenceResolver(detail.row.workspace_root, detail.row.run_root)
        file_ref = resolver.run_ref("state.json", label="state json")
    except UnsafePathError:
        return error_response(400, "Unsafe state path")
    crumbs = (workflow_name(detail.row), "state.json")
    if file_ref.status != "ok":
        return html_response(page("State Preview", [f"<h1>{e(file_ref.status)}</h1>", "<p>state.json</p>"],
                                  crumbs=crumbs))

    preview = PreviewRenderer().preview(file_ref.absolute_path)
    lines = [
        f"<h1>State JSON for {e(detail.row.run_dir_id)}</h1>",
        f"<p>Status: {e(preview.status)}</p>",
    ]
    if preview.truncated:
        size = preview.size_bytes if preview.size_bytes is not None else ""
        lines.append(f"<p>Preview truncated at dashboard cap; file size {e(size)} bytes.</p>")
    lines.append(f"<pre>{preview.display_text}</pre>")
    return DashboardResponse(
        status=200,
        body=page("State Preview", lines, crumbs=crumbs).encode("utf-8"),
        headers={**html_headers(), **dict(preview.headers)},
    )


def file_route(detail, *, scope: str, route_path: str, raw: bool) -> DashboardResponse:
    try:
        resolver = FileReferenceResolver(detail.row.workspace_root, detail.row.run_root)
        if scope == "workspace":
            file_ref = resolver.workspace_ref(route_path)
        elif scope == "run":
            file_ref = resolver.run_ref(route_path)
        else:
            return error_response(404, "Unknown file scope")
    except UnsafePathError:
        return error_response(400, "Unsafe path")

    renderer = PreviewRenderer()
    if raw:
        if file_ref.status != "ok":
            return error_response(404, file_ref.status)
        raw_result = renderer.raw(file_ref.absolute_path)
        return DashboardResponse(
            status=200 if raw_result.status == "ok" else 404,
            body=raw_result.body,
            headers=dict(raw_result.headers),
        )

    if file_ref.status != "ok":
        return html_response(page("File Preview", [f"<h1>{e(file_ref.status)}</h1>", f"<p>{e(scope)}:{e(route_path)}</p>"],
                                  crumbs=(workflow_name(detail.row), route_path)))
    return _file_preview_page(detail, scope, file_ref, renderer.preview(file_ref.absolute_path))


def _file_preview_page(detail, scope, file_ref, preview) -> DashboardResponse:
    is_markdown = file_ref.route_path.lower().endswith((".md", ".markdown"))
    lines = [
        f"<h1>{e(scope)}:{e(file_ref.route_path)}</h1>",
        f"<p>Status: {e(preview.status)}</p>",
        f"<p><a href=\"{file_href(detail.row, file_ref)}?raw=1\">Download raw</a></p>",
    ]
    if preview.truncated:
        size = preview.size_bytes if preview.size_bytes is not None else ""
        lines.append(f"<p>Preview truncated at dashboard cap; file size {e(size)} bytes.</p>")
    if preview.status == "ok" and is_markdown:
        lines.extend(['<article class="markdown-preview">', render_markdown_preview(preview.display_text), "</article>"])
    else:
        lines.append(f"<pre>{preview.display_text}</pre>")
    body = page("File Preview", lines, crumbs=(workflow_name(detail.row), file_ref.route_path))
    return DashboardResponse(
        status=200,
        body=body.encode("utf-8"),
        headers={**html_headers(), **dict(preview.headers)},
    )


def _math_rule(state, silent: bool) -> bool:
    """Inline rule: `$...$` and `$$...$$` become one `math` token holding the LaTeX source. As in pandoc, a single
    `$` opens only before a non-space and closes only after a non-space and not before a digit (so `$5 and $6` is
    text); a `$` after a backslash does not close."""
    src, start = state.src, state.pos
    if src[start] != "$":
        return False
    mark = "$$" if src.startswith("$$", start) else "$"
    begin = start + len(mark)
    end = src.find(mark, begin)
    while end > 0 and src[end - 1] == "\\":
        end = src.find(mark, end + 1)
    body = src[begin:end]
    if end < 0 or end >= state.posMax or not body.strip():
        return False
    if mark == "$" and (body[0].isspace() or body[-1].isspace() or src[end + 1:end + 2].isdigit()):
        return False
    if not silent:
        token = state.push("math", "math", 0)
        token.content, token.markup = body, mark
    state.pos = end + len(mark)
    return True


_MATHML_NAMESPACE = "{http://www.w3.org/1998/Math/MathML}"
_MATHML_ELEMENTS = frozenset((
    "math", "mrow", "mi", "mn", "mo", "ms", "mtext", "mspace", "msup", "msub", "msubsup", "mfrac", "msqrt", "mroot",
    "mstyle", "merror", "mpadded", "mphantom", "mfenced", "menclose", "munder", "mover", "munderover",
    "mmultiscripts", "mprescripts", "none", "mtable", "mtr", "mtd", "mlabeledtr", "semantics", "annotation"))
_MATHML_ATTRIBUTES = frozenset((
    "display", "mathvariant", "mathsize", "mathcolor", "mathbackground", "stretchy", "fence", "separator",
    "separators", "open", "close", "lspace", "rspace", "accent", "accentunder", "movablelimits", "largeop",
    "symmetric", "minsize", "maxsize", "form", "linethickness", "width", "height", "depth", "columnalign",
    "columnspacing", "columnlines", "rowalign", "rowspacing", "rowlines", "frame", "framespacing", "equalrows",
    "equalcolumns", "displaystyle", "scriptlevel", "notation", "encoding", "align", "linebreak", "voffset"))
_MATHML_VALUE = re.compile(r"[\w#.%+\- ]*")


def _only_mathml(markup: str) -> bool:
    """Whether latex2mathml's output is MathML and nothing else: well-formed, every element a MathML element on the
    allow-list, every attribute on the allow-list with a plain value, and no comment, CDATA section or processing
    instruction. latex2mathml copies the argument of `\\text` and of some commands into its output unescaped and
    turns `\\href` into an `href` attribute, so a formula in a file could otherwise put markup or a link in the page."""
    if "<!" in markup or "<?" in markup:
        return False
    try:
        root = ElementTree.fromstring(markup)
    except ElementTree.ParseError:
        return False
    for element in root.iter():
        name = element.tag.removeprefix(_MATHML_NAMESPACE)
        if name not in _MATHML_ELEMENTS or any(
                key not in _MATHML_ATTRIBUTES or not _MATHML_VALUE.fullmatch(value)
                for key, value in element.attrib.items()):
            return False
    return True


def _mathml(source: str, display: str, fallback: str) -> str:
    """MathML for LaTeX `source` (browsers draw it without script), or `fallback` when it does not parse or its
    MathML is not only MathML (`_only_mathml`)."""
    try:
        markup = latex_to_mathml(source, display=display)
    except Exception:  # latex2mathml raises several unrelated types on malformed input; the page shows the source
        return fallback
    return markup if _only_mathml(markup) else fallback


def _render_math(self, tokens, idx, options, env) -> str:
    token = tokens[idx]
    return _mathml(token.content, "block" if token.markup == "$$" else "inline",
                   f"<code>{html.escape(token.markup + token.content + token.markup)}</code>")


_MATH_COMMANDS = frozenset((*latex_commands.FUNCTIONS, *latex_commands.LIMIT, *latex_commands.LOCAL_FONTS,
                            *latex_commands.OLD_STYLE_FONTS, *latex_commands.COMMANDS_WITH_ONE_PARAMETER,
                            *latex_commands.COMMANDS_WITH_TWO_PARAMETERS, "\\sqrt", "\\left", "\\right"))
_COMMAND = re.compile(r"\\[A-Za-z]+")
_FONT_ARGUMENT = re.compile(r"\\(?:math[a-z]+|boldsymbol|bm)\s*\{[^{}]*\}|\{\\(?:rm|bf|it|sf|tt)\b[^{}]*\}")


def _is_formula(text: str) -> bool:
    """Whether a code span is a formula written without dollars, such as `\\hat o` or `17 \\times 2`.

    ponytail: a guess from the span's text, kept narrow so quoted LaTeX source stays code: every command is a math
    symbol, function, accent or font (so `\\method{}`, `\\label{..}`, `\\textbf{..}` are not formulas), one command
    has two letters or more, and outside a font command's argument there is no word, `$` or `--`. A wrong guess
    either way is fixed in the file: dollars make a formula, a word or an unknown command keeps a span code."""
    commands = _COMMAND.findall(text)
    if "$" in text or "--" in text or not any(len(command) > 2 for command in commands):
        return False
    if not all(command in _MATH_COMMANDS or convert_symbol(command) for command in commands):
        return False
    return not re.search(r"[A-Za-z]{2}", _COMMAND.sub(" ", _FONT_ARGUMENT.sub(" ", text)))


def _render_code(self, tokens, idx, options, env) -> str:
    content = tokens[idx].content
    code = self.code_inline(tokens, idx, options, env)
    return _mathml(content, "inline", code) if _is_formula(content) else code


def _markdown(*, inert: bool) -> MarkdownIt:
    renderer = MarkdownIt("commonmark", {"html": False}).enable("table")
    if inert:
        renderer.disable(["link", "image"])      # `[e]()` would pass `validateLink` as `<a href="">`
        renderer.validateLink = lambda url: False
        return renderer
    renderer.inline.ruler.before("escape", "math", _math_rule)
    renderer.add_render_rule("math", _render_math)
    renderer.add_render_rule("code_inline", _render_code)
    return renderer


_MARKDOWN = _markdown(inert=False)
_MARKDOWN_INERT = _markdown(inert=True)


def render_markdown_preview(escaped_text: str, *, inert: bool = False) -> str:
    """CommonMark with tables, `$...$` math and formulas in code spans, from text `PreviewRenderer` already escaped. Raw HTML in the file is
    shown as text, never as markup (`html` is off); math is converted here to MathML, since the page runs no script.
    `inert=True` draws no math and shows links, autolinks and images as their source text, so the output has no
    `href`, no `src` and no markup but CommonMark's own."""
    return (_MARKDOWN_INERT if inert else _MARKDOWN).render(html.unescape(escaped_text))
