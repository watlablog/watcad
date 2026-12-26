"""Local HTML and publication images, rendered without Qt or a graphics driver."""
from __future__ import annotations

from html import escape

import numpy as np

from .facets import boundary, connectivity

STYLE = """
body{margin:0;background:#edf3f6;color:#193345;font:16px/1.6 -apple-system,BlinkMacSystemFont,sans-serif}
main{margin:auto;max-width:1080px;padding:28px 4% 64px}
h1{line-height:1.3}h2{margin:32px 0 8px;font-size:1.3em}
header{border-bottom:3px solid #0a988d;padding-bottom:16px}
strong,a{color:#006e69}small,figcaption{color:#425e72}
section,figure,table{border-radius:10px;background:white;margin:12px 0}
section,figure{padding:14px}img{width:100%;display:block}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{text-align:right;border-bottom:1px solid #d8e4e9;padding:8px}
td:first-child,th:first-child{text-align:left}
.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.fail{color:#a52a1a}pre{white-space:pre-wrap;overflow-wrap:anywhere}
"""


def document(title, content):
    return (f'<!doctype html><html lang="ja"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style><main>'
            f'<header><strong>WATCAD　/　SIMULATION</strong><h1>{escape(title)}</h1></header>'
            f'{content}</main></html>')


def table(headers, rows):
    def row(items, tag):
        return "<tr>" + "".join(f"<{tag}>{escape(str(x))}</{tag}>" for x in items) + "</tr>"
    return '<div style="overflow:auto"><table>' + row(headers, "th") + "".join(
        row(r, "td") for r in rows) + "</table></div>"


def figure(path, caption):
    return (f'<figure><img src="{path}" alt="{escape(caption)}">'
            f'<figcaption>{escape(caption)}</figcaption></figure>')


def _projection(points):
    # Aim along the short dimensions so even a very slender beam fills the frame.
    axes = np.eye(3)[np.argsort(-np.ptp(points, axis=0), kind="stable")]
    right, back, up = axes
    if np.linalg.det(axes) < 0:
        back = -back
    eye = .36 * right - back + .52 * up
    eye /= np.linalg.norm(eye)
    horizontal = np.cross(up, eye)
    horizontal /= np.linalg.norm(horizontal)
    return np.column_stack((horizontal, np.cross(eye, horizontal), eye))


