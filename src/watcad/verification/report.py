"""Offline, deterministic graphs, review tables and machine-readable data."""
import base64
import csv
from html import escape
import json
import re

from ..sim.report import document, figure, table, _render
from ..sim.result import load_result
from .models import BEAM as BEAM_PART, PLATES

TITLES = dict(beam="Cantilever Beam", exact="Kirsch Plate · Exact BC", quarter="Kirsch Plate · 1/4",
              full="Kirsch Plate · Full plate")
UNITS = dict(displacement_z="Uz [mm]", stress_xx="σxx [MPa]", stress_yy="σyy [MPa]",
             hoop_stress="Hoop stress [MPa]", radial_stress="Radial stress [MPa]",
             shear_stress="Shear stress [MPa]", von_mises="Von Mises [MPa]")
BEAM = """<p>200 × 20 × 10 mm、E = 205,000 MPa、ν = 0.30。X = 0 を完全固定し、自由端面に合計 −100 N（Z方向）を分布させます。
Euler–Bernoulli 梁の I = bh³/12、Uz = −Px²(3L−x)/(6EI)、σxx = P(L−x)(z−h/2)/I と比較します。
理論は細長い梁を仮定します。端部の局所応力は判定に含めません。反力モーメントは固定端面の中心まわりです。</p>"""
PLATE = """<p>200 × 100 × 1 mm、穴径 10 mm、E = 210,000 MPa。通常荷重は全板で左右各 1,000 N、1/4 板で 500 N、ν = 0.30。
全板は3頂点の最小拘束、1/4 板は X・Y 対称と1頂点の Z 拘束を使います。
Exact BC は ν = 0 とし、外周に理論応力 σ · n を与えます。円孔と板の表裏は自由です。</p>
<p>無限平板の穴縁では σθθ = s(1−2cos2θ)、Kt = max(σθθ)/s = 3。比較基準は遠方応力 s = 10 MPa。通常荷重の標準板では全断面で 10 MPa、正味断面で 11.111 MPa です。
通常荷重では板幅、板長、板厚、境界条件の影響があるため Kt を合否に使いません。
A は穴の実メッシュ表面を同じ角度で比較し、B は +Y、C は +X 方向、いずれも Z = 0。重心では同じ物理座標にある応力テンソルを体積で重み付けします。</p>"""


def _csv(path, rows):
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, list(dict.fromkeys(k for row in rows for k in row)))
        writer.writeheader()
        writer.writerows(rows)


def _export(folder, rows, records):
    metrics, changes = [], []
    for row in rows:
        base = {k:row.get(k) for k in ("id","model","order","series","variant","size_mm","divisions",
                                        "actual_divisions","nodes","elements","dofs","status","reason",
                                        "mesh_s","assembly_s","solve_s","total_s","wall_s","peak_rss_MiB",
                                        "force_error","moment_error","max_path_shift_mm","centroids_excluded")}
        base.update(row["reference_parameters"])
        for key in ("negative_jacobians","invalid_elements","min_scaled_jacobian","max_deviation_mm","max_face_area_error","volume_error"):
            base[key] = row.get("quality",{}).get(key)
        for key, data in row.get("metrics",{}).items():
            base[key] = data["value"]
            for field in ("reference","absolute_error","relative_error","tolerance","passed"):
                base[key+"_"+field] = data[field]
        metrics.append({**base, **row.get("l2",{})})
        changes.append(dict(id=row["id"], status=row["status"], **row["changes"],
                            consecutive=row["consecutive"], converged=row["converged"]))
    _csv(folder/"results.csv", metrics)
    _csv(folder/"convergence.csv", changes)
    with (folder/"paths.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("id","path","coordinate_deg_or_mm","field","FEM","theory",
                         "requested_x","requested_y","requested_z","actual_x","actual_y","actual_z","elements_0based"))
        for r in records:
            for name, path in r.paths.items():
                for field, (fem, analytical) in path["fields"].items():
                    for i, x in enumerate(path["coordinate"]):
                        writer.writerow((r.row["id"],name,x,field,fem[i],analytical[i],*path["requested"][i],
                                         *path["actual"][i]," ".join(map(str,path["elements"][i]))))


