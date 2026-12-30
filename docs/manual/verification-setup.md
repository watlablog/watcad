[操作マニュアル](../README.md) · [Simulation](simulation-workbench.md) · [標準問題と検証レポート](verification.md) · [Python API](verification-api.md)

# 標準問題の検証と円孔板の境界条件

**Tools > Verification** で、WATCAD が標準の片持ち梁や円孔板をどの程度正確に解けるか確認できます。現在開いている部品や解析ケースには手を加えません。

境界条件を変えて自分で解く場合は、[円孔板のサンプル](#円孔板を開いて境界条件を読む)を開き、**Setup** と **Compute** を使います。任意の部品で特定の点や線に沿った応力を調べるには [Probe と Path](probe-path.md) を使います。

## Tools から検証を実行する

1. [Simulation の実行環境](simulation-workbench.md#計算の準備)を用意し、**Start > Simulation** を選びます。計算済みの `.watSim` を開いてもかまいません。
2. **Tools > Verification** で **Cantilever Beam…**（片持ち梁）、**Kirsch Plate…**（円孔板）、**Run All Benchmarks…**（両方）から選びます。
3. 初回は **Quick** を選び、**Output directory** に出力先の親フォルダを指定して **Run** を押します。実行ごとに日時を付けたフォルダが作られます。
4. 画面上部でケース番号と計算条件を確認します。計算中も回転・パン・ズームができます。**Cancel** で中止すると、それまでに完了したケースのレポートを残します。
5. **Tools > Verification > Open Verification Report…** から実行先の `report.html` を選びます。ブラウザーで数値やグラフを確認できます。同じフォルダの `summary.json` にも各ケースの結果が残ります。

![片持ち梁と円孔板を Full で検証する設定。要素次数、メッシュ系列、収束基準と出力先を指定](../assets/simulation/verification-settings.png)

| 設定 | 使い方 |
|---|---|
| Run | **Quick** では計算の完了、メッシュ品質、力とモーメントの釣り合いを確認します。**Full** では規定の最細 TET10 で精度を判定します。 |
| Element order | TET4 は一次、TET10 は二次の四面体です。両方を選ぶと同じ精度目標で比較できます。 |
| Beam mesh levels | 梁を段階的に細分化する回数を 1〜10 で指定します。既定は Quick が 2 段階、Full が 4 段階です。 |
| Full circle divisions | 穴の全周を何分割するかを昇順で指定します。1/4 モデルで `32` を指定すると、90° の円弧には 8 分割を使います。8 以上の 4 の倍数を指定します。 |
| Maximum DOFs | 1 ケースあたりの自由度の上限です。既定値は 180,000 です。 |
| Convergence tolerances | 変位の変化率が 1% 以内、応力や応力集中係数の変化率が 2% 以内という各基準を変更できます。各量が 2 回連続で基準を満たすと収束候補です。 |

**QUICK OK** は基本動作の確認が済んだことを示します。正式な精度判定には **Full** を選び、TET10 と規定の細分化条件を含めてください。必要な計算が欠けると **INCOMPLETE** になります。収束候補のしきい値を変えても、理論値に対する許容誤差は変わりません。[判定基準とレポートの読み方](verification.md)

## 円孔板を開いて境界条件を読む

**Help > Samples > Simulation > Kirsch Plate Quarter** を開きます。ツリーで **Kirsch · Exact BC** をダブルクリックして有効にし、右上の **Setup** を押します。**Show Setup** と **Labels** をオンにすると、緑の記号が拘束、オレンジの矢印が表面力の向きを表します。

![1/4 円孔板の左と下の対称面、右上の頂点拘束、右と上の外周面の分布表面力](../assets/simulation/verification-setup.png)

同じ部品に 2 つのケースが入っています。**Kirsch · Finite** は有限幅の板を引っ張る通常のケースです。**Kirsch · Exact BC** では、無限板の理論解から求めた表面力を外周に与え、板厚方向の影響を切り分けるため、ケースの材料でポアソン比を 0 にします。どちらも通常の静解析ソルバーで解きます。理論値に合わせて計算結果を補正する処理はありません。

### Vertex Displacement で 1 点だけを拘束する

円孔板では X = 0 の面で X 変位、Y = 0 の面で Y 変位を 0 にしています。残る Z 方向の剛体移動を止めるため、外側の角 1 点で Z 変位を 0 にします。

1. **Restraints > Vertex Displacement.3** をダブルクリックして設定を確認します。新規に追加する場合は **Restraints** を右クリックし、**Vertex Displacement** を選びます。右側の **Restraints** パレットからも起動できます。
2. 3D 画面で PartBody の頂点を 1 つクリックします。サンプルでは X = 100、Y = 50、Z = −0.5 mm の頂点です。座標と点番号を確認します。
3. **Z** だけにチェックを付けて `0` mm とし、**OK** を押します。チェックを外した成分には、この条件からの拘束は加わりません。0 以外の強制変位も指定できます。

![外側の角で Z 成分のみ 0 mm に指定し、X と Y は自由にした頂点変位](../assets/simulation/verification-vertex.png)

選択できるのは実際に形状を構成する頂点です。円の中心などの補助点は対象外です。形状変更後に対応する頂点が一意に決まらない場合は **Needs selection** となります。頂点を選び直し、面の変位指定と矛盾がないことも確認してください。点支持の近傍ではメッシュを細かくすると応力が大きく変わることがあります。

### Distributed Traction で表面力を確認する

**Loads > Distributed Traction.1** をダブルクリックするか、右クリックして **Properties…** を選びます。表面力は単位面積あたりの力で、1 MPa は 1 N/mm² です。

![円孔板の外周面に与えた式、積分点での成分範囲、合力、原点まわりのモーメント、CAD 面上の値](../assets/simulation/verification-traction.png)

- **Tx、Ty、Tz** はグローバル座標系での表面力の各成分です。
- **Solved distribution** は計算結果が最新のときに表示されます。積分点での成分の最小・最大、選択面全体の合力、原点まわりの合モーメントを確認できます。
- **CAD surface samples** では、表示用の面の代表点で式を評価します。計算に使う有限要素の積分点とは位置や法線が異なる場合があります。

式の編集には Python または Study JSON を使います。GUI では **Tools > Export Study JSON…** で書き出し、編集したファイルを **Tools > Import Study JSON…** で読み込めます。**Compute > Mesh and Run** で新しい条件を計算します。

## Python で頂点拘束と表面力を試す

梁サンプルの両端を 10 MPa で引っ張ります。3 頂点を使って剛体移動と回転を抑えます。梁は長さ 200 mm、断面 20 × 10 mm です。各端面には向きが反対の 2,000 N が作用するので、両端を合わせた合力はほぼ 0 N です。

```python
from watcad.samples import ROOT
from watcad.sim import StaticStudy, load_part

part = load_part(ROOT / "basics/Cantilever Beam.watPart")
study = StaticStudy(part)
study.set_mesh(10.0)
study.vertex_displacement((0, 0, 0), [0, 0, 0])
study.vertex_displacement((200, 0, 0), [None, 0, 0])
study.vertex_displacement((0, 20, 0), [None, None, 0])

ends = [f for f in part.faces if f.center_mm[0] in (0, 200)]
study.traction(ends, ["10*nx", 0, 0])
study.save("tension.json")
result = study.solve()
print(result.metrics["traction_resultants"][0]["force_N"])
print(result.arrays["stress_MPa"][:, 0].mean())
```

最後の行は X 方向の平均応力で、約 10 MPa です。頂点は XYZ 座標のほか `"P1"` のような点番号でも指定できます。変位の自由成分は Python で `None`、JSON で `null` です。保存すると頂点の参照情報も記録されます。

例えば Y 方向に表面力を増やすには、`tension.json` の `loads` 内の要素を次のように変更します。`faces` には書き出した面グループ名を維持してください。

```json
{
  "type": "traction",
  "faces": "Faces.1",
  "vector_MPa": ["(10 + 0.1*y)*nx", 0, 0]
}
```

`x, y, z` は変形前のグローバル座標（mm）、`nx, ny, nz` は各点の外向き単位法線です。数値、括弧、`+ - * / **`、`pi`、`sin`、`cos`、`sqrt`、`abs`、`atan2` を使えます。角度はラジアンです。関数を追加したり、任意の Python コードを実行したりすることはできません。
