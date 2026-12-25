"""End-to-end CAD benchmarks. Every solution uses the same worker as user studies."""
from __future__ import annotations

from html import escape

import numpy as np

from ..materials import preset
from ..samples import ROOT
from .part import load_part
from .report import document, figure, table
from .result import output_path
from .solver import beam_metrics
from .study import StaticStudy, write_json

LENGTH, WIDTH, HEIGHT, FORCE, E = 200., 20., 10., 100., 205000.
I = WIDTH * HEIGHT**3 / 12
TIP = -FORCE * LENGTH**3 / (3 * E * I)
STRESS = FORCE * LENGTH * HEIGHT / (4 * I)
LEVELS = (("coarse", 10.), ("medium", 5.), ("fine", 2.5))


def _test(name, actual, target, tolerance):
    error = abs(actual - target) / abs(target) if target else abs(actual)
    return dict(name=name, actual=float(actual), target=target, error=float(error),
                tolerance=tolerance, passed=bool(error <= tolerance))


def _check_beam(rows):
    fine = rows[-1]
    checks = [_test("先端平均 Uz [mm]", fine["tip_uz_mm"], TIP, .02),
              _test("中央上面 σxx [MPa]", fine["top_mpa"], STRESS, .05),
              _test("中央下面 σxx [MPa]", fine["bottom_mpa"], -STRESS, .05),
              _test("固定端 Rz [N]", fine["reaction_N"][2], FORCE, .001),
              _test("固定端 My [N·mm]", fine["fixed_moment_Nmm"][1], -FORCE * LENGTH, .001),
              _test("中 → 細の変化率", abs(rows[-2]["tip_uz_mm"] / fine["tip_uz_mm"] - 1), 0., .01)]
    for key, label in (("force_error", "力"), ("moment_error", "モーメント")):
        checks.append(_test(f"3段階で最大の{label}の釣り合い誤差", max(r[key] for r in rows), 0., .001))
    return checks


def _beam(folder):
    part = load_part(ROOT / "basics/Cantilever Beam.watPart")
    if part.material != preset("SS400"):
        raise ValueError("The verification beam requires the bundled SS400 material.")
    for name, x in (("FixedEnd", 0.), ("LoadedEnd", LENGTH)):
        part.define_group(name, [f for f in part.faces if np.isclose(f.center_mm[0], x)])
    study = StaticStudy(part, "Cantilever Beam")
    study.clamp("FixedEnd")
    study.force("LoadedEnd", (0, 0, -FORCE))
    rows = []
    for label, size in LEVELS:
        print(f"Beam · {label} · {size:g} mm", flush=True)
        study.set_mesh(size)
        result = study.solve()
        metrics = result.metrics
        metrics.update(beam_metrics(result.mesh, result.arrays))
        metrics["fixed_moment_Nmm"] = (metrics["reaction_moment_Nmm"] -
            np.cross([0., WIDTH / 2, HEIGHT / 2], metrics["reaction_N"])).tolist()
        metrics.update(size_mm=size, case=label, tip_error=abs(metrics["tip_uz_mm"] / TIP - 1))
        rows.append(metrics)
        result.save(folder / label)
    return rows, _check_beam(rows)


def _plate(folder):
    print("Four-Hole Plate · cylindrical faces", flush=True)
    part = load_part(ROOT / "basics/Plate.watPart")
    holes = [f for f in part.faces if f.kind == "cylinder"]
    if len(holes) != 4:
        raise ValueError("Expected four cylindrical hole walls.")
    part.define_group("Supports", [f for f in holes if f.center_mm[0] < 50])
    part.define_group("LoadedHoles", [f for f in holes if f.center_mm[0] > 50])
    study = StaticStudy(part, "Four-Hole Plate", material=preset("SS400"))
    study.set_mesh(6)
    study.clamp("Supports")
    study.force("LoadedHoles", (0, 0, -100))
    result = study.solve()
    m, a = result.metrics, result.arrays
    checks = [_test("CAD体積との相対差", m["quality"]["volume_error"], 0., .01),
              _test("全体 Rz [N]", m["reaction_N"][2], 100., .001),
              _test("全体 My [N·mm]", m["reaction_moment_Nmm"][1], -9000., .001),
              _test("力の釣り合い誤差", m["force_error"], 0., .001),
              _test("モーメントの釣り合い誤差", m["moment_error"], 0., .001)]
    for face in holes:
        x, y = face.center_mm[:2]
        # Restrict checks to a neighbourhood of each individual hole. This
        # catches a wrong face tag even when the total applied load is correct.
        near = np.linalg.norm(a["nodes"][:, :2] - [x, y], axis=1) < 3.01
        if not near.any():
            raise ValueError(f"No nodes at {face.label}.")
        if x > 50:
            checks.append(_test(f"穴 ({x:.0f}, {y:.0f}) 荷重 [N]", a["load_N"][near, 2].sum(), -50., .001))
        else:
            checks.append(_test(f"穴 ({x:.0f}, {y:.0f}) 固定部変位 [mm]",
                                np.abs(a["displacement_mm"][near]).max(), 0., 1e-10))
    result.save(folder / "plate")
    return m, checks


