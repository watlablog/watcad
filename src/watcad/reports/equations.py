"""MathJax → passive SVG, independent of the GUI, Node.js and system TeX.

Only bundled WATCAD code enters the isolated runtime. TeX is a data argument,
and the interpreter has no filesystem, network or Python callbacks.
"""
from __future__ import annotations

from functools import lru_cache
import gzip
from pathlib import Path
import re
import threading
from xml.etree import ElementTree

_THREADS = threading.local()
_SVG = "http://www.w3.org/2000/svg"
_TAGS = {"svg", "g", "path", "rect", "line", "polyline", "polygon", "circle", "ellipse", "text"}
_ATTRS = {
    "x", "y", "width", "height", "viewBox", "transform", "d", "stroke-width", "points",
    "font-family", "font-size", "font-style", "font-weight", "x1", "x2", "y1", "y2",
    "cx", "cy", "r", "rx", "ry", "stroke-dasharray", "stroke-linecap", "stroke-linejoin",
    "preserveAspectRatio", "text-anchor", "vector-effect",
}


def _clean(xml: str) -> str:
    """Keep only passive drawing primitives, dropping TeX metadata, links and styles."""
    if "<!" in xml or "<?" in xml or not xml.startswith("<svg "):
        raise ValueError("Unsupported equation output.")
    root = ElementTree.fromstring(xml)
    for item in root.iter():
        item.tag = item.tag.removeprefix("{" + _SVG + "}")
        if item.tag not in _TAGS or item.get("data-mml-node") == "merror":
            raise ValueError("Unsupported math element.")
        for name, value in list(item.attrib.items()):
            if (name in _ATTRS and re.fullmatch(r"[\w.,() +\-/%]+", value, re.ASCII)
                    and "url" not in value.lower()):
                continue
            if name in {"stroke", "fill"} and value in {"currentColor", "none", "transparent"}:
                continue
            if name == "style" and re.fullmatch(r"vertical-align: -?[\d.]+ex;", value):
                continue
            del item.attrib[name]
    root.set("xmlns", _SVG)
    root.set("role", "img")
    return ElementTree.tostring(root, encoding="unicode")


@lru_cache(maxsize=64)
def equation(source: str, display: bool) -> str:
    """Return a static equation or raise ValueError scoped to this expression."""
    import quickjs

    if not source or len(source) > 8192:
        raise ValueError("Equations must contain 1–8,192 characters.")
    if not hasattr(_THREADS, "typeset"):
        ctx = quickjs.Context()
        ctx.set_memory_limit(64 * 1024**2)
        ctx.set_max_stack_size(512 * 1024)
        code = Path(__file__).with_name("mathjax") / "renderer.js.gz"
        ctx.eval(gzip.decompress(code.read_bytes()).decode("utf-8"))
        ctx.set_time_limit(0.25)
        _THREADS.typeset = ctx.get("watcadMath")
    try:
        return _clean(_THREADS.typeset(source, display))
    except quickjs.JSException as exc:
        reason = str(exc).split("\n", 1)[0].removeprefix("Error: ")[:160]
        raise ValueError(reason or "Invalid equation.") from exc
    except (ElementTree.ParseError, RecursionError) as exc:
        raise ValueError("Invalid equation.") from exc
