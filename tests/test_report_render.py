"""Static markup and exchange boundaries. No browser, CAD engine or interpreter for user code."""
from base64 import b64decode
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import re

from PIL import Image
import pytest

from watcad.reports.equations import equation
from watcad.reports.export import _stage, export_html
from watcad.reports.render import Resolved, expressions, render, segments


def _image():
    buffer = BytesIO()
    Image.new("RGBA", (400, 200), (120, 60, 192, 40)).save(buffer, "PNG")
    return buffer.getvalue()


def test_active_references_and_occurrences_only():
    md = r"""
![one](asset://a){width=40% caption="A & B" align=left}

{{ beam.values["a}}b"]:.1f }} \{{ quoted }} $x_{{i}}$

![two](asset://a){width=100px height=70px align=right}

$$
I = \frac{{b}{{h}^3}}{12}
$$

~~~python
{{ ignored }}
![ignore](asset://b)
~~~
"""
    calls = []

    def resolve(expr, occurrence):
        calls.append((expr, occurrence))
        if occurrence != -1:
            return Resolved(image=_image, tooltip=f"inserted {occurrence}")
        return Resolved(text="3.5")

    expected = ["asset://a", 'beam.values["a}}b"]:.1f', "asset://a"]
    assert expressions(md) == expected
    assert expressions(chr(96) + "{{ code }}" + chr(96)) == []
    report = render(md, resolve)
    assert calls == list(zip(expected, [0, -1, 1]))
    assert not report.errors
    assert "3.5" in report.body and "A &amp; B" in report.body
    assert "inserted 0" in report.body and "inserted 1" in report.body
    assert "text-align:right" in report.body
    assert [(p.width, p.height) for p in report.images] == [("40%", "auto"), ("100px", "70px")]
    assert list(segments(report))[1::2] == list(report.images)


def test_markdown_math_and_table():
    md = r"""# 片持ち梁

**比較** と *検証*、$L$ と $E$

- [ ] 未完了
- [x] 完了

1. 測定
2. 評価

> 背景

---

| 測定 | 理論 |
|:---|---:|
| {{ beam.values.fem }} | 1 |

{{ beam.values }}

~~~python
raise RuntimeError("must not run")
~~~
"""
    def resolve(expr, pos):
        if expr == "beam.values":
            return Resolved(table=(("Name", "Unit"), ("<I>", "mm^4")))
        return Resolved(text="1.23")

    report = render(md, resolve)
    assert not report.errors
    assert report.body.startswith("<h1>片持ち梁</h1>")
    assert report.body.count("<svg ") == 2
    assert report.body.count("<table>") == 2
    assert "1.23" in report.body and "&lt;I&gt;" in report.body
    assert all(mark in report.body for mark in (
        "<blockquote>", "<strong>", "<em>", "<ol>", "<hr", 'type="checkbox"', "checked",
        'class="language-python"', 'class="k"', "must not run"))


@pytest.mark.parametrize("expr", [
    r"I = \frac{bh^3}{12}",
    r"\mathbf{K}=\begin{bmatrix}k_{11}&k_{12}\\k_{21}&k_{22}\end{bmatrix}",
    r"\begin{aligned}x&=1\\y&=2\end{aligned}",
    r"\begin{cases}1&x>0\\0&x<0\end{cases}",
    r"\sqrt{\alpha^2+\beta^2}+\sum_{i=1}^N \vec{u}_i",
    r"\int_0^L \frac{\partial f}{\partial x}\,dx",
    r"\mathbf{M}\ddot{\mathbf{x}}+\mathbf{C}\dot{\mathbf{x}}+\mathbf{K}\mathbf{x}=\mathbf{F}(t)",
    r"\text{荷重 } F_z",
])
def test_offline_svg_equations(expr):
    svg = equation(expr, True)
    assert svg.startswith("<svg ") and "<path " in svg
    assert "href=" not in svg and "<script" not in svg and "data-latex" not in svg
    assert "currentColor" in svg and "viewBox" in svg


