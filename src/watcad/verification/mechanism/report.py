"""Standalone, offline Kinematics report with SVG diagrams and sampled curves."""
from __future__ import annotations

import csv
from html import escape

import numpy as np

from ...sim.report import document, table


def _export(folder, summary, histories, diagnostics):
    with (folder / "metrics.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("id", "variant", "status", "comparison", "quantity", "unit", "reference_peak",
                         "max_abs", "time_s", "normalized", "error", "tolerance", "passed"))
        for row in summary["cases"]:
            for run in row["runs"]:
                for group in ("metrics", "change"):
                    for name, m in run.get(group, {}).items():
                        writer.writerow((row["id"], run["variant"], run["status"], group, name,
                                         m["unit"], m["reference_peak"], m["max_abs"], m["time_s"],
                                         m["normalized"], m["error"], m["tolerance"], m["passed"]))
    with (folder / "history.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("id", "variant", "quantity", "component", "time_s", "theory", "computed", "difference"))
        for (case, variant), series in histories.items():
            for name, exact in series.reference.items():
                for i, t in enumerate(series.time):
                    for j, value in enumerate(exact[i]):
                        actual = series.actual[name][i, j]
                        writer.writerow((case, variant, name, "xyz"[j] if len(exact[i]) == 3 else "",
                                         t, value, actual, actual - value))
    with (folder / "convergence.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(("id", "variant", "trajectory", "time_s", "step_s", "status", "iterations",
                         "rank", "mechanism_rank", "condition", "mechanism_dof", "remaining_dof",
                         "position_residual_m", "angle_residual_rad", "scaled_residuals", "warnings"))
        for (case, variant), traces in diagnostics.items():
            for trajectory, steps in traces.items():
                for d in steps:
                    writer.writerow((case, variant, trajectory, d.time, d.step_s, d.status, d.iterations,
                                     d.rank, d.mechanism_rank, d.condition, d.mechanism_dof, d.remaining_dof,
                                     d.position_residual_m, d.angle_residual_rad, " ".join(map(str, d.history)),
                                     " | ".join(d.warnings)))


def _chart(series, key, unit):
    """Theory as a polyline, computed samples as dots. Never normalise away a sign."""
    exact, actual = series.reference[key], series.actual[key]
    values = np.vstack((exact, actual))
    low, high = float(values.min()), float(values.max())
    if high - low < max(abs(high), 1.) * 1e-12:
        pad = max(abs(high) * .05, 1e-10)
        low, high = low - pad, high + pad
    t = series.time
    x = 87 + 328 * (t - t[0]) / (t[-1] - t[0])
    y = 148 - 120 * (values - low) / (high - low)
    label = escape(f"{key} [{unit}]")
    parts = [f'<figure><b>{label}</b><svg viewBox="0 0 440 190" width="100%" role="img" '
             f'aria-label="{label}"><g font-size="12" fill="#425e72">']
    for value, py in zip((high, (high + low) / 2, low), (28, 88, 148)):
        parts.append(f'<path d="M87 {py}h328" stroke="#d9e4e9"/>'
                     f'<text x="81" y="{py + 4}" text-anchor="end">{value:.4g}</text>')
    parts.append(f'<text x="87" y="171">{t[0]:g}</text><text x="236" y="171">t [s]</text>'
                 f'<text x="415" y="171" text-anchor="end">{t[-1]:g}</text></g>')
    for j in range(exact.shape[1]):
        color = ("#006c71", "#c14f17", "#5354bb")[j]
        points = " ".join(f"{a:.2f},{b:.2f}" for a, b in zip(x, y[:len(t), j]))
        parts.append(f'<polyline fill="none" stroke="{color}" stroke-width="1.5" points="{points}"/>')
        parts.extend(f'<circle fill="white" stroke="{color}" cx="{a:.2f}" cy="{b:.2f}" r="2.3"/>'
                     for a, b in zip(x, y[len(t):, j]))
        if exact.shape[1] > 1:
            parts.append(f'<text x="{320+35*j}" y="15" fill="{color}">{"XYZ"[j]}</text>')
    return "".join(parts) + "</svg></figure>"


def _vector(values):
    return ", ".join(f"{v:.7g}" for v in values)


def _peaks(rows):
    """Show the limiting trajectory for each quantity across all completed runs."""
    groups = {}
    for row in rows:
        for run in row["runs"]:
            for signal, metric in run.get("metrics", {}).items():
                key = (signal.rstrip("0123456789"), metric["normalized"])
                if key not in groups or metric["error"] > groups[key][0]["error"]:
                    groups[key] = (metric, row["id"], run["variant"], signal)
    if not groups:
        return ""
    peaks = []
    for key in sorted(groups):
        m, case, variant, signal = groups[key]
        unit = "正規化" if m["normalized"] else m["unit"]
        peaks.append((signal, unit, f"{m['error']:.4g}", f"{m['tolerance']:g}",
                      case, variant, f"{m['time_s']:.5g}"))
    return ("<h2>計算済み区間の理論値との最大誤差</h2>"
            + table(("系列", "基準", "最大誤差", "上限", "モデル", "条件", "時刻 [s]"), peaks))


