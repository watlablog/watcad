[WATCAD の導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [Python Scripts の操作](../manual/python-scripts.md)

# PY01　梁のたわみを Python で比較する

[S01 片持ち梁の静解析](analysis-cantilever.md) では、梁の先端を 100 N と 50 N で押し、変位を測りました。ここではその解析結果を Python で読み、**梁の途中でも、荷重を半分にするとたわみが半分になるか**を確かめます。最初は 4 行で先端の 1 点を読みます。続いて同じスクリプトで中心線上の 101 点を調べ、梁理論と重ねます。

[![100 N と 50 N のたわみ。丸と四角がそれぞれの理論曲線に重なる](../assets/tutorials/analysis-cantilever/python-comparison.png)](../assets/tutorials/analysis-cantilever/python-comparison.png)

| 段階 | Help → Samples から開くもの |
|---|---|
| ここから作る | **Simulation → Cantilever Bending** |
| [完成例を開く](#完成例を開く) | **Python Scripts → Beam Deflection Comparison** |

[解析を開く](#自分の解析に追加する) · [4 行で試す](#先端の変位を読む) · [完成コード](#中心線のグラフを描く) · [結果の読み方](#グラフと数値を照合する) · [保存](#結果を残す)

## 自分の解析に追加する

1. [WATCAD を起動](../../README.md#初回ビルド)します。計算済みのサンプルで進められます。解析をやり直す場合は [静解析の追加パッケージ](../../README.md#静解析を試す任意) も導入します。
2. 白紙の画面で **Help → Samples** を開き、**Simulation** の **Cantilever Bending** をクリックします。S01 で保存した組を使う場合は **File → Open…** で `Cantilever Bending.watSim` を開きます。
3. Simulation ツリーで `Beam · 100 N` と `Beam · 50 N` がどちらも **Up to date** か確かめます。更新が必要なら [S01 の計算手順](analysis-cantilever.md#メッシュと計算) で両方を計算します。
4. `Beam · 100 N` をダブルクリックし、右上で **Results** を開きます。ツリーの同じケースの **Results → Probe.1** をダブルクリックします。先端中央 `200, 10, 5` mm で **Displacement Z [mm]** が約 **−0.77567** であることを確認して **Cancel** で閉じます。
5. サンプルの作業用コピーなら **File → Save**、自分の S01 を残す場合は **File → Save As…** を選びます。新しいフォルダに部品を `Beam Python.watPart`、解析を `Beam Deflection Comparison.watSim` として保存します。

[![自由端中央の座標と変位を読む Probe](../assets/tutorials/analysis-cantilever/beam-readout.png)](../assets/tutorials/analysis-cantilever/beam-readout.png)

### スクリプトを 1 本追加する

1. **Simulation** を表示したまま **Insert → Python Script** を選びます。末尾に s の付く **Python Scripts** はフォルダを追加する項目です。
2. **Name** に `Beam Deflection Comparison` と入力します。
3. **Location** で解析文書の最上段を選びます。2 ケースをまとめて扱うため、どちらのケースの下にも置かず、文書直下で使います。
4. **OK** を押します。ツリーに **Python Scripts** フォルダとその中のスクリプトができ、スクリプトのタブが **Editor** で開きます。

## 先端の変位を読む

### 1　100 N の解析をコードから呼べるようにする

1. **Editor** の **References** 欄で **Add Reference…** を押します。
2. **Model element** のリストで `Beam · 100 N` のうち、種類が **case** の行を選び、**OK** を押します。これで荷重、材料、結果をまとめて読み取れます。
3. **Python alias** に `study_100` と入力し、**OK** を押します。この別名がコード内の `wcad.refs["study_100"]` と対応します。
4. **References** で `study_100` の行を選び、**Include Numerical Data** をオンにします。指定座標で変位を求めるために、メッシュと節点の数値が必要です。

### 2　4 行を実行する

1. **Keep Results** はオフのまま、コード欄に次の 4 行を貼り付けます。最後の行の字下げも含めてコピーします。

```python
study = wcad.refs["study_100"]
tip = study.result.probe((200, 10, 5))
if tip["valid"]:
    print(f"Tip Uz = {tip['displacement_z']:.6f} mm")
```

2. **Working Folder** が自分の作業フォルダを指していることを確認し、**Run** を押します。
3. 実行確認が出たら、コードを確認して **Run Once** を押します。Python は自分の権限でファイル操作や外部通信ができます。信頼できるコードだけを実行してください。
4. **Completed** と表示されたら、下部の **Console** で `Tip Uz = -0.775671 mm` と読めることを確認します。先ほどの `Probe.1` と同じ位置、同じ成分です。

[![Editor の 4 行と Console に表示した自由端中央の変位](../assets/tutorials/python-cantilever/probe.png)](../assets/tutorials/python-cantilever/probe.png)

`probe` に渡すのは変形前の座標です。`valid` はその点で値を求められたかを表します。何も表示されなければ、梁の寸法と原点、入力した座標を見比べましょう。末尾の `.6f` は小数点以下 6 桁で表示する指定です。

## 中心線のグラフを描く

### 1　梁の形状と 50 N のケースを追加する

1. **同じ Editor** の **Add Reference…** を押し、**Model element** で **PartBody**（種類 **body**）を選びます。**OK** を押して **Python alias** を `beam` にします。
2. もう一度 **Add Reference…** を押します。`Beam · 50 N`（種類 **case**）を選び、別名を `study_50` にします。
3. `study_50` の行を選び、**Include Numerical Data** をオンにします。続いて `study_100` もオンのままか確認します。

| Python alias | 参照先 | コードで使う情報 |
|---|---|---|
| `study_100` | Beam · 100 N | 材料、固定面、荷重、変位分布 |
| `beam` | PartBody | 梁の両端と断面中央の座標、体積 |
| `study_50` | Beam · 50 N | 材料、固定面、荷重、変位分布 |

<a href="../assets/tutorials/python-cantilever/references.png"><img alt="References に PartBody と 2 ケースを登録。解析ケースの Include Numerical Data がオン" width="280" src="../assets/tutorials/python-cantilever/references.png"></a>

### 2　4 行を完成コードに置き換える

1. コード欄の 4 行を選択し、下のコード全文で置き換えます。実行ごとに Python は新しく起動するため、必要な準備からグラフの作成までを 1 本にまとめます。
2. **Keep Results** をオンにします。次章のレポートで図と数値を使うための設定です。
3. コードを読み、**Run** を押します。確認画面が出たら **Run Once** を選びます。**Run Selection** は選択部分の試行用で、結果を文書に保存しません。

[完成コードのファイルを開く](../../tools/beam_deflection_comparison.py)

```python
"""Run in WATCAD's Python Script Editor with beam, study_100 and study_50 in References."""
import matplotlib.pyplot as plt
import numpy as np

# X runs along the beam. The transverse force points down along Z.
beam = wcad.refs["beam"]
low, high = beam.bounds_mm
L, b, h = high - low
if not np.isclose(beam.volume_mm3, L * b * h, rtol=1e-7):
    raise ValueError("Select a solid rectangular beam aligned with X, Y and Z.")
I = b * h**3 / 12  # second moment of area about the Y axis in mm⁴
y, z = (low[1:] + high[1:]) / 2
start, end = [low[0], y, z], [high[0], y, z]


def check_end(condition, kind, center):
    if (condition.type != kind or len(condition.faces) != 1
            or not np.allclose(condition.faces[0].center_mm, center)
            or not np.isclose(condition.faces[0].area_mm2, b * h)):
        raise ValueError(f"Expected a {kind} on the entire end face at X = {center[0]:g} mm.")


fig, ax = plt.subplots(figsize=(9, 5.2), layout="constrained")
for alias, color, marker in [("study_100", "#087E83", "o"), ("study_50", "#C55B17", "s")]:
    study = wcad.refs[alias]
    if len(study.restraints) != 1 or len(study.loads) != 1:
        raise ValueError("Use one clamp and one distributed force per study.")
    check_end(study.restraints[0], "clamp", start)
    check_end(study.loads[0], "force", end)
    Fx, Fy, Fz = study.loads[0].vector_N
    if Fx != 0 or Fy != 0 or Fz >= 0:
        raise ValueError("The free-end force must point along negative Z.")

    # Evaluate the same 101 centerline points for FEM and Euler–Bernoulli theory.
    line = study.result.path.line(start, end, samples=101)
    data = line.evaluate("displacement_z")
    if not data["valid"].all():
        raise ValueError("The centerline must stay inside the mesh.")
    x, fem = data["distance_mm"], data["displacement_z"]
    E = study.material.young_modulus_mpa  # N/mm²
    theory = Fz * x**2 * (3 * L - x) / (6 * E * I)

    error = 100 * abs(fem[-1] - theory[-1]) / abs(theory[-1])
    # Stable report keys identify the two reference cases independently of their display names.
    key = alias.removeprefix("study_") + "N"
    wcad.publish(f"{study.name} / Theory tip Uz", theory[-1], "mm", key=f"theory_{key}")
    wcad.publish(f"{study.name} / FEM tip Uz", fem[-1], "mm", key=f"fem_{key}")
    wcad.publish(f"{study.name} / Absolute difference", error, "%", key=f"error_{key}")
    print(f"{study.name}   Fz = {Fz:g} N   E = {E:g} MPa")
    print(f"  Tip Uz   theory {theory[-1]:.6f} mm   FEM {fem[-1]:.6f} mm   difference {error:.3f}%")

    # The two curves nearly coincide. Show one FEM marker every five points.
    ax.plot(x, theory, color=color, lw=2, label=f"{-Fz:g} N  theory")
    ax.plot(x, fem, color=color, marker=marker, markevery=5, markerfacecolor="white",
            markeredgewidth=1.5, markersize=5, lw=0, label=f"{-Fz:g} N  FEM")
    ax.annotate(f"{fem[-1]:.4f} mm", (L, fem[-1]), xytext=(9, 0),
                textcoords="offset points", va="center", color=color, weight="bold")

ax.set_title(f"Cantilever deflection     /     {L:g} × {b:g} × {h:g} mm", loc="left",
             pad=16, fontsize=16, color="#243443", weight="bold")
ax.set(xlabel="Distance from clamp  [mm]", ylabel="Centerline displacement Uz  [mm]")
ax.set_xlim(-.015 * L, 1.21 * L)
ax.spines[["top", "right"]].set_visible(False)
ax.grid(color="#D8E1E8", linewidth=.7)
ax.legend(loc="lower left", ncols=2, framealpha=1, edgecolor="#D8E1E8")
wcad.publish_figure(fig, name="deflection")
```

### コードを読む手がかり

- `beam.bounds_mm` から両端の位置と断面の中心を求めます。高さ 10 mm のとき、中心線は `(0, 10, 5)` から `(200, 10, 5)` です。
- `check_end` で固定面と荷重面の位置・面積を確認します。この式を適用できる長方形断面の梁を、同じ向きで比較するためです。
- `path.line(..., samples=101)` で固定端から 2 mm ごとに 101 点を取ります。[S01 の Path.1](analysis-cantilever.md#固定端から先端までのグラフを作る) と同じ経路を、梁の寸法から組み立てています。
- `x` は固定端からの距離です。各位置の理論値を $u_z(x) = F_z x^2(3L-x)/(6EI)$ で求めます。$I=bh^3/12$ で、$F_z$ は下向きなので負です。
- `fem[-1]` は 101 点の最後、つまり先端の値です。`wcad.publish` が数値を単位付きで登録し、`wcad.publish_figure` がグラフに `deflection` という名前を付けます。この名前を次章で使います。

## グラフと数値を照合する

1. **Completed** を確認し、タブ内の **Output** をクリックします。**Full Run** で、表題の寸法が **200 × 20 × 10 mm** か確認します。
2. 上段のグラフを見ます。横軸は固定端からの距離、縦軸は変位の Z 成分です。実線は梁理論、丸と四角は FEM の 101 点から 5 点おきに描いた値です。
3. 下段の **Values** を押します。2 ケースそれぞれに理論値、FEM 値、差の 3 行があります。**Console** に切り替えると、荷重の向きとヤング率も確認できます。

[![Output のグラフと Values の 6 つの値。100 N の変位は 50 N の 2 倍](../assets/tutorials/python-cantilever/output.png)](../assets/tutorials/python-cantilever/output.png)

| 荷重の大きさ | 先端中央の Uz（FEM） | 梁理論 | 理論値に対する差の絶対値 |
|---|---:|---:|---:|
| 100 N | −0.775671 mm | −0.780488 mm | 0.617% |
| 50 N | −0.387836 mm | −0.390244 mm | 0.617% |

固定端ではどちらもほぼ 0 です。梁の中央や先端では、50 N の記号が 100 N の記号と 0 のほぼ中間にあります。この線形静解析では、荷重を半分にすると各点の変位も半分になります。

> [!TIP]
> 図を大きく見るときは下段右上の **Collapse** で表を畳めます。**Show** で戻せます。ズームした後は下部の <img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> **Fit All** で凡例まで含む全体を表示できます。

## 結果を残す

1. **Return to Document** を押して Simulation に戻り、**Python Scripts → Beam Deflection Comparison** の下に **Python Output** があることを確認します。
2. **File → Save** を選びます。部品と解析が保存され、コード、参照先、最後に成功した全文実行の結果が `Beam Deflection Comparison.watSim` に残ります。
3. 解析タブを閉じ、**File → Open…** でこの `.watSim` を開き直します。**Python Output** をダブルクリックし、再実行せずにグラフと **Values** が読めれば完成です。

## 完成例を開く

自分で数値とグラフを保存できたら、そのまま [MD01 レポート作成](cantilever-report.md) に進めます。ここでは同梱の結果を確かめる手順を紹介します。

1. **Help → Samples → Python Scripts → Beam Deflection Comparison** をクリックします。解析ツリーの **Python Scripts** が展開された状態で開きます。
2. **Beam Deflection Comparison → Python Output** をダブルクリックして [グラフと数値](#グラフと数値を照合する) を確認します。サンプルを開くだけでコードが実行されることはありません。

<a href="../assets/tutorials/python-cantilever/tree.png"><img alt="Python Scripts を展開すると、計算コードの下に Python Output がある" width="365" src="../assets/tutorials/python-cantilever/tree.png"></a>

### 同じグラフを作り直す

1. **Editor** をクリックして、3 つの別名と 2 ケースの **Include Numerical Data** を確認します。**Environment Mismatch** は、保存時と現在の実行環境に違いがある印です。**Environment** で使用する環境を確認できます。
2. コードと **Working Folder** を確認して **Run** を押し、信頼できる内容なら **Run Once** を選びます。**Completed** の後、**Output** で結果を比較します。

| 困ったとき | 確認すること |
|---|---|
| **Broken Reference** が出る | **References** で該当行を選び、**Rebind…** で対象を選び直します。 |
| 数値データが不足する | **case** を選んだか確認し、2 ケースの **Include Numerical Data** をオンにします。 |
| **Update Required** が出る | 荷重や形状を変更したら Simulation で両ケースを再計算し、続いて Python を再実行します。 |
| **Python Output** がない | **Keep Results** をオンにして全文を **Run** し、完了後に保存します。 |

## 高さを変えて再計算する

この時点の高さ **10 mm** の結果を次章で使います。[MD01](cantilever-report.md) でレポートを作ってから、[別名で保存した梁の高さを 20 mm に変更](cantilever-report.md#梁の高さを-2-倍にする)し、同じコードで再計算します。

---

[← S01 静解析](analysis-cantilever.md) · [MD01 レポート作成 →](cantilever-report.md) · [チュートリアル一覧](README.md) · [WATCAD の導入](../../README.md#初回ビルド)
