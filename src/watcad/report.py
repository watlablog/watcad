"""Software rendering and a self-contained HTML inspection report."""

from __future__ import annotations

import base64
from html import escape
import os
from pathlib import Path

import numpy as np

from .geometry import section_loops
from .rendering import BASIS, rasterize

LABELS = {0: "Solid plate", 1: "One through-hole", 4: "Four through-holes"}


def render_case(snapshot: dict, hole_count: int, output: Path) -> list[Path]:
    os.environ.setdefault("MPLCONFIGDIR", str(output / ".matplotlib"))
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.collections import PolyCollection

    mesh = snapshot["mesh"]
    points = np.asarray(mesh["points"])
    triangles = points[np.asarray(mesh["triangles"])]
    normals = np.asarray(mesh["face_normals"])
    images = []
    with plt.rc_context({"font.family": "DejaVu Sans", "font.size": 10}):
        for view in ("iso", "top", "section"):
            fig = plt.figure(figsize=(10, 6), facecolor="white", layout="constrained")
            if view == "iso":
                ax = fig.add_subplot()
                raster, extent = rasterize(mesh)
                ax.imshow(raster, extent=extent, origin="lower", interpolation="none")
                anchor = np.array([extent[0] + 10, extent[2] + 8])
                for i, (label, color) in enumerate(zip("XYZ", ("#a74038", "#42814e", "#3867ad"), strict=True)):
                    end = anchor + BASIS[i, :2] * 12
                    ax.annotate("", xy=end, xytext=anchor, arrowprops={"arrowstyle": "->", "color": color})
                    ax.text(*end, label, color=color)
                ax.set_axis_off()
            else:
                ax = fig.add_subplot()
                if view == "top":
                    # Project actual top-facing triangles; never perform Delaunay
                    # triangulation, which would cover the holes.
                    top = normals[:, 2] > .99
                    ax.add_collection(PolyCollection(triangles[top, :, :2], facecolors="#7aafc9",
                                                     edgecolors="none", antialiased=False))
                    for edge in mesh["edges"]:
                        edge = np.asarray(edge)
                        if np.all(np.abs(edge[:, 2] - 10) < 1e-5):
                            ax.plot(edge[:, 0], edge[:, 1], color="#243746", linewidth=1)
                else:
                    loops = section_loops(snapshot["section"])
                    for i, loop in enumerate(loops):
                        ax.fill(loop[:, 0], loop[:, 1], facecolor="#7aafc9" if i == 0 else "white",
                                edgecolor="#243746", linewidth=1)
                ax.set(xlim=(-4, 104), ylim=(-4, 64), xlabel="X (mm)", ylabel="Y (mm)", aspect="equal")
                ax.set_xticks([0, 10, 50, 90, 100])
                ax.set_yticks([0, 10, 30, 50, 60])
                ax.grid(color="#dce4e8", linewidth=.5)
                ax.set_axisbelow(True)
            title = {"iso": "Oblique view / kernel tessellation", "top": "Top view / Z = 10 mm",
                     "section": "Kernel section / Z = 5 mm"}[view]
            ax.set_title(f"{LABELS[hole_count]}  |  {title}\n100 x 60 x 10 mm; hole diameter 6 mm", pad=16)
            path = output / f"plate-{hole_count}-{view}.png"
            fig.savefig(path, dpi=160)
            plt.close(fig)
            images.append(path)
    return images