def _metrics(run, group):
    if group not in run:
        return ""
    titles = ("理論値", "計算値") if group == "metrics" else ("変更前", "変更後")
    rows = []
    for key, m in run[group].items():
        rows.append((f"{key} [{m['unit']}]", f"{m['time_s']:.5g}", _vector(m["theory"]),
                     _vector(m["computed"]), f"{m['max_abs']:.4g}",
                     "正規化" if m["normalized"] else "絶対", f"{m['error']:.4g}",
                     f"{m['tolerance']:g}", "PASS" if m["passed"] else "FAIL"))
    return table(("量", "時刻 [s]", *titles, "最大差", "基準", "誤差", "上限", "判定"), rows)


def _detail(row, diagram, histories):
    key = row["id"]
    content = [f'<h2 id="{key}">{key}　{escape(row["name"])}　{row["status"]}</h2>',
               '<section class="grid"><div>' + diagram + '</div>',
               f'<div><p>{escape(row["conditions"])}</p><pre>{escape(row["formula"])}</pre></div></section>']
    if row["expected_diagnostic"]:
        content.append(f'<p>開始から {row["duration_s"] * .75:g} s までを理論式と比較し、別計算で {row["duration_s"]:g} s に '
                       f'{escape(row["expected_diagnostic"])} を検出することを確認します。</p>')
    runs = row["runs"]
    values = []
    for run in runs:
        name = run["variant"]
        values.append((name, f"{run['max_step_s']:.7g}", f"{run['output_step_s']:.7g}",
                       run.get("steps", "–"), run.get("max_iterations", "–"),
                       *(f"{run[k]:.4g}" if k in run else "–" for k in
                         ("max_condition", "max_position_residual_m", "max_angle_residual_rad")),
                       f"{run['wall_s']:.3f}", run["status"]))
        if "reason" in run:
            content.append(f'<p class="fail">{name} · {escape(run["reason"])}</p>')
        if "terminal" in run:
            d = run["terminal"]
            content.append(f'<p>{name} · {d["time_s"]:g} s · {escape(d["status"])} · {escape(d["message"])}</p>')
    content.append(table(("条件", "内部上限 [s]", "出力間隔 [s]", "内部歩数", "最大反復", "条件数",
                          "位置残差 [m]", "角度残差 [rad]", "計算 [s]", "判定"), values))
    for warning in sorted({w for r in runs for w in r.get("warnings", [])}):
        content.append(f"<p>{escape(warning)}</p>")
    plotted = False
    for run in reversed(runs):
        series = histories.get((key, run["variant"]))
        if series is None:
            continue
        expanded = not plotted or run["status"] != "PASS"
        content.append(f'<details{" open" if expanded else ""}><summary>{run["variant"]} · '
                       '最大誤差の時刻と値</summary>' + _metrics(run, "metrics"))
        if "change" in run:
            content.append("<p>直前の条件からの変化（共通出力時刻）</p>" + _metrics(run, "change"))
        if not plotted:
            content.append('<div class="grid">' + "".join(
                _chart(series, field, m["unit"]) for field, m in run["metrics"].items()) + "</div>")
            plotted = True
        content.append("</details>")
    return "".join(content) + '<p><a href="#index">一覧へ戻る ↑</a></p>'


def publish(folder, summary, histories, diagnostics, diagrams):
    _export(folder, summary, histories, diagnostics)
    env = summary["environment"]
    intro = f"""<section id="index"><strong>{summary["mode"]} · {summary["status"]}</strong>
<p>正式判定　{summary["acceptance"]}　計算時間　{summary["wall_s"]:.3f} s</p>
<p>標準機構 16 件を独立した理論式と照合する Verification です。実測による Validation は含みません。
Quick は動作確認用です。Full は基準条件、内部刻み上限を半減、さらに出力間隔を半減した
3 条件で全項目と共通時刻の変化を判定します。</p>
<p>誤差は各時刻の差のノルムの最大値です。速度と加速度はその値を理論値の最大ノルムで割り、
全時刻で理論値がゼロの量は絶対誤差を使います。位置・角度は拘束残差にも同じ上限を適用します。
グラフは実線が理論値、丸が計算値です。</p></section>"""
    limits = table(("量", "単位", "絶対上限", "正規化上限"), (
        (k, m["unit"], f"{m['absolute']:g}", f"{m['relative']:.2%}" if m["relative"] else "–")
        for k, m in summary["limits"].items()))
    rows = summary["cases"]
    links = "".join(f'<li><a href="#{r["id"]}">{r["id"]} · {escape(r["name"])}</a>　{r["status"]}</li>'
                    for r in rows if r["runs"])
    sections = "".join(_detail(r, diagrams[r["id"]], histories) for r in rows if r["runs"])
    footer = (f'<hr><small>{escape(env["created"])} · Python {escape(env["python"])} · {escape(env["os"])}'
              f' · {escape(str(env["commit"] or "—"))}</small>')
    counts = summary["counts"]
    index = (f'<h2>標準機構　{counts["PASS"]} / {len(rows)} 件合格</h2>'
             f'<ul style="columns: 18em;list-style:none;padding:0">{links}</ul>')
    html = document("Kinematics · 機構解析の数値検証",
                    intro + index + _peaks(rows) + "<h2>判定基準</h2>" + limits + sections + footer)
    (folder / "report.html").write_text(html, encoding="utf-8")
