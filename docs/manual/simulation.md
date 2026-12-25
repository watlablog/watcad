[操作マニュアル](../README.md) · [Simulation の画面操作](simulation-workbench.md) · [メッシュ設定](sim-mesh.md) · [材料](materials.md) · [全体構想](../architecture.md)

# PartBody の線形静解析をコマンドと Python で実行する

SS400 の梁の端を固定し、反対の端に 100 N を加えると、先端はどのくらいたわむでしょうか。
ここではサンプルを計算し、理論値と照合してから、自分の部品で固定面や荷重面を選んでみます。WATCAD の画面で試すには [Simulation のチュートリアル](simulation-workbench.md)を開いてください。

![PyVista で表示した 5 mm メッシュのミーゼス応力と変形前の梁](../assets/simulation/sim-mises.png)

対象は 1 つの `.watPart` の **PartBody** です。等方性、線形弾性、微小変形を仮定します。荷重や寸法の検討に使うときは、対象部品の支持条件、材料の値、メッシュを細かくしたときの結果の変化を確認してください。接触、塑性、座屈、大変形は扱いません。

## 1. サンプルを計算する

[初回ビルド](../../README.md#初回ビルド)を終えたら、WATCAD を閉じ、リポジトリの `watcad` フォルダで実行します。1 行目で解析用のネイティブ拡張と依存ライブラリを用意します。次回からは 2 行目以降を使えます。

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
.venv/bin/watcad sim verify --output .local/verification
.venv/bin/watcad sim view .local/verification/fine
```

`verify` は片持ち梁を 3 回、4 穴プレートを 1 回計算します。ターミナルに表示された `report.html` をブラウザで開くと、メッシュ、変形図、応力分布、収束グラフ、個別の判定が読めます。全項目に合格したときだけ `PASS` になります。

- `coarse`、`medium`、`fine` はそれぞれ 10、5、2.5 mm の梁です。`plate` は 4 穴プレートです。`sim view` の最後の引数で切り替えます。
- 出力先に既存のファイルがある場合は日時付きのサブフォルダを作ります。再実行後は出力された `Verification` のパスに `/fine` などを付けてください。
- 計算は別プロセスで動きます。途中で止めるにはターミナルで `Ctrl+C` を押します。
- 画面のない環境では `--extra gui` を省けます。`sim view` と `inspect --pick` には画面と GUI の依存関係が必要です。

## 2. 結果画面を操作する

**Result field** を変えると、視点を維持して表示量が変わります。[通常のビュー操作](navigation.md)と同じく左ドラッグで回転、中ドラッグでパン、ホイールでズームします。**Fit All** は全体表示、**Isometric** は斜め方向からの表示です。

| 項目 | 読み方 |
|---|---|
| Mesh / Show element edges | 外表面の要素を確認します。元のメッシュを見るには変形倍率を 0 にします |
| Displacement / Ux, Uy, Uz | 節点の変位の大きさ、または符号付き XYZ 成分を mm で示します |
| Von Mises / σxx、σyy、σzz / τxy、τyz、τzx | ミーゼス応力、垂直応力、せん断応力を MPa で示します。各要素の重心値をそのまま表示するため、隣の要素と色が異なることがあります |
| Reaction force | 拘束節点の反力の大きさを N で表示します。右下の Reaction XYZ は符号付き成分の合計です |
| Deformation scale | 0 は元形状、1 は実際の変形。初期表示は変位を見やすく拡大しています。倍率を変えても数値と凡例は変わりません |
| Show undeformed mesh | 変形前の要素を重ねます |

## 3. 自分の部品を解析する

**Help > Samples > Parts > Cantilever Beam** を開き、**File > Save As** で `Beam.watPart` として保存します。別の部品なら [Apply Material](materials.md) で材料を割り当てます。ここではリポジトリ直下に保存した例を示します。

```sh
.venv/bin/watcad sim inspect Beam.watPart --pick --output .local/setup
```

![LoadedEnd に梁の端面を選んだ面グループの画面](../assets/simulation/sim-picker.png)

1. **Face group** で **FixedEnd** を選び、X = 0 の端面を選択します。右の面一覧にポインターを置くと重心が分かります。
2. **LoadedEnd** に切り替え、X = 200 mm の端面を選択します。クリックで面を追加し、もう一度クリックすると外せます。**New Group** で別のグループを作れます。
3. **Save** でひな型を保存します。標準の 2 グループには完全固定と −Z 方向 100 N の例が入ります。新しいグループの条件は JSON に追記します。
4. `.local/setup/study.json` でメッシュサイズ、材料、荷重を確認してから計算します。

```sh
.venv/bin/watcad sim solve Beam.watPart --study .local/setup/study.json --output .local/beam
.venv/bin/watcad sim view .local/beam
```

`--pick` を省くと面の種類、面積、重心、法線や軸をターミナルに表示し、空の面グループを用意します。ひな型の `faces` にあるラベルを使って、例えば `"groups": {"FixedEnd": ["F4"], "LoadedEnd": ["F2"]}` と記入します。面番号は部品ごとに異なります。`source` と `faces` はそのまま残してください。

### 解析条件を編集する

次は JSON の設定部分です。使用する単位はキー名に含めています。`mesh.size_mm` を小さくすると細かく分割されます。

```json
{
  "mesh": {
    "size_mm": 5, "order": 2, "geometry": "curved",
    "sag_mm": null, "min_size_mm": null, "max_size_mm": null,
    "growth": 1.3, "curvature": true, "local": []
  },
  "material": "from_part",
  "restraints": [{"type": "clamp", "faces": "FixedEnd"}],
  "loads": [{"type": "force", "faces": "LoadedEnd", "vector_N": [0, 0, -100]}]
}
```

形式 2 のひな型では、上の `mesh` の各項目を残して値を変更します。1 次要素は `order` を `1`、`geometry` を `"straight"` にします。2 次要素は `order` を `2` にし、中間節点を CAD 曲面に合わせる `"curved"` と、辺の中点を使う `"straight"` を選べます。形式 1 の JSON は従来の直辺 2 次要素で読み込まれます。

すべてのベクトルはグローバル座標の X、Y、Z の順です。下表の条件を該当する配列に追加できます。

| 配列 | 例 | 意味 |
|---|---|---|
| `restraints` | `{"type":"clamp","faces":"FixedEnd"}` | 全変位を 0 に固定 |
| `restraints` | `{"type":"displacement","faces":"End","vector_mm":[0.1,null,0]}` | X に 0.1 mm、Y は自由、Z は固定 |
| `loads` | `{"type":"force","faces":"LoadedEnd","vector_N":[0,0,-100]}` | 選択面全体に合計 −100 N。面積に比例して配分 |
| `loads` | `{"type":"pressure","faces":"Walls","pressure_MPa":1}` | 材料に向かって押す圧力が正。穴の内面では半径方向外向き |
| `loads` | `{"type":"gravity","vector_m_s2":[0,0,-9.80665]}` | 全体に密度と重力加速度による荷重を追加 |

`material` は `"from_part"` で Part の実際の物性値を継承します。`"SS400"`、`"SUS304"`、`"A5052"` を指定すると、この解析だけ材料を変更できます。材料未設定の質量計測で使う仮密度は解析には使いません。

### 寸法変更と保存済みの結果

- [Simulation](simulation-workbench.md) の **Tools > Export Study JSON…** で書き出した条件を、参照先の `.watPart` と一緒に `sim solve` に渡せます。結果を画面から書き出す **Export Results…** の出力先も `sim view` で開けます。

- 同じ部品を編集して上書き保存したら、同じ JSON で再計算できます。加工履歴から一意に対応する面を探し、重心や面積の変化を報告します。分割や消失で特定できなければ、再度 `inspect` で面を選んでください。**Save As** で作った別 ID の部品も新しいひな型が必要です。
- 表示・非表示と作図先にかかわらず、PartBody の最終形状に残ったすべての立体を計算します。ブーリアンの工具 Body や独立した追加 Body は含みません。接続していない立体は個別に支持してください。
- 結果フォルダの `study.json` は使用条件、`summary.json` は実際の材料・品質・版・時間・数値、`mesh.npz` と `results.npz` は配列です。`solver.log` に進捗が残ります。フォルダ全体を移動すれば、元の Part がなくても `sim view` で表示できます。

## 4. Python から実行する

仮想環境の Python で実行します。WATCAD 内の Python Console では使えません。

```python
from watcad import sim
from watcad.samples import ROOT

part = sim.load_part(ROOT / "basics/Cantilever Beam.watPart")
part.define_group("FixedEnd", [f for f in part.faces if f.normal == (-1, 0, 0)])
part.define_group("LoadedEnd", [f for f in part.faces if f.normal == (1, 0, 0)])

study = sim.StaticStudy(part)
study.set_mesh(size_mm=5.0)
study.clamp(part.face_group("FixedEnd"))
study.force("LoadedEnd", vector_N=(0, 0, -100))
result = study.solve()
print(result.max_displacement_mm, result.max_von_mises_mpa)
folder = result.save(".local/python-beam")
print(folder)
result.show()
```

`sim.StaticStudy.load(part, "study.json")` で条件を再利用できます。`study.displacement(...)`、`study.pressure(...)`、`study.gravity(...)` は上の JSON と同じ単位です。`sim.load_result(folder)` で再読込します。`result.arrays["nodes"]` と `result.arrays["displacement_mm"]` は中間節点を含む節点順、`result.arrays["stress_MPa"]` は各四面体の重心における xx、yy、zz、xy、yz、zx の順です。

### ケースを複製して荷重を半分にする

上の `part` と `study` を使って、[画面での A/B 比較](simulation-workbench.md#3-荷重を変えて-ab-で比較する)と同じ 2 ケースを用意します。次のコードは条件だけを編集し、元の部品や計算結果は変更しません。

```python
doc = sim.SimulationDocument(part.history)
first = doc.import_study(study.to_dict())
second = doc.add_case(copy_id=first["id"])
second["loads"][0]["vector_N"][2] = -50.0
doc.commit()
doc.study(second).save("half-load.json")
```

`doc.commit()` は条件の編集を確定し、`doc.undo()` と `doc.redo()` で戻したりやり直したりできるようにします。`half-load.json` は `sim solve` に渡せます。画面から取り込む場合は同じ部品 ID の `.watPart` で **Tools > Import Study JSON…** を使います。**Help > Samples** が作る独立コピーには別の ID が付きます。

### 穴の分割数を変えて局所応力の収束を調べる

4 穴プレートの左 2 穴を固定し、右 2 穴に合計 100 N を下向きにかけます。荷重を受ける穴の周りを 16、32、48、64 分割して比較します。ここでは計算規模を抑えるため TET4 を選びます。このコードは仮想環境の Python で実行します。

```python
from watcad import sim
from watcad.materials import preset
from watcad.samples import ROOT

plate = sim.load_part(ROOT / "basics/Plate.watPart")
holes = [f for f in plate.faces if f.kind == "cylinder"]
plate.define_group("Supports", [f for f in holes if f.center_mm[0] < 50])
plate.define_group("LoadedHoles", [f for f in holes if f.center_mm[0] > 50])
case = sim.StaticStudy(plate, material=preset("SS400"))
case.clamp("Supports")
case.force("LoadedHoles", (0, 0, -100))
case.mesh.set_global(size_mm=6., order=1)
rule = case.mesh.hole_distribution("LoadedHoles", 16)
case.mesh.generate(progress=None)
print(case.mesh.quality().summary())

comparison = case.convergence(
    rule, [16, 32, 48, 64], "LoadedHoles",
    max_dofs=150_000, tolerance=0.02, progress=None,
)
for row in comparison.summary()["rows"]:
    print(row["divisions"], row["status"], row.get("dofs"),
          row.get("values"), row.get("relative_changes"), row.get("reason"))
```

- `quality().summary()` から節点数、自由度、CAD 面との偏差、スケーリングしたヤコビアンが小さい順に最大 5 要素の番号と頂点の平均位置などを取得できます。詳細な配列は `generate()` の戻り値に入っています。
- `case.convergence()` は元の設定を保ち、各段階の実分割数と結果を JSON に変換できる形で返します。指定面に接する要素重心のミーゼス応力の最大値と面積加重平均、面上の最大変位、指定面と全体の反力を確認できます。荷重面だけを指定すると通常その面の反力は 0 です。支持部の確認には比較領域を `"Supports"` に変えます。
- `relative_changes` は直前に計算が成功した段階からの変化率です。この例の `converged` は最大応力・最大変位・指定面の反力ベクトルの変化率がすべて 2% 以内で真になります。初回や許容値の指定がない場合は未判定です。計算上限を超えた段階は `skipped`、計算に失敗した段階は `error` になり、`reason` で理由を確認できます。
- [画面での局所設定](sim-mesh.md)に対応する関数は `local_size(faces=[...], size_mm=1.)`、`local_sag(faces=[...], sag_mm=.02)`、`edge_distribution("E1", divisions=20)`、`hole_distribution(...)`、`local_refinement("P1", level=1, distance_mm=5.)` です。いずれも `case.mesh` に対して呼び出します。面は Face オブジェクト、グループ名、`F1` など、辺は `E1`、点は `P1` などの識別子で指定します。識別子は `watcad sim inspect Beam.watPart --topology` で一覧を確認できます。設定には加工履歴に基づく参照が保存されます。

この例の実測では、48 分割から 64 分割で最大変位の変化は約 0.15% でしたが、穴周辺の最大ミーゼス応力は約 9.9% 変化しました。許容値 2% では **未収束** です。最大変位の変化が小さくても、応力を判断したい位置での変化は別に確認します。分割数や配置によって結果は変わります。

## 5. 梁理論との比較

![左端を完全に固定し、長さ200 mmの梁の右端面に合計100 Nを分布させる条件](../assets/simulation/conditions.png)

幅 $b=20$ mm、高さ $h=10$ mm、長さ $L=200$ mm。SS400 の $E=205{,}000$ N/mm²、ポアソン比 0.30 を使い、自重を含めません。[Euler–Bernoulli 梁理論](https://ocw.mit.edu/courses/2-001-mechanics-materials-i-fall-2006/e5a0d036c217b7c10b335ab17b56dcad_lec21.pdf) で $I=bh^3/12$、先端たわみの大きさは $FL^3/(3EI)$ です。

Apple Silicon Mac で [Gmsh](https://gmsh.info/doc/texinfo/gmsh.html#x2) 4.15.2 と [scikit-fem](https://scikit-fem.readthedocs.io/en/latest/api.html) 12.0.2 を用いた実測例です。計算時間はファイルの復元から応力計算までで、画像生成を含みません。メッシュは直線辺の四面体、変位は 10 節点の 2 次補間です。

| 目標寸法 | 節点数 | 要素数 | 自由度 | 先端平均 Uz | 理論差 | 時間 |
|---:|---:|---:|---:|---:|---:|---:|
| 10 mm | 977 | 422 | 2,931 | −0.771629 mm | 1.135% | 0.11 s |
| 5 mm | 4,168 | 2,014 | 12,504 | −0.775664 mm | 0.618% | 0.48 s |
| 2.5 mm | 21,644 | 12,626 | 64,932 | −0.776482 mm | 0.513% | 11.48 s |

![自由端のたわみを理論値と比較するメッシュ収束グラフ](../assets/simulation/convergence.png)

| 比較項目 | 理論値 | 2.5 mm の解析結果 | 合格基準 |
|---|---:|---:|---:|
| 自由端の面積平均 Uz | −0.780488 mm | −0.776482 mm | 理論差 2% 以内 |
| X = 100 mm 上面 σxx | +30 MPa | +29.99999 MPa | 理論差 5% 以内 |
| X = 100 mm 下面 σxx | −30 MPa | −30.00470 MPa | 理論差 5% 以内 |
| 支点の反力 Rz | +100 N | +100.000 N | 理論差 0.1% 以内 |
| 固定面重心まわりの My | −20,000 N·mm | −20,000.000 N·mm | 理論差 0.1% 以内 |

中から細への先端変位の変化は 0.105% で目標の 1% 以内でした。3 段階で力とモーメントの釣り合い誤差はそれぞれ 0.1% 以下でした。変位は自由端面を面積平均し、応力は中央断面の上下面で幅方向に平均しました。完全固定端の縁には局所的な応力集中があるため、表示されたミーゼス応力の最大値と固定端の公称曲げ応力 60 MPa は直接比較できません。

**4 穴プレート**では、X = 10 mm 側の 2 穴を完全固定し、X = 90 mm 側の 2 穴の内周面に合計 −100 N を指定しました。各穴の荷重は −50 N、全体の反力は +100 N でした。体積誤差は `plate/summary.json` の `quality.volume_error` に記録されます。

## 計算できない場合

- **Under-constrained** は立体が自由に移動・回転できる状態です。対象の立体に不足する拘束を加えます。**Conflicting displacements** は同じ節点に異なる変位を与えています。面の共有辺も確認します。
- 体積差が 1% を超える、各面の面積差が 2% を超える、要素が反転するなどの品質異常では、可能なら表面だけを 1 回細分化して再検査します。再試行時の表面目標寸法は `summary.json` の `quality.surface_size_mm` に残ります。
- 直接法のメモリ消費を抑えるため、この段階では分割前に形状の規模を確認し、18 万自由度を超える求解は停止します。目標メッシュ寸法を大きくして再計算してください。実際のメモリ使用量は要素の接続関係にも依存します。
- 組立の部品間で荷重を伝える接触や結合は[今後の開発項目](../architecture.md)です。