def test_invalid_math_is_local():
    doc = render(r"$\unknown$ and $\href{https://example.org}{link}$ and $\sqrt{2}$")
    assert len(doc.errors) == 2 and doc.body.count("<svg ") == 1
    assert "Error" in doc.body and "Undefined control sequence" in doc.body
    with pytest.raises(ValueError):
        equation("a" * 8193, False)


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_output_is_passive_and_escaped(tmp_path):
    hostile = '"><script>run()</script>'
    md = r"""
<script>alert(1)</script>

[JS](javascript:alert(1)) [Unsafe](file:///Users/secret/file.txt)
![fs](file:///Users/secret/image.png) ![web](https://example.com/secret.png)
![payload](data:image/svg+xml;base64,XYZ)
[Web](https://example.org/info)
{{ beam.values }}
{{ beam.values.x }}
![ok](asset://id){width=70% align=center caption="<script>run()</script>"}

$\text{<script>}$
"""
    def resolve(expr, pos):
        if expr == "beam.values":
            return Resolved(table=((hostile,), (hostile,)))
        if expr.startswith("asset://"):
            return Resolved(image=_image, tooltip=hostile)
        return Resolved(text=hostile, error=hostile)

    target = tmp_path / "report.html"
    errors = export_html(target, md, resolve, title=hostile, author=hostile)
    html = target.read_text()
    assert errors and "External image blocked" in html
    assert "file:///Users" not in html and "secret.png" not in html
    assert "script-src 'none'" in html and "base-uri 'none'" in html
    assert "<script" not in html and "&lt;script&gt;" in html
    tags = Tags(html).tags
    for tag, attrs in tags:
        assert tag not in ("script", "iframe", "object", "embed", "base", "link")
        assert not any(k.startswith("on") for k in attrs)
        if "href" in attrs:
            assert attrs["href"] == "https://example.org/info"
        if "src" in attrs:
            assert attrs["src"].startswith("data:image/png;base64,")
    assert sum(tag == "img" for tag, attrs in tags) == 1


def test_offline_report_includes_only_referenced_images_and_static_math(tmp_path):
    payload = _image()
    refs = []

    def resolve(expr, index):
        refs.append((expr, index))
        if expr == "beam.values.x":
            return Resolved(text="0.123", error="Update Required")
        if expr == "beam.figures[0]":
            return Resolved(image=lambda: payload)
        return Resolved(error="Broken Reference")

    md = r"""# 梁

$$\frac{2}{3}$$

{{ beam.values.x }} {{ absent }}
{{ beam.figures[0] }}{width=65% caption="Comparison"}
"""
    out = tmp_path / "output.html"
    warnings = export_html(out, md, resolve, title="Beam", preset="Custom", max_width=120)
    assert warnings == ("Update Required", "Broken Reference")
    assert refs == [("beam.values.x", -1), ("absent", -1), ("beam.figures[0]", -1)]
    html = out.read_text()
    assert "<svg " in html and "0.123" in html
    assert "<strong>Error</strong> · Update Required" in html
    assert "Broken Reference" in html and "Comparison" in html
    assert "<style>" in html and "@media print" in html
    assert "@@WATCAD-" not in html
    data = b64decode(re.search(r'data:image/png;base64,([^"]+)', html)[1], validate=True)
    assert Image.open(BytesIO(data)).size == (120, 60)
    assert Image.open(BytesIO(payload)).size == (400, 200)


def test_export_failure_leaves_previous_file_and_cleans_staging(tmp_path):
    out = tmp_path / "existing.html"
    out.write_text("old")
    with pytest.raises(ValueError, match="Unbound"):
        export_html(out, "{{ missing }}", allow_errors=False)
    with pytest.raises(ValueError, match="destination"):
        export_html(tmp_path / "existing.watPart", "")
    with pytest.raises(InterruptedError):
        _stage(out, "new", None, title="Beam", cancelled=lambda: True)
    assert out.read_text() == "old"
    assert list(tmp_path.iterdir()) == [out]


def test_invalid_or_unavailable_image_does_not_disclose_a_local_path(tmp_path):
    def missing():
        raise OSError("file:///secret/file.png")

    out = tmp_path / "report.html"
    errors = export_html(out, "![bad](asset://id)", lambda *args: Resolved(image=missing))
    assert errors and "Error" in out.read_text() and "secret" not in out.read_text()


def test_text_longer_than_set_html_limit():
    report = render("a" * (2 * 1024 * 1024 + 10))
    assert report.body.endswith("aaaa</p>\n")