def write_html(results: list[dict], metadata: dict, output: Path) -> Path:
    passed = all(case["passed"] for case in results)
    cards = []
    for case in results:
        status = "合格" if case["passed"] else "不合格"
        parts = [f'<section><h2>穴 {case["hole_count"]} 個 <span class="badge">{status}</span></h2>']
        if "error" in case:
            parts.append(f'<p class="failure">{escape(case["error"])}</p>')
        else:
            m = case["snapshot"]["metrics"]
            expected = case["expected"]
            actual_center = ", ".join(f"{v:.8f}" for v in m["centroid"])
            expected_center = ", ".join(f"{v:.8f}" for v in expected["centroid"])
            actual_bounds = " 〜 ".join("(" + ", ".join(f"{v:.5f}" for v in p) + ")" for p in m["bounds"])
            error = abs(m["volume"] - expected["volume"]) / expected["volume"]
            parts.append(f'<table><tr><th>測定</th><th>実測値</th><th>理論値</th></tr>'
                         f'<tr><td>体積 mm³</td><td>{m["volume"]:.9f}</td><td>{expected["volume"]:.9f}</td></tr>'
                         f'<tr><td>重心 mm</td><td>({actual_center})</td><td>({expected_center})</td></tr>'
                         f'<tr><td>外形 mm</td><td>{actual_bounds}</td><td>(0,0,0) 〜 (100,60,10)</td></tr>'
                         f'<tr><td>材料ソリッド数</td><td>{m["solid_count"]}</td><td>1</td></tr>'
                         f'<tr><td>体積の相対誤差</td><td>{error:.3e}</td><td>許容値 1e-6</td></tr></table>')
            for image in case.get("images", []):
                data = base64.b64encode((output / image).read_bytes()).decode("ascii")
                parts.append(f'<img src="data:image/png;base64,{data}" alt="{escape(image)}">')
            parts.append('<details open><summary>検査項目</summary><ul>')
            for check in case["checks"]:
                cls = "" if check["passed"] else ' class="failure"'
                label = "✓" if check["passed"] else "✗"
                parts.append(f'<li{cls}>{label} {escape(check["name"])} <small>{escape(check["detail"])}</small></li>')
            parts.append('</ul></details>')
        parts.append('</section>')
        cards.append("".join(parts))
    source = escape(str(metadata["kernel_commit"]))
    page = '''<!doctype html><html lang="ja"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>WATCAD M1 検証レポート</title>
<style>body{margin:0;background:#edf2f5;color:#213541;font:16px/1.7 -apple-system,BlinkMacSystemFont,sans-serif}
main{max-width:1100px;margin:auto;padding:32px 20px}h1{margin-bottom:8px}h2{border-bottom:1px solid #dce4e8;padding-bottom:12px}
section{background:white;border:1px solid #dce4e8;border-radius:12px;margin:24px 0;padding:24px}img{display:block;width:100%;height:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}td,th{padding:10px;text-align:left;border-bottom:1px solid #e4eaee}
.badge{font-size:14px;background:#e8f2ed;padding:4px 12px;border-radius:20px}.failure{color:#b52626}small{color:#526a78}
code{overflow-wrap:anywhere}details{margin-top:20px}footer{font-size:13px;color:#526a78}nav{display:flex;gap:16px;flex-wrap:wrap}
@media(max-width:650px){section{padding:14px}table{font-size:12px}td,th{padding:6px}}</style><main>
'''
    page += f'<h1>WATCAD M1 · 形状と計測</h1><p><strong>{"全3ケース合格" if passed else "不合格のケースがあります"}</strong></p>'
    page += '<p>同じ100 × 60 × 10 mmの板を、穴なし・1穴・4穴で比較します。形状生成と計測は実際のSMLib、画像はその三角形メッシュと断面から作成しています。</p>'
    page += '<p>単位：mm / mm³ · 平行投影 · 同一縮尺 · 穴径6 mm · 1穴は左手前の(10,10)。1穴の重心は中央から移動します。</p>'
    page += "".join(cards)
    page += f'<footer>生成日時：{escape(metadata["created_at"])}<br>Python {escape(metadata["python"])} / {escape(metadata["platform"])}<br>SMLib source: <code>{source}</code><br>体積はBRepの数値積分値。画像のメッシュ近似とは分けて検証しています。面番号は形状ごとの識別子で、永続参照ではありません。</footer></main></html>'
    path = output / "report.html"
    path.write_text(page, encoding="utf-8")
    return path
