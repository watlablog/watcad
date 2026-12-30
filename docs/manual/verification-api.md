[操作マニュアル](../README.md) · [標準問題と検証レポート](verification.md) · [画面で Probe と Path を使う](probe-path.md)

# Python で解析結果を調べる

保存済みの解析結果から指定点の応力や経路上の分布を取り出せます。自分の部品を使ってメッシュ条件を比較するには、後半の `StaticStudy.sweep()` を使います。各例は [Simulation の実行環境](simulation.md) を用意し、通常の Python で実行します。GUI の起動は不要です。

## 1. 計算済みの円孔板を読み込む

**Help > Samples > Simulation > Kirsch Plate Quarter** にある 2 ケース目の **Kirsch · Exact BC** を使います。解析時の節点、変位、物性値が `.watSim` 内にあるので、下の計測例は再計算せず試せます。

```python
from watcad.samples import ROOT
from watcad.sim.storage import read_sim

doc, part_path = read_sim(ROOT / "basics/Kirsch Tension Quarter.watSim")
case = next(c for c in doc.cases if c["name"] == "Kirsch · Exact BC")
result = doc.results[case["id"]]
print(case["name"], result.metrics["dofs"])
```

自分の `.watSim` ならファイルのパスを `read_sim()` に渡し、保存済みの結果があるケースを選びます。CLI の `watcad sim solve` で生成した結果フォルダは `from watcad.sim import load_result` と `result = load_result("結果フォルダ")` で読み込めます。

## 2. Probe で指定した材料位置を調べる

円孔中心を原点として、板厚中央の Y = 10 mm で評価します。指定する座標は変形前のグローバル座標です。

```python
point = (0., 10., 0.)
hit = result.probe(point)
if hit["valid"]:
    print("σxx [MPa]", hit["stress_xx"])
    print("Uy [mm]", hit["displacement_y"])
    for element in hit["elements"]:
        side = result.probe(point, element=element)
        print(element, side["stress_xx"])
```

節点変位を TET4 または TET10 の形状関数で補間します。応力には変位の空間微分と等方線形弾性の材料式を使います。曲面 TET10 では要素の幾何写像を逆に解き、評価位置のヤコビアンを用います。

| キー | 内容 |
|---|---|
| `valid`、`elements`、`method` | 評価できたか、寄与した要素の番号一覧（0 始まり）、評価方法 |
| `xyz_mm`、`requested_mm` | 実際の評価座標と要求座標 |
| `displacement_x`、`displacement_y`、`displacement_z`、`displacement_magnitude` | 変位各成分と大きさ [mm] |
| `stress_xx` ～ `stress_zx` | 応力の xx、yy、zz、xy、yz、zx 成分 [MPa] |
| `strain_xx` ～ `strain_zx` | 同じ順番のひずみ成分 [mm/mm]。せん断成分はテンソルひずみで、工学せん断ひずみの半分 |
| `principal_stress_1` ～ `principal_stress_3`、`von_mises` | 大きい順に並べた主応力とミーゼス応力 [MPa] |
| `displacement`、`stress`、`strain` | グローバル座標の 3 成分ベクトルおよび 3 × 3 テンソル |

要素境界で複数の要素が見つかると、既定ではテンソル成分を算術平均した後に主応力とミーゼス応力を求めます。片側の値は上の例のように `element=` で取得できます。領域外では `valid` が偽になり、計測値は `NaN` になります。

### 局所軸と要素重心

`axes` の各行に右手系の直交単位ベクトルを並べると、各成分を局所軸で取得できます。下の例では局所 x 軸を半径方向、局所 y 軸を円周方向に取ります。

```python
from watcad.sim.probe import cylindrical_axes

axes = cylindrical_axes(point, center=(0, 0, 0), normal=(0, 0, 1))
local = result.probe(point, axes=axes)
print("σθθ [MPa]", local["stress_yy"])

cells = result.centroids()
print(cells["xyz_mm"][0], cells["stress_xx"][0], cells["volume_mm3"][0])
```

`result.centroids()` はソルバーが応力を保存した位置と応力値を返します。曲面要素では自然座標の重心を物理空間に写した位置です。重心応力と表面応力を比較するときは、評価位置の違いも確認してください。

## 3. Path で円孔の周りを調べる

板厚中央に 0～90° の円弧を取り、1° ごとに評価します。角度は既定で面に投影した X 軸から法線まわりの右ねじ方向へ測ります。開始基準は `x_axis=` でも指定できます。

```python
from pathlib import Path

arc = result.path.arc(
    center=(0, 0, 0), radius=5., normal=(0, 0, 1),
    start_deg=0., end_deg=90., samples=91, surface=True,
)
table = arc.evaluate("hoop_stress")
ok = table["valid"]
print(table["angle_deg"][ok], table["hoop_stress"][ok])

out = Path(".local/inspection")
out.mkdir(exist_ok=True, parents=True)
table.export_csv(out / "rim.csv")
table.export_json(out / "rim.json")
```

