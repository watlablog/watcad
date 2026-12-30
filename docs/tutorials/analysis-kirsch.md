[WATCADの導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# S02　円孔板を両端から引っ張る

**中級｜Simulation · Kirsch Plate**　[白紙から P04 の円孔板を作る](part-kirsch-plate.md) ところから始めます。部品を保存したら、このページの [解析を始める](#解析を始める) に戻ってください。

板の両端を同じ強さで引くと、穴の縁にはどのくらいの応力が生じるでしょうか。変形と応力の色分けを確認した後、1 点を **Probe**、穴の縁とそこから伸びる 2 本の直線を **Path** で調べます。

[![全板の解析結果で穴の周りを拡大した図。穴の上下が赤く、左右が青い](../assets/tutorials/analysis-kirsch/saved.jpg)](../assets/tutorials/analysis-kirsch/saved.jpg)

[開始](#解析を始める) · [メッシュ](#板全体と穴の周囲でメッシュを分ける) · [拘束](#底面の3頂点を拘束する) · [荷重](#両端を引っ張る) · [計算](#メッシュを確認して計算する) · [応力の読み方](#点と経路で応力を読む) · [保存](#分布を切り替えて保存する)

- **用意するもの**　[静解析の導入](../../README.md#静解析を試す任意) を済ませた WATCAD と `KirschPlate.watPart`。
- **保存するもの**　同じフォルダに `Kirsch Tension.watSim`。条件、メッシュ、結果、点と経路をここに残します。
- **完成例**　メニューの **Help** → **Samples** で **Simulation** の **Kirsch Plate** を開けます。以下の手順では自作した部品を使います。

## 解析を始める

板は 200 × 100 × 1 mm、穴は直径 10 mm、原点は穴の中心で板厚の中央です。[P04](part-kirsch-plate.md) で作った矩形と円が完全拘束なら、位置と大きさを定めた状態で条件を設定できます。

1. 自分の部品を開いていない場合は **File → Open…** で `KirschPlate.watPart` を開きます。
2. **Start → Simulation** を選びます。同じタブのツリーが **Reference Model** に切り替わります。

[![まだ解析ケースがないSimulationの画面。Reference Modelに自作した板がある](../assets/tutorials/analysis-kirsch/simulation.jpg)](../assets/tutorials/analysis-kirsch/simulation.jpg)

3. **Insert → Static Analysis** で `Static Analysis.1` と `Mesh.1` を作ります。
4. `Static Analysis.1` を右クリックして **Rename…** を選び、`Kirsch · Finite` に変更します。

[![ケース名をKirsch · Finiteに変更。MaterialとMeshがケースの下にある](../assets/tutorials/analysis-kirsch/study.jpg)](../assets/tutorials/analysis-kirsch/study.jpg)

**ここで確認**　材料が `Elastic steel · 210 GPa` なら、P04 の値を引き継いでいます。まだ拘束を加えていないため、**Needs restraints** と表示されていても先に進めます。

## 板全体と穴の周囲でメッシュを分ける

### 板全体の大きさを決める

1. 右上の **Setup** の設定が図に重なる場合は、右端の **−** をクリックして折りたたみます。
2. **画面の右端**にある <img src="../assets/tutorials/simulation-tools/mesh.png" width="25" alt="Mesh"> **Mesh** をクリックします。右上に並ぶ **Setup / Mesh / Results** は表示の切り替えです。ここでは設定用のアイコンを使います。
3. **Global** の **Element Size** を `6` mm にします。
4. **Element Order** は **Parabolic · TET10**、**Midside Nodes** は **Follow CAD surfaces** を選びます。

[![GlobalでElement Size 6 mm、Parabolic TET10、Follow CAD surfacesを設定](../assets/tutorials/analysis-kirsch/global.jpg)](../assets/tutorials/analysis-kirsch/global.jpg)

### 穴の円周を 32 分割する

1. **Local** タブで **Add** の左から **Hole Distribution** を選び、**Add** で `Hole Distribution.1` を作ります。
2. ポインターを穴の中央に移し、ホイールで拡大します。
3. **Option**（Windows は **Alt**）を押しながら左ドラッグし、板を少し傾けます。穴の内側に細い帯が見える角度にします。
4. その帯をクリックします。オレンジに変わるのは**穴の内側の円筒面**です。対象の一覧に面が 1 件だけ入ります。
5. **Uniform Divisions** に `32` を入力します。**Corner Nodes** も 32 になります。
6. **Priority** は **Keep divisions** を選びます。
7. **Axial Size** をオンにして `1` mm にします。**Influence Distance** と **Growth Rate** はオフのままです。

[![円筒面を選択したLocal設定。Uniform Divisions 32、Keep divisions、Axial Size 1 mm](../assets/tutorials/analysis-kirsch/hole.jpg)](../assets/tutorials/analysis-kirsch/hole.jpg)

8. **OK** をクリックします。メッシュ生成は拘束と荷重を決めてから行います。

## 底面の3頂点を拘束する

両端から引くと板は長手方向に伸び、幅方向に縮みます。その動きを許しながら、板全体が移動・回転する自由度だけを止めます。同じ**底面の 3 頂点**に、合わせて 6 成分の変位を指定します。

![底面を下側から見た配置。右下のAをXYZ、左下のBをYZ、右上のCをZで拘束し、両端を外向きに引く](../assets/tutorials/analysis-kirsch/loads.svg)

| 底面の頂点 | 入力画面に出る座標 (X, Y, Z) mm | 0 mm に固定する成分 | 自由にする成分 |
|---|---|---|---|
| A | (−100, −50, −0.5) | X・Y・Z | なし |
| B | (100, −50, −0.5) | Y・Z | X |
| C | (−100, 50, −0.5) | Z | X・Y |

図は **+Y を上にして底面から見た向き**です。+X が左になるため、この後は画面上の左右だけで決めずに、選んだときに表示される座標で確認します。頂点番号は作図手順によって変わります。

### A の 3 成分を止める

1. **Option**（**Alt**）＋左ドラッグで板を回し、底面を手前にします。少し斜めから見ると、手前と奥の頂点が分かれます。
2. 右端の **Restraints** アイコンの左下の三角をクリックします。初回は <img src="../assets/tutorials/simulation-tools/clamp.png" width="25" alt="Clamp"> **Clamp** の絵です。
3. <img src="../assets/tutorials/simulation-tools/vertex_displacement.png" width="25" alt="Vertex Displacement"> **Vertex Displacement** をクリックします。
4. A の頂点をクリックします。座標が `(−100, −50, −0.5)` か確認します。違う場合は正しい頂点をクリックし直します。
5. **X・Y・Z** がすべてオンで値が 0 mm のまま、**OK** をクリックします。

[![頂点Aの入力画面。XYZに全てチェックを入れた状態](../assets/tutorials/analysis-kirsch/vertex-a.jpg)](../assets/tutorials/analysis-kirsch/vertex-a.jpg)

### B は長手方向へ動けるようにする

1. 右端に残った **Vertex Displacement** アイコンの中央をクリックします。
2. B の頂点 `(100, −50, −0.5)` をクリックします。
3. **X** のチェックだけを外し、Y と Z のみ 0 mm にして **OK** を押します。

### C は板厚方向だけ止める

1. もう一度 **Vertex Displacement** をクリックします。
2. C の頂点 `(−100, 50, −0.5)` をクリックします。
3. **X** と **Y** のチェックを外し、Z だけ 0 mm にして **OK** を押します。

| B ｜ X は自由 | C ｜ X・Y は自由 |
|---|---|
| [![頂点BではYとZだけを指定](../assets/tutorials/analysis-kirsch/vertex-b.jpg)](../assets/tutorials/analysis-kirsch/vertex-b.jpg) | [![頂点CではZだけを指定](../assets/tutorials/analysis-kirsch/vertex-c.jpg)](../assets/tutorials/analysis-kirsch/vertex-c.jpg) |

**ここで確認**　ツリーの **Restraints** を展開すると 3 件あります。チェックを外した成分は自由です。値が 0 でもチェックを付けると、その方向は動けません。

## 両端を引っ張る

端面積は 100 × 1 = 100 mm² です。公称応力を 10 MPa（10 N/mm²）にするため、**各端面の合計**を 10 × 100 = 1,000 N にします。左右で向きが反対なので、荷重を 2 件に分けます。

### +X 側の端面

1. **Option**（**Alt**）＋左ドラッグで上面を手前にし、+X 側の細い端面が見えるまで回します。
2. **Loads** アイコンの左下の三角をクリックします。
3. <img src="../assets/tutorials/simulation-tools/force.png" width="25" alt="Distributed Force"> **Distributed Force** をクリックします。
4. X = 100 mm の端面をクリックします。**Selected faces** の一覧には面積 **100 mm²** の平面が 1 件だけ入ります。
5. **X** に `1000`、**Y** に `0`、**Z** に `0` N を指定し、矢印が +X を向いたら **OK** を押します。Z の初期値 −100 N が残らないようにします。

### −X 側の端面

1. **Option**（**Alt**）＋左ドラッグで反対側の細い端面が見えるまで回します。
2. **Distributed Force** アイコンの中央をクリックします。
3. X = −100 mm の端面をクリックします。今回も面積 100 mm² の平面が 1 件だけです。
4. **X** は `-1000`、**Y** と **Z** は `0` N で確定します。矢印が −X を向きます。

| +X 端の合計力は +1,000 N | −X 端の合計力は −1,000 N |
|---|---|
| [![X 1000 N、YとZは0](../assets/tutorials/analysis-kirsch/force-right.jpg)](../assets/tutorials/analysis-kirsch/force-right.jpg) | [![X マイナス1000 N、YとZは0](../assets/tutorials/analysis-kirsch/force-left.jpg)](../assets/tutorials/analysis-kirsch/force-left.jpg) |

**ここで確認**　下のように両端のオレンジの矢印が外へ向き、荷重が 2 件、拘束が 3 件ある状態です。

[![Setupの全体像。両端に逆向きの荷重と底面3頂点の拘束](../assets/tutorials/analysis-kirsch/setup.jpg)](../assets/tutorials/analysis-kirsch/setup.jpg)

## メッシュを確認して計算する

1. 右端の緑の三角 <img src="../assets/tutorials/simulation-tools/compute.png" width="25" alt="Compute"> **Compute** をクリックします。
2. 一覧で `Kirsch · Finite` の左にチェックがなければクリックして付けます。
3. **Mesh Only** をクリックします。上の進捗バーが消えるまで待ちます。

| 計算するケースと 2 種類のボタン | Mesh Only の結果 |
|---|---|
| [![Compute画面で1ケースを選択](../assets/tutorials/analysis-kirsch/compute.jpg)](../assets/tutorials/analysis-kirsch/compute.jpg) | [![四面体メッシュの外表面](../assets/tutorials/analysis-kirsch/mesh.jpg)](../assets/tutorials/analysis-kirsch/mesh.jpg) |

4. 穴の上でホイールを回して拡大します。穴から離れた場所よりも、縁の周囲で三角形が細かくなっています。

[![穴の縁に沿うメッシュを拡大した図](../assets/tutorials/analysis-kirsch/mesh-hole.jpg)](../assets/tutorials/analysis-kirsch/mesh-hole.jpg)

5. **Compute** で `Kirsch · Finite` を選び **Mesh and Run** を押します。計算中も視点は変えられます。

完了すると **Results** が開きます。**Displacement [mm]** は変位の大きさです。赤い側が大きく動いています。頂点 A の X 方向を止めたので、+X 端の変位が大きくなります。画面下の凡例の最大値は、この作例で約 **0.00972 mm** でした。

[![初期の変位表示。右の端ほど大きく変位している](../assets/tutorials/analysis-kirsch/results.jpg)](../assets/tutorials/analysis-kirsch/results.jpg)

## 点と経路で応力を読む

ここからは**変形前**の座標を入力します。画面が回転していても、穴の中心は `0, 0, 0` のままです。数値は今回この部品を計算したときの例で、メッシュが変われば値も少し変わります。

![穴の上にProbe、穴を周回するPath A、上方へ向かうPath B、右へ向かうPath C](../assets/tutorials/analysis-kirsch/paths.svg)

### Probe ｜ 穴から 5 mm 離れた点

1. 右上の設定が閉じている場合は **＋** をクリックして開きます。
2. <img src="../assets/tutorials/analysis-kirsch/probe.png" width="25" alt="Probe"> **Probe** をクリックします。
3. **Quantity** に **Stress XX [MPa]** を指定します。引張方向の垂直応力です。
4. **Point [mm]** に `0, 10, 0` と入力します。穴の上端は Y = 5 mm なので、そこからさらに 5 mm 上です。
5. **Show annotation in Results** のチェックを外します。あとで複数の経路を重ねた際に文字が重ならず、結果はツリーから開けます。
6. 下に約 **12.27 MPa** が表示されたら **OK** をクリックします。

[![Probe.1で座標0,10,0のStress XXを読み取る。今回の結果は12.27369 MPa](../assets/tutorials/analysis-kirsch/probe.jpg)](../assets/tutorials/analysis-kirsch/probe.jpg)

### Path A ｜ 穴の縁を一周する

1. 右上の <img src="../assets/tutorials/analysis-kirsch/path.png" width="25" alt="Path"> **Path** をクリックします。
2. **Name** を `Path A · Hole` にします。
3. **Path type** に **Circle** を選ぶと円周方向の成分を選べます。
4. **Quantity** は **Hoop Stress [MPa]** にします。穴の縁に接する方向の応力です。
5. **Center [mm]** に `0, 0, 0` と入力します。
6. **Normal** は `0, 0, 1` のまま、**Radius [mm]** に `5` を入力します。
7. **Intersect nearby mesh surface** にチェックを付けます。円周に近いメッシュ表面で値を読み取ります。
8. **Samples** を `361` にします。始点と終点を両方含むため 1° 刻みです。
9. **Show annotation in Results** のチェックを外します。
10. グラフ下のスライダーを **90°**（`91/361`）までドラッグします。穴の上端 `(0, 5, 0)` で、今回の計算値は **29.89881 MPa** でした。
11. **OK** をクリックします。

[![Path Aの円周方向応力。90度と270度付近で山ができる](../assets/tutorials/analysis-kirsch/path-a.jpg)](../assets/tutorials/analysis-kirsch/path-a.jpg)

90° の値を 10 MPa で割ると **約 2.99 倍**です。これが今回の穴の上端での応力集中の大きさです。グラフ全体の最大値と、指定した角度の値は区別して読みます。

### Path B ｜ 穴の上端から板の上辺へ

1. **Path** をクリックします。
2. **Name** を `Path B · Y` にします。**Path type** は **Line** のままです。
3. **Quantity** は **Stress XX [MPa]** を選びます。
4. **Start [mm]** に `0, 5, 0` を入力します。
5. **End [mm]** に `0, 50, 0` を入力します。**Samples** は 101 のままにします。
6. **Show annotation in Results** のチェックを外します。
7. 最初の点で約 29.90 MPa と表示されることを確認して **OK** をクリックします。

### Path C ｜ 穴の右端から板の右辺へ

1. **Path** をクリックします。
2. **Name** を `Path C · X` にします。**Path type** は **Line** のままです。
3. **Quantity** は **Stress YY [MPa]** を選びます。今度は板幅方向の垂直応力を見ます。
4. **Start [mm]** に `5, 0, 0` を入力します。
5. **End [mm]** に `100, 0, 0` を入力します。**Samples** は 101 のままにします。
6. **Show annotation in Results** のチェックを外します。
7. 最初の点の応力が約 **−9.99 MPa** になったら **OK** をクリックします。負の符号はこの位置で Y 方向が圧縮になることを示します。

| Path B ｜ 穴から離れると引張応力が下がる | Path C ｜ 穴の右端では Y 方向が圧縮 |
|---|---|
| [![直線経路Bの引張方向応力](../assets/tutorials/analysis-kirsch/path-b.jpg)](../assets/tutorials/analysis-kirsch/path-b.jpg) | [![直線経路Cの幅方向応力](../assets/tutorials/analysis-kirsch/path-c.jpg)](../assets/tutorials/analysis-kirsch/path-c.jpg) |

## 分布を切り替えて保存する

1. ツリーの **Results** が閉じていたら左の三角をクリックします。`Probe.1` と 3 件の **Path** が並びます。

[![Resultsの下に保存されたProbeと3本のPath](../assets/tutorials/analysis-kirsch/complete.jpg)](../assets/tutorials/analysis-kirsch/complete.jpg)

2. 右上の結果項目を **Displacement [mm]** から **Von Mises [MPa]** に切り替えます。
3. 穴の中央にポインターを置き、ホイールで拡大します。上下に応力の高い領域が見えます。
[![Autoで変形を拡大表示し、穴の周囲を観察した結果](../assets/tutorials/analysis-kirsch/stress.jpg)](../assets/tutorials/analysis-kirsch/stress.jpg)

4. **Deformation scale** の **1×** をクリックします。**Auto** で拡大していた変形が実際の倍率に戻ります。変形倍率を変えても、先ほど読み取った応力の値は変わりません。
5. **File → Save** で、`KirschPlate.watPart` と同じフォルダに `Kirsch Tension.watSim` として保存します。

[![Kirsch Tension.watSim の保存後、Von Mises の表示で穴の上下に高応力域を確認](../assets/tutorials/analysis-kirsch/saved.jpg)](../assets/tutorials/analysis-kirsch/saved.jpg)

**完成チェック**　作業フォルダに `KirschPlate.watPart` と `Kirsch Tension.watSim` が揃います。部品へのリンクは解析側が持ちます。次の手順で再開できます。

6. タブを閉じ、**File → Open…** で `Kirsch Tension.watSim` を開きます。
7. 右上の **Results** に切り替え、ツリーの **Results** を展開します。`Path A · Hole` をダブルクリックし、再計算せずに円周のグラフを読めることを確認して **Cancel** で閉じます。

## うまくいかないとき

| 状態 | 戻る場所 |
|---|---|
| 穴の壁や細い端面を選べない | 拡大して少し傾け、面に幅が見えてからクリックします。荷重に余分な面が入ったら **Clear** で選び直します。 |
| 計算で拘束不足になる | A・B・C の座標と有効な成分を表と比べます。特に B の Y と C の Z を確認します。 |
| 板が下向きに曲がる | 2 件の **Distributed Force** をそれぞれダブルクリックして、Z の初期値 −100 が 0 に変更されているか確認します。 |
| **Probe** や **Path** が見えない | 計算完了後、右上の **Results** → **＋** を押します。グラフはツリーで経路名をダブルクリックしても開きます。 |
| 凡例とグラフの値が違う | 色の **Von Mises** は要素重心での相当応力です。**Path A** は縁で補間した円周方向応力です。比較するときは位置と応力成分をそろえます。[点と経路の評価方法](../manual/probe-path.md)も参照してください。 |

## 練習　対称モデルにかける力を決める

次は右上 1/4 だけを使います。引張側の端面の幅は 50 mm、板厚は 1 mm です。公称応力を同じ 10 MPa にするには、+X 側の合計を何 N にしますか。

<details>
<summary>答えと計算</summary>

端面積が 50 × 1 = 50 mm² なので、10 N/mm² × 50 mm² = **500 N** です。長手方向の長さが半分になっても、端面積は幅と厚さから決まります。そのため荷重は全板の片端の半分です。

</details>

[← S01 片持ち梁](analysis-cantilever.md) · [P05 1/4 板を作る](part-kirsch-quarter.md) · [次の解析 S03 対称モデル →](analysis-kirsch-quarter.md)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
