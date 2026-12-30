"""Read-only Markdown dialect shared by the editor, dependency tracker and export.

Importing a model must not start a browser, a TeX runtime, or an image decoder.
The Markdown parser itself is loaded only for reports that need it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from html import escape
import re
import shlex
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Resolved:
    text: str = ""
    image: Callable[[], bytes] | None = None
    error: str = ""
    tooltip: str = ""
    table: tuple[tuple[str, ...], ...] = ()


Resolver = Callable[[str, int], Resolved]


def _attributes(state, silent):
    """Consume an immediately adjacent {...}, keeping quoted captions intact."""
    start = state.pos
    if not state.src.startswith("{", start) or state.src.startswith("{{", start):
        return
    quoted = escaped = False
    for p in range(start + 1, min(start + 2048, state.posMax)):
        c = state.src[p]
        if c == "\n":
            return
        if escaped:
            escaped = False
        elif c == "\\":
            escaped = True
        elif c == '"':
            quoted = not quoted
        elif c == "}" and not quoted:
            try:
                pairs = shlex.split(state.src[start + 1:p])
            except ValueError:
                return
            attrs = {}
            for pair in pairs:
                key, sep, value = pair.partition("=")
                if not sep or key not in ("width", "height", "align", "caption", "alt"):
                    return
                attrs[key] = value
            if attrs:
                if not silent:
                    state.tokens[-1].meta["display"] = attrs
                state.pos = p + 1
            return


def _reference(state, silent):
    if not state.src.startswith("{{", state.pos):
        return False
    # Quoted output names may contain "}}" or escaped quotes.
    start = state.pos + 2
    if state.src.find("}}", start, min(state.posMax, start + 2049)) < 0:
        return False
    quoted = escaped = False
    for p in range(start, min(state.posMax - 1, start + 2048)):
        c = state.src[p]
        if c == "\n":
            return False
        if escaped:
            escaped = False
        elif c == "\\":
            escaped = True
        elif c == '"':
            quoted = not quoted
        elif not quoted and state.src.startswith("}}", p):
            if not silent:
                token = state.push("report_ref", "", 0)
                token.content = state.src[start:p].strip()
            state.pos = p + 2
            _attributes(state, silent)
            return True
    return False


def _parser():
    from markdown_it import MarkdownIt
    from markdown_it.rules_inline import image
    from mdit_py_plugins.dollarmath import dollarmath_plugin
    from mdit_py_plugins.tasklists import tasklists_plugin

    def picture(state, silent):
        # MarkdownIt parses an image's alt text using a fresh inline state.
        # We render the original alt text verbatim, so recursive images are
        # unnecessary and should not reset the parser's nesting limit.
        if state.env.get("in_report_image") or not state.src.startswith("![", state.pos):
            return False
        state.env["in_report_image"] = True
        try:
            if not image(state, silent):
                return False
            _attributes(state, silent)
            return True
        finally:
            state.env.pop("in_report_image")

    md = MarkdownIt("commonmark", {"html": False, "maxNesting": 32})
    md.enable(["table", "strikethrough"])
    md.use(tasklists_plugin).use(dollarmath_plugin, allow_labels=False, double_inline=True)
    # Consume forbidden URLs as inert placeholders, so their literal source
    # (e.g. a file:///Users/... path) does not leak into the exported text.
    # The link and image rules below apply separate destination allowlists.
    normalize = md.normalizeLink
    md.normalizeLink = lambda raw: _destination(normalize(raw))
    md.inline.ruler.before("escape", "report_ref", _reference)
    md.inline.ruler.at("image", picture)
    return md


def _expressions(source: str) -> tuple[str, ...]:
    found = []
    for block in _parser().parse(source):
        for token in block.children or ():
            if token.type == "report_ref":
                found.append(token.content)
            if token.type == "image" and token.attrs["src"].startswith("asset://"):
                found.append(token.attrs["src"])
    return tuple(found)


_small_expressions = lru_cache(maxsize=16)(_expressions)


def expressions(source: str) -> list[str]:
    """Return active references in source order, ignoring code, math and escapes."""
    if "{{" not in source and "!" not in source:
        return []
    parse = _small_expressions if len(source) <= 65536 else _expressions
    return list(parse(source))


@dataclass(frozen=True)
class Picture:
    load: Callable[[], bytes]
    alt: str
    width: str
    height: str


@dataclass(frozen=True)
class Rendered:
    """The body contains only trusted placeholders, never image bytes."""
    body: str
    images: tuple[Picture, ...]
    errors: tuple[str, ...]
    prefix: str


def _size(value, percentage=True):
    if percentage and re.fullmatch(r"(?:100|[1-9]\d?)%", value):
        return value
    if number := re.fullmatch(r"([1-9]\d{0,4})(?:px)?", value):
        return f"{min(16384, int(number[1]))}px"
    return "auto"


def _destination(href):
    try:
        parsed = urlsplit(href)
        web = parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None
        if href.startswith(("#", "asset://")) or web or parsed.scheme == "mailto":
            return href
    except ValueError:
        pass
    return "blocked:"


def _link(tokens, index, options, env):
    href = _destination(tokens[index].attrs.get("href", ""))
    if href != "blocked:" and not href.startswith("asset://"):
        return f'<a href="{escape(href)}" rel="noopener noreferrer nofollow">'
    if tokens[index].markup == "autolink":
        tokens[index + 1].content = "Blocked link"
    return "<a>"


def _highlight(code, language, attrs):
    if language not in {"python", "py", "python3"} or len(code) > 64 * 1024:
        return escape(code)
    from pygments import highlight
    from pygments.formatters import HtmlFormatter
    from pygments.lexers.python import PythonLexer

    return highlight(code, PythonLexer(), HtmlFormatter(nowrap=True))


def _table(rows):
    line = []
    for i, row in enumerate(rows):
        tag = "td" if i else "th"
        cells = "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in row)
        line.append(f"<tr>{cells}</tr>")
    return '<table><thead>' + line[0] + '</thead><tbody>' + "".join(line[1:]) + '</tbody></table>'


def render(source: str, resolver: Resolver | None = None, *, cancelled=lambda: False) -> Rendered:
    """Typeset a document without loading raster data or running embedded programs."""
    from secrets import token_hex
    from .equations import equation

    md = _parser()
    md.options["highlight"] = _highlight
    images, errors = [], {}
    prefix = f"@@WATCAD-{token_hex(16)}-"
    occurrence = 0
    svg_bytes = 0
    table_bytes = 0

    def fail(reason):
        errors[reason] = None
        return f'<span class="error" role="alert"><strong>Error</strong> · {escape(reason)}</span>'

    def formula(tokens, index, options, env):
        nonlocal svg_bytes
        if cancelled():
            raise InterruptedError
        token = tokens[index]
        block = token.type != "math_inline"
        source = token.content.strip()
        if svg_bytes > 32 * 1024**2:
            return fail("Too much equation data. Split this report into smaller sections.")
        try:
            svg = equation(source, block)
        except (ValueError, OverflowError, UnicodeError) as exc:
            return fail(f"Math · {exc}")
        svg_bytes += len(svg)
        kind = "block" if block else "inline"
        return f'<span class="math {kind}" aria-label="{escape(source)}">{svg}</span>'

    def reference(tokens, index, options, env):
        nonlocal occurrence, table_bytes
        if cancelled():
            raise InterruptedError
        token = tokens[index]
        embedded = token.type == "image"
        expr = token.attrs["src"] if embedded else token.content
        if embedded and not expr.startswith("asset://"):
            return fail("External image blocked. Insert an embedded image.")
        if expr.startswith("asset://") and len(expr[8:].encode()) <= 256:
            target_index = occurrence
            occurrence += 1
        else:
            target_index = -1
        if resolver is None:
            return fail("Unbound reference.")
        value = resolver(expr, target_index)
        warning = fail(value.error) if value.error else ""
        tooltip = f' title="{escape(value.tooltip)}"' if value.tooltip else ""
        if value.image:
            attrs = token.meta.get("display", {})
            align = attrs.get("align")
            align = align if align in ("left", "right") else "center"
            caption = escape(attrs.get("caption", ""))
            if caption:
                caption = f'<span class="caption">{caption}</span>'
            alt = attrs.get("alt", token.content if embedded else expr)
            alt = re.sub(r"\\([\\\[\]])", r"\1", alt)
            width = _size(attrs.get("width", ""))
            height = _size(attrs.get("height", ""), False)
            marker = prefix + str(len(images)) + "@@"
            images.append(Picture(value.image, alt, width, height))
            return (f'<span class="picture" style="text-align:{align}"{tooltip}>'
                    f'{warning}{marker}{caption}</span>')
        if value.table:
            if table_bytes >= 32 * 1024**2:
                return fail("Too much table data. Split this report into smaller sections.")
            table = _table(value.table)
            table_bytes += len(table.encode())
            return warning + table
        if value.text:
            return f'<span class="value"{tooltip}>{escape(value.text)}</span>' + warning
        return warning

    md.renderer.rules.update(
        link_open=_link, image=reference, report_ref=reference, math_inline=formula,
        math_inline_double=formula, math_block=formula,
    )
    # A table reference standing alone replaces its paragraph entirely.
    env = {}
    tokens = md.parse(source, env)
    for i, token in enumerate(tokens):
        if token.type == "inline" and len(token.children or ()) == 1:
            if token.children[0].type == "report_ref" and tokens[i-1].type == "paragraph_open":
                tokens[i - 1].tag = tokens[i + 1].tag = "div"
    body = md.renderer.render(tokens, md.options, env)
    return Rendered(body, tuple(images), tuple(errors), prefix)


def segments(report: Rendered):
    """Yield HTML and image references separately to support lazy views and streaming."""
    start = 0
    for i, picture in enumerate(report.images):
        placeholder = f"{report.prefix}{i}@@"
        pos = report.body.index(placeholder, start)
        yield report.body[start:pos]
        yield picture
        start = pos + len(placeholder)
    yield report.body[start:]


def image_tag(picture: Picture, src: str) -> str:
    style = f"width:{picture.width};height:{picture.height}"
    return f'<img loading="lazy" style="{style}" alt="{escape(picture.alt)}" src="{src}">'


@lru_cache(maxsize=1)
def _css():
    from pathlib import Path
    return Path(__file__).with_name("report.css").read_text(encoding="utf-8")


def header(title="Report", *, author="", date="", version="", dark=False, preview=False):
    source = "watcad-report:" if preview else "data:"
    policy = ("default-src 'none'; script-src 'none'; base-uri 'none'; object-src 'none'; "
              f"style-src 'unsafe-inline'; img-src {source}; form-action 'none'")
    theme = ' class="dark"' if dark else ""
    meta = " · ".join(escape(value) for value in (author, date, version) if value)
    heading = ""
    if not preview and (meta or title):
        heading = f'<header><strong>{escape(title)}</strong><span>{meta}</span></header>'
    return (
        '<!doctype html>\n<html lang="ja"><head><meta charset="UTF-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        '<meta name="referrer" content="no-referrer"><meta http-equiv="x-dns-prefetch-control" content="off">\n'
        f'<title>{escape(title)}</title><style>{_css()}</style></head>\n'
        f'<body{theme}><main>{heading}\n'
    )


FOOTER = "\n</main></body></html>\n"