円弧・円周では `radial_stress`、`hoop_stress`、`shear_stress` が半径方向、円周方向、半径・円周間のせん断応力 [MPa] です。経路に沿った距離は `distance_mm`、角度は `angle_deg` で取得します。

`surface=True` では半径方向にメッシュ境界を探し、指定半径に最も近い交点を使います。探索幅は既定で半径の ±10% です。近くに別の境界がある場合は `tolerance_mm=` で幅を狭め、`xyz_mm` と `requested_mm` を比較してください。交点がない点は欠測になります。既定の `surface=False` は要求座標そのものを評価します。

以下は別の経路を作る例です。全周を求める場合は全板の解析結果に切り替えてください。

```python
line = result.path.line((0, 5, 0), (0, 50, 0), samples=101)
print(line.evaluate("stress_xx")["stress_xx"])

points = result.path.points([(5., 0., 0.), (6., 0., 0.), (10., 0., 0.)])
print(points.evaluate("stress_yy")["stress_yy"])

full, _ = read_sim(ROOT / "basics/Kirsch Tension.watSim")
circle = full.results[full.active_id].path.circle((0, 0, 0), 5., samples=361, surface=True)
print(circle.evaluate("hoop_stress")["hoop_stress"][90])
```

`evaluate()` は指定した量のほかに、同じ位置での各成分も列として返します。表の `row(i)` で 1 点分を読めます。欠測値は CSV で空欄、JSON で `null` です。Python での評価や表の出力によって元の Study は変更されません。

## 4. 自分の Study でメッシュを比較する

`sweep()` は保存済みの Part を使い、メッシュ生成と求解を各段階で実行します。元の Study の設定、キャッシュ済みメッシュ、既存結果を保ったまま試せます。以下は片持ちはりの先端中央の変位を比較する例です。

```python
from watcad.sim import StaticStudy, load_part

beam = load_part(ROOT / "basics/Cantilever Beam.watPart")
study = StaticStudy(beam)
study.clamp(next(f for f in beam.faces if f.center_mm[0] == 0.))
study.force(next(f for f in beam.faces if f.center_mm[0] == 200.), [0., 0., -100.])

report = study.sweep(
    "global_size", [10., 7.5, 5.],
    evaluate=lambda r: {"tip": r.probe((200., 10., 5.))["displacement_z"]},
    tolerance={"tip": .01},
)
for row in report.rows:
    print(row["value"], row["status"], row.get("values"), row["relative_changes"])
print(report.summary()["converged"])
```

この例で実際に得た TET10 の結果は次の通りです。先端面の中央 1 点での値なので、検証レポートの端面平均とはわずかに異なります。

| 全体サイズ [mm] | 先端中央の Uz [mm] | 直前からの変化率 |
|---:|---:|---:|
| 10 | −0.771632 | 初回 |
| 7.5 | −0.774218 | 0.335% |
| 5 | −0.775671 | 0.188% |

この系列では 1% 以下の変化が 2 回続き、`converged` は `True` になりました。理論値との誤差は別途確認します。

| `parameter` | 変更する項目 | 細かくする方向 |
|---|---|---|
| `global_size`、`local_size` | 全体・局所の要素サイズ [mm] | 小さくする |
| `absolute_sag`、`local_sag` | 全体・局所のサグ [mm] | 小さくする |
| `growth_rate` | 要素サイズの成長率 | 1 より大きい値の範囲で小さくする |
| `edge_distribution`、`hole_distribution` | 辺・穴の分割数 | 増やす |
| `element_order` | 要素次数 | `[1, 2]` で TET4 と TET10 を比較 |

局所条件の変更には `specification="Hole Distribution.1"` のように、対象となる有効な [メッシュ設定](sim-mesh.md) の名前を渡します。上限は `max_dofs=` で指定でき、最大 180,000 自由度です。

`evaluate` を省略した場合は最大変位と最大ミーゼス応力を取り出し、変位は 1%、応力は 2% の変化率で判定します。独自の計測関数は 1 つの量、または量の名前をキーとする辞書を返します。ベクトルの変化率は差のノルムを前段階のノルムで割ります。`tolerance` には全量共通の比率または各量の比率を指定できます。

実際に細分化され、すべての許容変化率を 2 回連続で満たすと収束候補になります。自由度超過・実分割数の重複による `skipped` や `error` の後は比較を再開します。TET4 と TET10 の 2 段階だけでは収束判定はできません。各段階の値と理由は `report.rows`、JSON に変換できる要約は `report.summary()` に入ります。

## 5. 標準問題を一括検証する

```python
from watcad.verification import verify

report = verify("cantilever", orders=[1, 2], full=True)
print(report.folder, report.summary["status"], report.summary["acceptance"])
report.export_html(".local/cantilever.html")
```

`"kirsch_plate"` で円孔板、`"all"` で両問題を実行します。`full` を省略すると Quick になります。標準条件、理論値との誤差、正式判定の対象は [検証レポートの読み方](verification.md) を、拘束・表面力の指定は [解析条件の設定](verification-setup.md) を参照してください。