def _render(result, folder):
    from matplotlib import colormaps, colors
    from matplotlib.collections import PolyCollection
    from matplotlib.figure import Figure
    from matplotlib.cm import ScalarMappable

    a, mesh = result.arrays, result.mesh
    coords = a["nodes"]
    project = _projection(coords)
    center = coords.mean(axis=0)
    u = a["displacement_mm"]
    magnitude = np.linalg.norm(u, axis=1)
    scale = round(.12 * np.ptp(coords, axis=0).max() / result.max_displacement_mm, 3) \
        if result.max_displacement_mm > 0 else 1.
    scale = max(1., min(1e6, scale))
    undeformed = (coords - center) @ project
    deformed = (coords - center + scale * u) @ project
    faces, tri, subtri = boundary(mesh, connectivity(a))

    def draw(name, xyz, values=None, unit=None, original=False):
        fig = Figure(figsize=(8, 3.7), dpi=155, facecolor="#f5f8fb")
        ax = fig.add_axes([.025, .18 if unit else .06, .95, .75 if unit else .88])
        ax.axis("off")
        ax.set_aspect("equal", adjustable="box")
        if original:
            # Faint reference silhouette in the same projection.
            ax.add_collection(PolyCollection(undeformed[tri, :2], facecolors="#dfE7ef",
                                             edgecolors="#c5d4df", linewidths=.12))
        points = xyz[subtri if original else tri]
        a0, a1, a2 = points[:, ::points.shape[1]//3].transpose(1, 0, 2)
        normals = np.cross(a1 - a0, a2 - a0)
        order = np.argsort(points[:, :, 2].mean(axis=1))
        order = order[normals[order, 2] > 0]
        if unit:
            vmax = result.max_displacement_mm if original else result.max_von_mises_mpa
            mapper = ScalarMappable(colors.Normalize(0., vmax or 1.), colormaps["viridis"])
            rgba = mapper.to_rgba(values[order])
            cb = fig.colorbar(mapper, cax=fig.add_axes([.23, .112, .54, .036]), orientation="horizontal")
            cb.ax.tick_params(labelsize=8, colors="#274258")
            cb.outline.set_visible(False)
            fig.text(.8, .12, unit, fontsize=9, color="#274258")
            if original:
                fig.text(.035, .905, f"Deformation  × {scale:g}", color="#274258", fontsize=9)
            edges = "face"
        else:
            light = np.array([-.34, .6, .72])
            ns = normals[order]
            shade = (ns @ light / np.linalg.norm(ns, axis=1)).clip(0., 1.)
            rgba = np.array([.57, .74, .82]) + shade[:, None] * .15
            edges = "#40617a"
        ax.add_collection(PolyCollection(points[order, :, :2], facecolors=rgba, edgecolors=edges,
                                         linewidths=.25 if unit else .4))
        ax.autoscale_view()
        ax.margins(.035)
        fig.savefig(folder / f"{name}.png")
        fig.clear()

    draw("mesh", undeformed)
    draw("displacement", deformed, magnitude[subtri].mean(axis=1), "mm", True)
    draw("stress", undeformed, a["von_mises_MPa"][faces], "MPa")
    return scale


def write_report(result, folder):
    images = folder / "images"
    images.mkdir()
    scale = _render(result, images)
    m, s = result.metrics, result.study
    mat, q = m["material"], m["quality"]
    kind = "TET10" if "tetra10" in result.arrays else "TET4"
    geometry = "曲辺" if s.get("mesh", {}).get("geometry") == "curved" else "直辺"
    summary = [
        ("要素 / 形状補間", f"{kind} / {geometry}"),
        ("PartBody", m["source"]["name"]),
        ("材料", f"{mat['name']}　E = {mat['young_modulus_gpa']:g} GPa, ν = {mat['poisson_ratio']:g}, "
                f"ρ = {mat['density']:g} kg/m³"),
        ("体積 / 表面メッシュの目標寸法", f"{q['size_mm']:g} / {q['surface_size_mm']:g} mm"),
        ("節点 / 要素 / 自由度", f"{m['nodes']:,} / {m['elements']:,} / {m['dofs']:,}"),
        ("CAD体積 / メッシュ体積", f"{q['cad_volume_mm3']:.6g} / {q['volume_mm3']:.6g} mm³"),
        ("体積誤差 / 最大面積誤差", f"{q['volume_error']:.4%} / {q['max_face_area_error']:.4%}"),
        ("最小要素品質（正四面体 = 1）", f"{q['min_quality']:.5g}"),
        ("最大変位", f"{result.max_displacement_mm:.7g} mm"),
        ("最大ミーゼス応力（要素重心）", f"{result.max_von_mises_mpa:.7g} MPa"),
        ("メッシュ / 組立 / 求解", f"{m['mesh_s']:.3f} / {m['assembly_s']:.3f} / {m['solve_s']:.3f} s"),
        ("力 / モーメントの釣り合い誤差", f"{m['force_error']:.3%} / {m['moment_error']:.3%}"),
    ]
    if "strain_energy_Nmm" in m:
        summary.append(("ひずみエネルギー", f"{m['strain_energy_Nmm']:.7g} N·mm"))
    for key, label in (("max_aspect_ratio", "最大アスペクト比"), ("min_jacobian_mm3", "最小ヤコビアン [mm³]"),
                       ("min_scaled_jacobian", "最小スケールドヤコビアン"),
                       ("negative_jacobians", "負のヤコビアンを検出した要素数"),
                       ("max_deviation_mm", "CAD 表面との最大偏差（サンプル点、mm）")):
        if q.get(key) is not None:
            summary.append((label, f"{q[key]:.6g}"))
    content = "".join(f'<p class="fail">Warning　{escape(text)}</p>' for text in m.get("warnings", ()))
    content += table(("項目", "解析値"), summary)
    if q.get("distributions"):
        content += "<h2>境界の分割</h2>" + table(
            ("条件", "指定分割数", "実測分割数", "コーナー節点数", "総節点数"),
            [(d["name"], d["requested"], " / ".join(map(str, d["counts"])), d["corner_nodes"], d["nodes"])
             for d in q["distributions"]])
    content += "<h2>境界条件</h2>"
    supports = []
    vertices = iter(m.get("vertex_points_mm", ()))
    for item in s["restraints"] + s["loads"]:
        target = item.get("faces", "全体")
        if "vertex" in item:
            target = f"頂点 {next(vertices, '?')} mm"
        fields = " ".join(f"{k} = {v}" for k, v in item.items() if k not in ("type", "faces", "vertex"))
        supports.append((item["type"], target, fields or "0 mm"))
    content += table(("種類", "対象", "値（グローバル XYZ）"), supports)
    if m.get("traction_resultants"):
        content += table(("分布表面力", "合力 [N]", "原点まわり [N·mm]"),
                         [(i, row["force_N"], row["moment_Nmm"])
                          for i, row in enumerate(m["traction_resultants"], 1)])
    content += table(("原点基準", "X", "Y", "Z"), [
        (key, *(f"{value:.7g}" for value in m[key]))
        for key in ("force_N", "reaction_N", "force_moment_Nmm", "reaction_moment_Nmm")])
    if m.get("face_changes"):
        content += "<h2>再計算で更新された面</h2>" + table(("面", "重心 mm", "面積 mm²"), [
            (f"{c['group']} / {c['face']}", f"{c['before']['center_mm']} → {c['after']['center_mm']}",
             f"{c['before']['area_mm2']:.6g} → {c['after']['area_mm2']:.6g}") for c in m["face_changes"]])
    content += "<h2>計算結果</h2>"
    content += figure("images/mesh.png", "表面メッシュと四面体要素の境界")
    content += figure("images/displacement.png", f"変位の大きさ。変形倍率 {scale:g} 倍、薄い灰色が変形前。")
    content += figure("images/stress.png", "変形前の形状に表示したミーゼス応力。要素重心の値を使用。")
    content += ('<p>微小変形・等方線形弾性を仮定。固定境界付近の局所ピークはメッシュに依存します。</p>'
                '<a href="study.json">解析条件</a>　<a href="summary.json">数値・実行環境</a>　'
                '<a href="solver.log">実行ログ</a>')
    (folder / "report.html").write_text(document(s["name"], content), encoding="utf-8")
