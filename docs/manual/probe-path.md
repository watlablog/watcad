[操作マニュアル](../README.md) · [Simulation の画面操作](simulation-workbench.md) · [解析の Python API](simulation.md)

# Probe と Path で解析結果を調べる

**Help > Samples > Simulation > Kirsch Plate** を開きます。全板に一様引張荷重を与えた計算済みの例です。右上の **Results** で **Probe** を押すと 1 点の値を、**Path** を押すと経路に沿った分布を調べられます。

![円孔板の結果画面。穴の上に Probe、内周に Path を表示](../assets/screenshots/results-inspection.png)

## 穴の上の応力を読む

1. **Probe** をクリックし、**Quantity** で **Stress XX [MPa]** を選びます。
2. **Point [mm]** に `0, 10, 0` と入力します。この点は円孔中心から Y 方向へ 10 mm、板厚の中央です。画面上の表面や **Section View** で切った内部をクリックして位置を入力することもできます。
3. このサンプルでは約 12.27 MPa と表示されます。**Show annotation in Results** をオンにして **OK** を押すと、点と数値がモデル上に残ります。

<img src="../assets/screenshots/results-probe.png" alt="円孔板の点で引張方向の応力を確認する Probe" width="405">

**Interpolation** の初期設定は **Incident element mean** です。指定点を共有する各要素で変位を補間し、その微分からひずみと応力を求めます。共有点では、各要素のテンソル成分を算術平均した後で主応力やミーゼス応力を計算します。**Inspect element** を選ぶと、その要素から見た片側の値を一時的に確認できます。保存した Probe は再メッシュ後も平均値で評価します。

通常の応力コンターは要素重心の値を色で示します。Probe は指定位置で評価するため、同じ要素でも色から読み取った値と異なることがあります。ひずみの XY・YZ・ZX はテンソル成分で、工学せん断ひずみの半分です。

## 穴の周囲の応力をグラフで読む

1. ツリーの **Kirsch · Finite > Results > Path A · Hole** をダブルクリックします。
2. **Quantity** が **Hoop Stress [MPa]** になっていることを確認します。円の中心は `0, 0, 0`、法線は `0, 0, 1`、半径は 5 mm です。X 軸を 0° として、円孔を一周する 361 点を評価します。
3. グラフの上でポインターを動かすか、スライダーで位置を選びます。90° の点は穴の上端で、同梱の全板サンプルでは約 29.90 MPa です。角度ごとの位置が 3D 上のマーカーに連動します。
4. **CSV** または **JSON** を押すと、評価位置、値、要素番号、評価方法を出力できます。表示中のグラフに選んだ量に加え、同時に求めた他の成分も含まれます。

<img src="../assets/screenshots/results-path.png" alt="Path A で円周方向応力を確認。90 度のサンプル点を選択した状態" width="405">

### 新しい経路を作る

| Path type | 3D 操作と数値入力 |
|---|---|
| Line | 端点を順にクリック。**Start** と **End** で始点と終点を変更できます。 |
| Circle | **CAD rim** で円形エッジをクリックし、中心、半径、法線を取得します。**Center** で中心だけ選び直せます。 |
| Arc | 円弧の縁から取得するか、中心・法線・半径と開始角・終了角を入力します。 |
| Points | 順にクリックするか、1 行ごとに XYZ を入力します。指定した点だけが評価対象です。 |

座標はすべて変形前のグローバル座標、単位は mm です。穴の上面の縁を取得すると、中心の Z もその面の高さになります。板厚中央で調べる場合は中心の Z を 0 に変更してください。円周の角度はグローバル X 軸を円の面に投影した向きから法線まわりに測ります。法線が X 軸とほぼ平行のときは Y 軸を使います。

**Intersect nearby mesh surface** をオンにすると、指定半径の前後 10% の範囲で、各角度の半径方向にあるメッシュ表面との交点を探します。指定座標と実際の評価位置が異なる場合、画面に距離差 Δ を表示します。出力の `requested_mm` は指定位置、`xyz_mm` は評価位置です。交点が得られない箇所や材料の存在しない箇所は **Out of Domain** となり、グラフの線が途切れます。

**Local component directions** で局所 X 軸と XY 平面の Y 方向を指定すると、直交化した右手系で変位、応力、ひずみの各成分を確認できます。円弧・円周の **Radial Stress**、**Hoop Stress**、**Shear Stress** は円の中心と法線に基づく円筒座標系で評価します。

## 保存した測定位置を再利用する

- **OK** で Study の **Results** 配下に追加します。右クリックで表示切替、名前変更、削除ができます。変更は **Undo** ／ **Redo** に対応しています。
- `.watSim` に保存すると評価位置・経路と表示設定が残ります。Probe や Path の追加・編集だけで再計算は発生しません。
- 変形倍率を変えても同じ材料位置を評価します。再計算後も変形前の同じ座標を使用します。形状変更で材料の外になった点は **Out of Domain** と表示されます。
- 参照先の Part が見つからなくても、保存済みの解析メッシュから値を調べてエクスポートできます。CAD の縁の取得と定義の保存には参照先の Part が必要です。

## Python から同じ値を読む

次の例は [WATCAD を導入した仮想環境](../installation.md) の Python で実行できます。サンプルファイルは読み込みだけに使用し、CSV と JSON を実行ディレクトリに出力します。

```python
from watcad.samples import SIMULATIONS
from watcad.sim.storage import read_sim

sample = next(s for s in SIMULATIONS if s.title == "Kirsch Plate")
doc, _ = read_sim(sample.path)
result = doc.results[doc.active_id]

point = (0, 10, 0)
hit = result.probe(point)
if hit["valid"]:
    print(hit["stress_xx"], hit["elements"])
    side = result.probe(point, element=hit["elements"][0])
    print(side["stress_xx"])

path = result.path.circle(
    center=(0, 0, 0), radius=5, normal=(0, 0, 1),
    samples=361, surface=True,
)
values = path.evaluate("hoop_stress")
print(values["angle_deg"][90], values["hoop_stress"][90])
values.export_csv("hole.csv")
values.export_json("hole.json")
```

Python とエクスポートデータの要素番号は 0 始まり、画面表示は 1 始まりです。片側の値を得るには、上の例のように `hit["elements"]` の中から 1 つ選んで `element=` に渡します。