def _plot(rows, folder):
    from matplotlib.figure import Figure
    from matplotlib.patches import Rectangle

    fig = Figure(figsize=(9, 3.2), dpi=145, layout="constrained")
    ax = fig.subplots()
    ax.set(xlim=(-24, 236), ylim=(-31, 41))
    ax.axis("off")
    ax.add_patch(Rectangle((0, -5), 200, 10, fc="#b5d4e2", ec="#234760", lw=1.6))
    ax.add_patch(Rectangle((-6, -12), 6, 24, fc="white", ec="#234760", hatch="////"))
    ax.plot([100, 100], [-9, 10], ls="--", color="#007970")
    ax.annotate("100 N", (200, 5), (200, 28), ha="center", color="#be4115",
                arrowprops=dict(arrowstyle="-|>", color="#be4115", lw=2))
    ax.annotate("", (0, -14), (200, -14), arrowprops=dict(arrowstyle="<->", color="#234760"))
    for x, y, text in [(0, 16, "Clamp"), (100, 13, "Section X = 100 mm"), (100, -22, "200 mm"),
                       (100, 32, "SS400    /    20 × 10 mm    /    E = 205 GPa")]:
        ax.text(x, y, text, ha="center", color="#234760", fontsize=11)
    fig.savefig(folder / "conditions.png")
    fig = Figure(figsize=(9, 3.6), dpi=145, layout="constrained")
    ax = fig.subplots()
    ax.axhline(-TIP, ls="--", color="#aa4a28", label="Euler–Bernoulli")
    ax.plot([r["size_mm"] for r in rows], [-r["tip_uz_mm"] for r in rows], "o-", color="#00867d",
            lw=2.4, label="Finite element solution")
    ax.set(xticks=[r["size_mm"] for r in rows], xlabel="Target element size [mm]",
           ylabel="Mean tip deflection [mm]")
    ax.invert_xaxis()
    ax.grid(alpha=.2)
    ax.legend(loc="lower right")
    fig.savefig(folder / "convergence.png")


def _checks(checks):
    return table(("比較項目", "基準", "解析", "誤差", "許容誤差", "判定"), [
        (c["name"], f"{c['target']:.7g}", f"{c['actual']:.7g}", f"{c['error']:.3%}" if c["target"]
         else f"{c['error']:.3g}", f"{c['tolerance']:.2%}" if c["target"] else f"{c['tolerance']:.3g}",
         "PASS" if c["passed"] else "FAIL") for c in checks])


def verify(output):
    folder = output_path(output)
    folder.mkdir(exist_ok=True)
    print(f"Verification: {folder}", flush=True)
    try:
        rows, beam = _beam(folder)
        plate, holes = _plate(folder)
    except (RuntimeError, ValueError, OSError, KeyboardInterrupt) as exc:
        # Preserve any completed mesh levels, but never show a partial run as PASS.
        status = "Cancelled" if isinstance(exc, KeyboardInterrupt) else "FAIL"
        reason = f"{type(exc).__name__}: {exc}"
        write_json(folder / "verification.json", dict(passed=False, status=status, error=reason))
        (folder / "solver.log").write_text(reason + "\n", encoding="utf-8")
        content = f'<p class="fail">{escape(reason)}</p>'
        for report in sorted(folder.glob("*/report.html")):
            content += f'<p><a href="{report.parent.name}/report.html">{report.parent.name}</a></p>'
        (folder / "report.html").write_text(document(f"線形静解析の検証　{status}", content), encoding="utf-8")
        print(f"{status} · {folder / 'report.html'}")
        raise
    passed = all(c["passed"] for c in beam + holes)
    _plot(rows, folder)
    write_json(folder / "verification.json", dict(passed=passed, beam=rows, plate=plate,
                                                beam_checks=beam, plate_checks=holes))
    content = "<h2>片持ち梁のたわみと曲げ応力</h2>"
    content += figure("conditions.png", "左端を完全固定し、右端面に合計 100 N を −Z 方向へ均一に分布。自重なし。")
    content += (f"<p>I = bh³/12 = {I:,.3f} mm⁴。Euler–Bernoulli 梁理論より、"
                f"自由端平均変位の比較値は −FL³/(3EI) = {TIP:.7f} mm。"
                "中央断面の表面応力は ±FLh/(4I) = ±30 MPa。固定端の公称値 60 MPa は判定に使いません。</p>")
    content += _checks(beam)
    content += "<h2>メッシュ収束</h2>"
    content += table(("寸法 mm", "節点", "要素", "自由度", "平均 Uz [mm]", "理論差", "計算 [s]", "ピーク [MiB]"),
                     [(r["size_mm"], r["nodes"], r["elements"], r["dofs"], f"{r['tip_uz_mm']:.7f}",
                       f"{r['tip_error']:.3%}", f"{r['total_s']:.2f}", round(r.get("peak_rss_MiB", 0)))
                      for r in rows])
    content += '<div class="grid">' + "".join(figure(f"{k}/images/mesh.png", f"{h:g} mm") for k, h in LEVELS) + "</div>"
    content += figure("convergence.png", "自由端面の Z 変位を面積で平均。横軸は右ほど細かいメッシュ。")
    content += '<div class="grid">' + figure("fine/images/displacement.png", "変位と変形前形状") + figure(
        "fine/images/stress.png", "ミーゼス応力（要素重心）") + "</div>"
    content += "　".join(f'<a href="{k}/report.html">{h:g} mm 詳細</a>' for k, h in LEVELS)
    content += ("<h2>4穴プレートの面対応</h2><p>X = 10 mm の2穴を完全固定し、"
                "X = 90 mm の2穴の内周面に合計 −100 N。材料はこの解析だけ SS400 に設定。</p>")
    content += _checks(holes) + figure("plate/images/displacement.png", "4穴プレートの変位")
    content += '<a href="plate/report.html">プレート詳細</a>　<a href="verification.json">検証データ</a>'
    status = "PASS" if passed else "FAIL"
    (folder / "report.html").write_text(document(f"線形静解析の検証　{status}", content), encoding="utf-8")
    print(f"{status} · {folder / 'report.html'}")
    return passed