def _plot(folder, name, xlabel, ylabel, lines):
    from matplotlib.figure import Figure
    fig = Figure(figsize=(6.1, 3.55), dpi=135, layout="constrained")
    ax = fig.subplots()
    for order, (x, y) in lines.items():
        color = ("#131a20", "#2067c5", "#d33439")[order]
        label = ("Theory", "TET4", "TET10")[order]
        ax.plot(x, y, color=color, label=label, linewidth=1.6 if not order else 1.,
                marker=(None,"o","^")[order], markersize=4, markevery=max(1,len(x)//28),
                markerfacecolor="white" if order == 1 else color)
    ax.set(xlabel=xlabel, ylabel=ylabel)
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(True, alpha=.18)
    ax.legend(fontsize=8, loc="best")
    fig.savefig(folder/(name+".png"))
    fig.clear()
    return figure(f"{folder.name}/{name}.png", f"{xlabel} / {ylabel}")


def _charts(folder, model, series, selected):
    beam = model == "beam"
    graphs = []
    if series == ("global" if beam else "rim"):
        last = {r.row["order"]:r for r in selected}
        for path, data in selected[0].paths.items():
            for field in data["fields"]:
                xlabel = (f"X on {path} [mm]" if path in ("center","top","bottom") else f"Z at {path} [mm]") if beam else (
                    "Angle [deg]" if path=="A" else "Radius on +" + ("Y" if path=="B" else "X")+" [mm]")
                lines = {0:(data["coordinate"],data["fields"][field][1])}
                for order, item in last.items():
                    p = item.paths[path]
                    lines[order] = (p["coordinate"],p["fields"][field][0])
                graphs.append(_plot(folder, f"{model}-{path}-{field}", xlabel, UNITS[field], lines))
    variables = [("dofs","total_s","DOFs","Computation [s]")]
    if beam:
        variables += [("dofs","tip","DOFs","Tip error [%]"), ("dofs","stress","DOFs","Bending error [%]"),
                      ("total_s","tip","Time [s]","Tip error [%]"),("height","stress","Height divisions","Bending error [%]")]
    else:
        variables += [("dofs","hoop","DOFs","Hoop L2 [%]"),
                      ("size_mm" if series=="global" else "actual_divisions","Kt",
                       "Global size [mm]" if series=="global" else "Full rim divisions","Kt (reference 10 MPa)")]

    def value(r,k):
        if k == "tip":
            return r["metrics"]["tip_mm"]["relative_error"]*100
        if k == "stress":
            return 100*max(v["relative_error"] for name,v in r["metrics"].items()
                           if name.endswith(("_top_MPa","_bottom_MPa")))
        if k == "height":
            return min(r["height_divisions"])
        if k == "hoop":
            return r["l2"]["A.hoop_stress"]*100
        if k == "Kt":
            return r["metrics"][k]["value"]
        return r[k]
    for x, y, xlabel, ylabel in variables:
        lines = {}
        if y == "Kt":
            domain = [value(r.row,x) for r in selected]
            lines[0] = ([min(domain),max(domain)],[3,3])
        for order in (1,2):
            points = [r.row for r in selected if r.row["order"]==order]
            if points:
                lines[order] = ([value(r,x) for r in points], [value(r,y) for r in points])
        graphs.append(_plot(folder, f"{model}-{series}-{x}-{y}",xlabel,ylabel,lines))
    return '<div class="grid">'+"".join(graphs)+"</div>"


def _num(v, percent=False):
    if v is None:
        return "—"
    return f"{v*100:.4g}%" if percent else f"{v:.6g}"


def _details(row):
    checks = row["checks"]
    parts = [f"<h3>{escape(row['id'])}</h3>",
             table(["指標","FEM","理論・基準","絶対誤差","相対誤差","許容値","判定"],
                   [(k, _num(v["value"]), _num(v["reference"]), _num(v["absolute_error"]),
                     _num(v["relative_error"],True), _num(v["tolerance"],True),
                     "—" if v["passed"] is None else "PASS" if v["passed"] else "FAIL")
                    for k,v in row["metrics"].items()]),
             table(["経路・評価量","正規化 L2","最大絶対誤差"],
                   [(k,_num(v,True),_num(row["max_absolute_error"].get(k))) for k,v in row["l2"].items()])]
    parts.append("<p>"+"　".join(f"{k} {('—' if v is None else 'PASS' if v else 'FAIL')}"
                 for k,v in checks.items())+"</p>")
    details = {k:row[k] for k in ("reference_parameters","material","mesh","loads","restraints","quality","peak_rss_MiB",
                                      "mesh_s","assembly_s","solve_s","max_path_shift_mm","peak_angle_deg",
                                      "height_divisions","rim_counts","gross_MPa","net_MPa","nominal_MPa",
                                      "force_N","reaction_N","force_moment_Nmm","reaction_moment_Nmm",
                                      "traction_resultants",
                                      "centroids_excluded","changes") if k in row}
    parts.append("<details><summary>計算条件、品質と前段階からの変化率</summary><pre>"
                 +escape(json.dumps(details,indent=2,ensure_ascii=False))+"</pre></details>")
    return "".join(parts)


def publish(report, records):
    folder, data = report.folder, report.summary
    status = data["status"]
    text = [f'<section><b>{"Full" if data["design"]["full"] else "Quick"} · {status}</b>　'
            f'正式判定 {data["acceptance"]}　最大 {data["max_measured_dofs"]:,} DOF　'
            f'計算プロセス合計 {data["worker_wall_s"]:.1f} s<p>'
            + "　".join(f"{k} {v}" for k,v in data["counts"].items())+'</p></section>',
            '<p>正式判定は Full の指定最細 TET10（梁 2.5 mm、円孔 128 分割）に限定します。'
            'Quick は動作確認です。有限板は釣り合いと品質を判定します。収束候補は変位 '
            + _num(data["tolerances"]["displacement"],True)+'、応力・Kt '
            + _num(data["tolerances"]["stress"],True)+' 以内の変化が連続2回です。'
            '応力は変位勾配から求め、要素境界では隣接要素のテンソルを平均します。'
            '分布図は各次数で計算できた最細条件を表示します。未達やエラーも下表に残します。</p>',
            '<a href="summary.json">全条件と環境を JSON で確認</a>']
    required = [row for row in report.rows if row["required"]]
    if required:
        text.append("<h2>正式判定の対象</h2>")
        text.append(table(["ケース", "判定", "理論精度", "力", "モーメント", "品質", "収束候補"],
                          [[r["id"], r["status"], *[("—" if v is None else "PASS" if v else "FAIL")
                            for v in (r.get("checks",{}).get(key) for key in
                                      ("accuracy","equilibrium","moment","quality"))],
                            "Yes" if r.get("converged") else "—"] for r in required]))
    for group in ("cantilever","kirsch_plate"):
        rows = [r for r in report.rows if r["benchmark"] == group]
        if not rows:
            continue
        items = [r for r in records if r.row["benchmark"]==group]
        out = folder/group
        out.mkdir(exist_ok=True)
        _export(out, rows, items)
        text.append("<h2>"+("Cantilever Beam</h2>"+BEAM if group=="cantilever" else "Kirsch Plate</h2>"+PLATE))
        text.append("　".join(f'<a href="{group}/{f}.csv">{f}.csv</a>' for f in ("results","convergence","paths")))
        for model, title in TITLES.items():
            trials = [r for r in rows if r["model"]==model]
            if not trials:
                continue
            text.append(f"<h2>{title}</h2>")
            text.append(table(["ID","判定","DOF","Uz [mm] / Kt","力誤差","モーメント誤差","最小 scaled J","時間 [s]","収束候補"],
                    [(r["id"],r["status"],r.get("dofs","—"),
                      _num(r.get("metrics",{}).get("tip_mm" if model=="beam" else "Kt",{}).get("value")),
                      _num(r.get("force_error"),True), _num(r.get("moment_error"),True),
                      _num(r.get("quality",{}).get("min_scaled_jacobian")),_num(r.get("total_s")),
                      "Yes" if r["converged"] else "—") for r in trials]))
            for row in trials:
                if row.get("reason"):
                    text.append(f'<p class="fail">{escape(row["id"])}　{escape(row["reason"])}</p>')
                    if row["status"] == "ERROR" and row.get("quality"):
                        text.append("<pre>"+escape(json.dumps(row["quality"], indent=2))+"</pre>")
                if row["status"] == "FAIL":
                    failed = [k for k, metric in row["metrics"].items() if metric["passed"] is False]
                    failed.extend(k for k, value in row["checks"].items() if value is False and k != "accuracy")
                    text.append(f'<p class="fail">{escape(row["id"])}　未達項目　{escape(", ".join(failed))}</p>')
            successful = [r for r in items if r.row["model"]==model]
            main = [r for r in successful if r.row["series"] == ("global" if model=="beam" else "rim")]
            if main and status != "CANCELLED":
                preferred = [r for r in main if r.row["required"]]
                featured = max(preferred or main, key=lambda r:(r.row["order"],
                               r.row["dofs"] if model=="beam" else r.row["divisions"]))
                img = out/model
                img.mkdir(exist_ok=True)
                _render(load_result(folder/"raw"/featured.row["id"]),img)
                source = BEAM_PART if model=="beam" else PLATES[model!="full"]
                if source.with_suffix(".png").exists():
                    (img/"model.png").write_bytes(source.with_suffix(".png").read_bytes())
                text.append('<div class="grid">'+''.join(figure(f"{group}/{model}/{file}.png", label)
                            for file,label in (("model","CAD"),("mesh","Mesh"),("stress","Von Mises [MPa]"),
                                               ("displacement","Displacement [mm]")) if (img/(file+".png")).exists())+"</div>")
                text.append(_details(featured.row))
            if status == "CANCELLED":
                continue
            for series in ("global","height","rim"):
                subset = [r for r in successful if r.row["series"] == series]
                if subset:
                    text.append(f"<details open><summary>{series} · 分布とメッシュ比較</summary>"
                                +_charts(out, model, series, subset)+"</details>")
            text.append("<details><summary>各ケースの比較値</summary>"+"".join(_details(r.row) for r in successful)+"</details>")
    text.append("<details><summary>実行環境</summary><pre>"+escape(json.dumps(data["environment"],indent=2))+"</pre></details>")
    (folder/"report.html").write_text(document("構造解析の検証", "".join(text)),encoding="utf-8")


def standalone(folder, destination):
    text = (folder/"report.html").read_text(encoding="utf-8")

    def embed(match):
        path = (folder/match[2]).resolve()
        if not path.is_relative_to(folder.resolve()):
            raise ValueError("Only files inside the verification report can be embedded.")
        mime = {".json":"application/json",".csv":"text/csv",".png":"image/png"}[path.suffix]
        url = base64.b64encode(path.read_bytes()).decode("ascii")
        attr = f'download="{path.name}" href' if match[1]=="href" else "src"
        return f'{attr}="data:{mime};base64,{url}"'
    text = re.sub(r'(src|href)="([a-zA-Z0-9_.\-/]+)"', embed, text)
    destination.write_text(text, encoding="utf-8")
    return destination
