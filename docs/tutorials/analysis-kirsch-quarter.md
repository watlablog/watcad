[WATCADの導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# S03　円孔板の 1/4 を解析し、板幅の影響を調べる

**応用｜Simulation · Kirsch Plate Quarter**　円い穴のある板を左右に引っ張ります。穴の上端では、遠くからかけた応力の約 3 倍の応力が生じます。穴と板の端を離すと、この倍率はどう変わるでしょうか。

[![1/4板の結果。穴の上端側に応力の高い領域が見える。色はミーゼス応力、後で経路上の円周方向応力を測る](../assets/tutorials/analysis-kirsch-quarter/peak.png)](../assets/tutorials/analysis-kirsch-quarter/peak.png)

[準備](#白紙から始める) · [対称条件](#解析を始める) · [穴のメッシュ](#穴の縁を分割する) · [計算](#計算する) · [応力を読む](#穴の縁で何倍になるか) · [保存](#保存して開き直す) · [板幅を変える](#板幅を変える実習) · [結果と考察](#無限板の理論値と比べる)

## 白紙から始める

1. [静解析の導入](../../README.md#静解析を試す任意)を済ませて起動します。
2. [P05　1/4 円孔板を作る](part-kirsch-quarter.md) で左下を原点に合わせ、矩形と穴の円を完全拘束にします。`KirschPlateQuarter.watPart` を保存し、部品を開いたままここに戻ります。

すでに保存した場合は **File** → **Open** で `KirschPlateQuarter.watPart` を開きます。長さ 100 mm、幅 50 mm、厚さ 1 mm、原点を中心に R5 の切り欠きがある形です。全板での作業と比べたいときは [S02 全板の一様引張](analysis-kirsch.md) を参照してください。

**同梱の完成例を開いた方へ**　**Help** → **Samples** → **Simulation** 内の **Kirsch Plate Quarter** にある `Kirsch · Finite` がこの作例です。もう一つの `Exact BC` は[解析機能の検証用](../manual/verification.md)です。この実習では有限の板に一様な分布力を与えます。

## 解析を始める

### 1　モデルと対称面を確認する

1. 部品のタブで **Start → Simulation** を選び、ツリーの **Reference Model** の下に `KirschPlateQuarter.watPart` があることを確認します。
2. **Insert → Static Analysis** で解析ケースを作ります。`Static Analysis.1` を右クリックし **Rename…** で `Kirsch · Finite` に変更します。
3. ケースの左の三角を開きます。P05 で指定した材料のヤング率は **210 GPa**、ポアソン比は **0.30** です。

[![Simulationに入った直後の参照モデル。左下の円弧が元の穴の4分の1](../assets/tutorials/analysis-kirsch-quarter/start.png)](../assets/tutorials/analysis-kirsch-quarter/start.png)

板を縦・横に折り返すと元の全板になります。折り返す位置では、その面を突き抜ける方向だけ変位を 0 にします。板は引張方向に伸び、直角方向には縮めます。

[![正面図。左の狭い面にUx=0、下の狭い面にUy=0、右上裏の頂点にUz=0、右の狭い面にプラスX方向の500N](../assets/tutorials/analysis-kirsch-quarter/supports.svg)](../assets/tutorials/analysis-kirsch-quarter/supports.svg)

### 2　厚さ 1 mm の側面を 3 枚選ぶ

大きな表面を真上から見ると側面が隠れます。空白を左ドラッグして少し傾けます。必要なら中ボタンクリックで狙う箇所を中央に移し、ホイールを回して拡大します。[マウスとトラックパッドの操作](../manual/navigation.md)

1. 右の <img src="../assets/tutorials/simulation-tools/group.png" alt="Face Group" width="25"> **Face Group** を開き、**Name** を `Faces.1` にします。図の左、**X = 0** の側面をクリックし、R5 を除いた面積 **45 mm²** の 1 面だけを **OK** で登録します。
2. 同じ操作で、図の下、**Y = 0** の側面を `Faces.2` として登録します。面積は **95 mm²** です。
3. 図の右、**X = 100** の側面を `Faces.3` として登録します。面積は **50 mm²** です。

図の上辺に当たる側面と穴の内壁には何も設定しません。面の番号は作図順で変わります。選択を誤ったら **Clear** を押してから 1 枚だけ選び直します。

### 3　2 面に対称条件を設定する

1. 右側にある拘束アイコンの左下の三角を押します。
2. <img src="../assets/tutorials/simulation-tools/displacement.png" alt="displacement" width="25"> **Displacement** をクリックします。
3. **Support** で `Faces.1` を選び、**X** だけにチェックを付けます。X を `0` mm にして **OK** で確定します。Y と Z は自由です。
4. もう一度 **Displacement** を開き、今度は `Faces.2` を選びます。**Y** だけにチェックを付け、Y を `0` mm にして **OK** を押します。X と Z は自由です。

チェックの外れた欄は自由に動きます。全成分を固定する **Clamp** を使うと、対称面に沿った伸び縮みまで止めてしまいます。

### 4　板厚方向のずれだけを止める

1. 空白を左ドラッグし、板の裏側が見える向きにします。
2. 拘束アイコンの三角を押します。
3. <img src="../assets/tutorials/simulation-tools/vertex_displacement.png" alt="vertex_displacement" width="25"> **Vertex Displacement** をクリックします。
4. 穴から最も遠い角のうち、Z が **−0.5** の頂点をクリックします。欄に `(100, 50, -0.5)` が出ます。Z が +0.5 なら裏側の頂点を選び直します。
5. **Z** だけにチェックを付け、`0` mm にして **OK** で確定します。X と Y は自由です。

| 左面の X だけを止める | 右上裏の 1 頂点の Z だけを止める |
|---|---|
| <a href="../assets/tutorials/analysis-kirsch-quarter/displacement.png"><img alt="Faces.1の45平方ミリの平面でXだけを固定" width="315" src="../assets/tutorials/analysis-kirsch-quarter/displacement.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/vertex_displacement.png"><img alt="頂点のXYZ座標を確認しZだけを固定" width="315" src="../assets/tutorials/analysis-kirsch-quarter/vertex_displacement.png"></a> |

**なぜ頂点が必要？**　2 つの対称条件だけでは板全体が Z 方向に平行移動できます。1 点の Z だけを決めれば、板が厚さ方向に縮む自由は残ります。

### 5　全板と同じ 10 MPa で引く

右端面の面積は 50 × 1 = 50 mm² です。1 MPa は 1 N/mm² なので、**10 × 50 = 500 N** を分布させます。全板では右端 1,000 N、左端 −1,000 N でした。右上の 1/4 に残るのは右端面の半分です。

1. 右側の荷重アイコンの三角を押します。
2. <img src="../assets/tutorials/simulation-tools/force.png" alt="force" width="25"> **Distributed Force** をクリックします。
3. **Support** は `Faces.3`、**X** は `500` N、**Y** と **Z** は `0` N にして **OK** を押します。Z の初期値が残っていないことも確認します。
4. 右上の **Setup** で **Show Setup** と **Labels** をオンにします。右端にオレンジ色の矢印が付き、X の正方向を向きます。

<a href="../assets/tutorials/analysis-kirsch-quarter/force.png"><img alt="Faces.3に合計500 N。初期値のZ方向荷重を消す" width="350" src="../assets/tutorials/analysis-kirsch-quarter/force.png"></a>

[![左と下の切断面に緑の変位条件、右上の頂点にZ方向の拘束、右面にプラスXの分布力](../assets/tutorials/analysis-kirsch-quarter/setup.png)](../assets/tutorials/analysis-kirsch-quarter/setup.png)

## 穴の縁を分割する

まず同梱例と同じ 6 mm のメッシュを作ります。穴の近くでは応力が急変するので、円弧、円弧の端点、板厚方向の辺の 3 種類を指定します。

### 1　全体の大きさを決める

1. ツリーの <img src="../assets/tutorials/simulation-tools/mesh.png" alt="Mesh" width="25"> `Mesh.1` をダブルクリックします。
2. **Global** をクリックします。
3. **Element Size** に `6` mm と入力します。
4. **Element Order** で **Parabolic · TET10** を選びます。
5. **Midside Nodes** で **Follow CAD surfaces** を選びます。
6. **Absolute Sag** がオフであることを確認します。まだ **OK** は押さず、次のタブに進みます。

<a href="../assets/tutorials/analysis-kirsch-quarter/global.png"><img alt="6 mm、Parabolic TET10とCAD曲面追従を指定" width="390" src="../assets/tutorials/analysis-kirsch-quarter/global.png"></a>

[![穴の上側と下側の円弧2本、両端の頂点4個、それらをつなぐ板厚方向の辺2本](../assets/tutorials/analysis-kirsch-quarter/rim.svg)](../assets/tutorials/analysis-kirsch-quarter/rim.svg)

### 2　上下の円弧を各 8 分割する

1. **Local** で **Edge Distribution** を選び、**Add** で追加します。
2. 名前を `Quarter rims` にします。
3. 上面と穴の壁の境界、図の 1–2 の円弧をクリックします。
4. 板を回転し、裏の円弧 3–4 をクリックします。リストは 2 行です。
5. **Uniform Divisions** に `8` と入力します。開いた弧なので **Corner Nodes** は 9 です。
6. **Priority** で **Keep divisions** を選びます。

### 3　円弧の端点付近を細かくする

1. **Local** の上段で **Local Refinement** を選んで **Add** を押し、名前を `Rim endpoints` にします。
2. このメッシュ条件の対象を **Point** にし、上の端点 1 と 2、次に板を裏返して端点 3 と 4 を選びます。リストは 4 行です。
3. **Refinement Level** を `4` にします。
4. **Influence Distance** を `10` mm にします。

### 4　厚さ方向の短い辺を指定する

1. **Edge Distribution** を追加して `Through thickness` と名付けます。
2. 図の 1–3 と 2–4 を結ぶ長さ 1 mm の直線を順にクリックします。
3. **Uniform Divisions** に `1` と入力します。
4. **Priority** で **Keep divisions** を選びます。
5. **OK** をクリックします。

| 円弧 2 本 | 頂点 4 個 | 厚さ方向 2 本 |
|---|---|---|
| <a href="../assets/tutorials/analysis-kirsch-quarter/local-1.png"><img alt="円弧のUniform Divisionsを8にする" width="340" src="../assets/tutorials/analysis-kirsch-quarter/local-1.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/local-2.png"><img alt="端点のRefinement LevelとInfluence Distance" width="340" src="../assets/tutorials/analysis-kirsch-quarter/local-2.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/local-3.png"><img alt="厚さ1mmの2辺を各1分割" width="340" src="../assets/tutorials/analysis-kirsch-quarter/local-3.png"></a> |

画像は入力後に開き直した状態です。最上段は追加する種類、2 段目は編集している条件です。**Quarter rims** の値を直すときは 2 段目で選びます。設定ごとの意味は [メッシュの操作マニュアル](../manual/sim-mesh.md) にあります。

## 計算する

1. 右側の <img src="../assets/tutorials/simulation-tools/compute.png" alt="compute" width="25"> **Compute** をクリックします。
2. `Kirsch · Finite` にチェックを付けます。
3. **Mesh Only** をクリックします。
4. 生成が終わったら **Mesh** をクリックします。
5. 右上の **Show Setup** をオンにします。対称面に緑の点、右端にオレンジの三角形が付きます。
6. 穴の近くを中ボタンで 1 回クリックします。
7. ホイールで拡大します。穴の周囲の分割が外側より細かいことを確認します。

| 分割対象のケース | 生成されたメッシュ |
|---|---|
| <a href="../assets/tutorials/analysis-kirsch-quarter/compute-mesh.png"><img alt="左下のMesh Onlyで生成" width="325" src="../assets/tutorials/analysis-kirsch-quarter/compute-mesh.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/mesh.png"><img alt="メッシュ全体と拘束、荷重" width="580" src="../assets/tutorials/analysis-kirsch-quarter/mesh.png"></a> |

[![円弧の両端周辺と対称面にある緑の拘束節点。穴の内壁に拘束はない](../assets/tutorials/analysis-kirsch-quarter/zoom.png)](../assets/tutorials/analysis-kirsch-quarter/zoom.png)

8. **Compute** で `Kirsch · Finite` を選び、**Mesh and Run** を押します。
9. **Up to date** になったら **Results** を開きます。**Von Mises [MPa]** を選び、**Deformation scale** を `0` にすると、変形前の位置に応力分布が描かれます。

<a href="../assets/tutorials/analysis-kirsch-quarter/compute.png"><img alt="MeshedからMesh and Runで解く" width="350" src="../assets/tutorials/analysis-kirsch-quarter/compute.png"></a>

[![一様に引っ張った1/4板の結果。右端はプラス500 N、X方向の反力はおよそマイナス500 N](../assets/tutorials/analysis-kirsch-quarter/wbase.png)](../assets/tutorials/analysis-kirsch-quarter/wbase.png)

**確認**　今回の基準例は 2,252 個の TET10、4,337 節点、13,011 自由度です。要素分割は環境や作図順でも変わります。右上の **Reaction XYZ [N]** の先頭が約 **−500 N** になることも確認します。

## 穴の縁で何倍になるか

**Von Mises** の色で応力が高い場所を見つけたら、穴の縁に沿った引張・圧縮を **Hoop Stress** で読みます。ミーゼス応力は方向と符号を区別しません。倍率を求めるときには次の **Path A** の値を使います。

[![板厚中央のProbeと経路。AはX正方向から反時計回りに90度、BはY方向、CはX方向](../assets/tutorials/analysis-kirsch-quarter/paths.svg)](../assets/tutorials/analysis-kirsch-quarter/paths.svg)

### 1　穴から 5 mm 離れた点を測る

1. **Results** の **Probe** をクリックします。
2. **Quantity** は **Stress XX [MPa]** を選びます。
3. **Point [mm]** に `0, 10, 0` と入力します。原点から 10 mm、穴の縁から 5 mm の点です。
4. **Show annotation in Results** をオフにします。
5. 値が約 **12.22 MPa** になったら **OK** をクリックします。

<a href="../assets/tutorials/analysis-kirsch-quarter/probe.png"><img alt="本例のProbeではX方向の応力が12.22419 MPa" width="370" src="../assets/tutorials/analysis-kirsch-quarter/probe.png"></a>

### 2　Path A で穴の縁を 1° ずつ読む

1. **Path** をクリックします。
2. **Name** を `Path A · Hole` にします。
3. **Path type** は **Arc**、**Quantity** は **Hoop Stress [MPa]** を選びます。
4. 板厚中央で測るため、**Center [mm]** を `0, 0, 0`、**Normal** を `0, 0, 1` にします。
5. **Radius [mm]** は `5`、**Start [°]** は `0`、**End [°]** は `90` にします。
6. **Intersect nearby mesh surface** にチェックを入れます。指定した半径の近くにある実際のメッシュ境界を探す設定です。
7. **Samples** を `91` にします。両端を含めて 1° 間隔です。
8. **Show annotation in Results** をオフにします。
9. グラフのスライダーを左端に移します。`1/91` が穴の右端です。約 **−10.22 MPa** で圧縮されています。
10. スライダーを右端に移します。`91/91` が穴の上端で、約 **30.30 MPa** です。
11. スライダーを 1 目盛り戻し、`90/91` の **89°** を読みます。今回の 91 点で最も大きい値は **30.46867 MPa** でした。
12. **OK** をクリックします。

<a href="../assets/tutorials/analysis-kirsch-quarter/wbase-readout.png"><img alt="Arcの中心、法線、半径、角度、分割を入力した画面。91番目は90°で30.30278 MPa" width="409" src="../assets/tutorials/analysis-kirsch-quarter/wbase-readout.png"></a>

画面のグラフ左上の数値はグラフの上限、グラフ下の数値はスライダー位置での値です。**90° の測定値**と**91 点のうちの最大値**は区別します。今回の分割で隣り合う点の値が入れ替わっても、応力集中の位置が物理的に 1° 移動したとまでは判断できません。

### 3　Path B と C で穴から離れてみる

1. **Path** を開き、**Name** を `Path B · Y`、**Path type** を **Line**、**Quantity** を **Stress XX [MPa]** にします。
2. **Start** を `0, 5, 0`、**End** を `0, 50, 0`、**Samples** を `101` にして **Show annotation in Results** をオフにします。
3. スライダーを左から右へ動かし、穴の上端から離れると引張応力が下がることを確認して **OK** で確定します。
4. もう一度 **Path** で `Path C · X` を作ります。**Line** で **Stress YY [MPa]** を選びます。
5. **Start** を `5, 0, 0`、**End** を `100, 0, 0`、**Samples** を `101` にして **Show annotation in Results** をオフにします。
6. スライダーを左端に動かし、穴の右端で Y 方向の応力が負であることを確認して **OK** を押します。

### 全板の測定値と照らし合わせる

| 同じ座標・同じ量で比較 | [S02 全板](analysis-kirsch.md) | 今回の 1/4 板 |
|---|---:|---:|
| (0, 10, 0) の Stress XX | 12.27369 MPa | 12.22419 MPa |
| (0, 5, 0)、90° の Hoop Stress | 29.89881 MPa | 30.30278 MPa |

両方とも公称応力は 10 MPa で、穴の上端ではその約 3 倍です。全板と 1/4 板では穴付近の要素配置や、評価点に接する要素の組み合わせが異なります。対称条件を確認するときは、まず同じ座標と方向で比較します。

## 保存して開き直す

1. **File → Save** で部品と同じフォルダに `Kirsch Tension Quarter.watSim` として保存します。部品が未保存なら `KirschPlateQuarter.watPart` を先に保存します。
2. タブを閉じ、**File → Open** で保存した `Kirsch Tension Quarter.watSim` を開きます。
3. `Kirsch · Finite` の **Results** で `Path A · Hole` をダブルクリックし、穴の縁のグラフが戻ることを確認して **Cancel** で閉じます。

**基本の作例はここまでです。** この先は板幅の影響を見る追加実習です。基準にした .watPart と .watSim はこのまま残します。

## 板幅を変える実習

**予想してから試しましょう。** 同じ直径 10 mm の穴でも、板の端がすぐ近くにあるときと、十分遠くにあるときで、穴の縁の応力は同じでしょうか。

全板の幅を W、厚さを t とします。1/4 板の右端に与える力は **10 N/mm² × (W/2) × t** です。幅を変えて力を 500 N に固定すると、板を引っ張る強さまで変わってしまいます。ここでは長さ 200 mm、厚さ 1 mm、穴径 10 mm、ヤング率 210 GPa、公称応力 10 MPa をそろえます。

| ファイルの先頭名 | 全板の幅 W | 1/4 板の縦寸法 | 右端の力 X | Z だけ止める頂点 | Path B の終点 |
|---|---:|---:|---:|---|---|
| `W100` | 100 mm | 50 mm | +500 N | `100, 50, -0.5` | `0, 50, 0` |
| `W60` | 60 mm | 30 mm | +300 N | `100, 30, -0.5` | `0, 30, 0` |
| `W150` | 150 mm | 75 mm | +750 N | `100, 75, -0.5` | `0, 75, 0` |

### 1　比較の基準を作り、メッシュをそろえる

1. `Kirsch Tension Quarter.watSim` を開き、**File → Save As…** で **Part** を `W100.watPart`、**Simulation** を `W100.watSim` として順に保存します。
2. **Setup** をクリックします。
3. `Mesh.1` をダブルクリックします。
4. **Global** の **Element Size** を `4` mm にします。
5. **Local** をクリックします。
6. 2 段目の一覧から `Quarter rims` を選びます。
7. **Uniform Divisions** を `16` にします。円全体で 64 分割相当です。
8. **OK** をクリックします。端点の細分化レベル 4、影響距離 10 mm、板厚方向 1 分割は維持します。
9. **Compute** で `Kirsch · Finite` を選び、**Mesh and Run** を押します。
10. **Up to date** になったら **Results** を開きます。
11. `Path A · Hole` をダブルクリックします。
12. グラフ下のスライダーを 89° と 90° に動かし、それぞれの値を記録します。
13. **Cancel** をクリックします。
14. ⌘S を押します。

6 mm・8 分割の最初の計算はここで区切ります。幅の比較には **4 mm・16 分割で計算し直した 100 mm 板**を使います。

### 2　W60 と W150 の 2 組を順に作る

まず **W60** を作り、次節の再計算と保存まで進めます。次にここへ戻り、同じ操作で **W150** を作ります。2 回とも保存した `W100.watSim` から始めます。

1. `W100.watSim` を開いて **File → Save As…** を選び、部品を `W60.watPart`、解析を `W60.watSim` として順に保存します。2 回目は元の W100 を開き直し、`W150.watPart` と `W150.watSim` にします。
2. **Start → Part Design** に戻り、`Pad.1` を展開して `Sketch.1` をダブルクリックします。
3. 縦寸法 **50** をダブルクリックし、**Edit Dimension** で `30`（2 回目は `75`）に変更します。
4. 左下が原点に残り、右上が (100, 30) または (100, 75) に移って4辺が緑なら **Exit Sketcher** を押します。左下の穴の位置と半径は変わりません。

| W60 の縦寸法 | W150 の縦寸法 |
|---|---|
| <a href="../assets/tutorials/analysis-kirsch-quarter/w60-edit.png"><img alt="矩形の高さを30に変更" width="510" src="../assets/tutorials/analysis-kirsch-quarter/w60-edit.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/w150-edit.png"><img alt="矩形の高さを75に変更" width="510" src="../assets/tutorials/analysis-kirsch-quarter/w150-edit.png"></a> |

撮影には同梱部品の一時コピーを使ったため、画像のタブには元の部品名が表示されています。手元では **W60** または **W150** になっていれば正しい状態です。

### 3　支持・荷重と測定範囲も合わせる

1. **Start → Simulation** の **Setup** に戻ります。古い結果が残っていてもまだ値を読み取りません。
2. **Face Groups** の `Faces.1` をダブルクリックします。面積は W60 なら **25 mm²**、W150 なら **70 mm²** です。
3. **Cancel** をクリックします。
4. `Faces.3` をダブルクリックします。面積は **30 または 75 mm²** です。
5. **Cancel** をクリックします。
6. **Restraints** で **Vertex Displacement** をダブルクリックし、頂点が表の座標に移っているか確認します。**Z** だけが `0` の状態で **OK** を押します。
7. **Loads** の `Distributed Force.1` をダブルクリックし、**X** に W60 なら `300`、W150 なら `750` N を入れて確定します。
8. **Compute** で `Kirsch · Finite` を選び **Mesh and Run** を押します。
9. 計算後に **Results** をクリックします。
10. **Reaction XYZ [N]** の先頭が **−300 または −750** に変わったことを確認します。
11. `Path B · Y` をダブルクリックします。
12. **End** を W60 なら `0, 30, 0`、W150 なら `0, 75, 0` に変更します。
13. **OK** をクリックします。
14. `Path A · Hole` をダブルクリックします。半径 5、91 点は共通です。
15. スライダーで 89° と 90° を読みます。経路上の最大値は **CSV** からも調べられます。
16. **Cancel** で閉じます。
17. ⌘S で保存します。

面の参照が外れたら、**Face Groups** で該当する行をダブルクリックし、**Clear** を押し、図と同じ側面を選び、**OK** で確定します。メッシュ側の警告が残るときは **Mesh.1 > Local** で該当する条件の辺と頂点を再指定します。

## 無限板の理論値と比べる

| 幅 60 mm | 幅 100 mm | 幅 150 mm |
|---|---|---|
| <a href="../assets/tutorials/analysis-kirsch-quarter/w60.png"><img alt="幅60 mmの板の実画面" width="365" src="../assets/tutorials/analysis-kirsch-quarter/w60.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/w100.png"><img alt="幅100 mmの板の実画面" width="365" src="../assets/tutorials/analysis-kirsch-quarter/w100.png"></a> | <a href="../assets/tutorials/analysis-kirsch-quarter/w150.png"><img alt="幅150 mmの板の実画面" width="365" src="../assets/tutorials/analysis-kirsch-quarter/w150.png"></a> |
| [90° の測定画面](../assets/tutorials/analysis-kirsch-quarter/w60-readout.png) | [90° の測定画面](../assets/tutorials/analysis-kirsch-quarter/w100-readout.png) | [90° の測定画面](../assets/tutorials/analysis-kirsch-quarter/w150-readout.png) |

各図の色はミーゼス応力で、凡例は個別に変わります。下のグラフは 3 つとも **Path A の円周方向応力**を同じ縦軸で表示します。[91 点の比較データを開く（CSV）](../assets/tutorials/analysis-kirsch-quarter/hoop.csv)

[![0度から90度までの円周方向応力と、幅を穴径で割った比に対する応力集中係数。幅が広いほど3に近づく](../assets/tutorials/analysis-kirsch-quarter/study.svg)](../assets/tutorials/analysis-kirsch-quarter/study.svg)

ここでは **Kt = 経路上の 91 点の最大円周方向応力 / 公称応力 10 MPa** と定義します。公称応力の断面積は穴を差し引く前の幅 × 板厚です。

| 全幅 W | 自由度 | 90° の値 (MPa) | 91 点の最大 (MPa) | Kt | 3 との差 |
|---|---:|---:|---:|---:|---:|
| 60 mm | 17,208 | 30.938 | 31.089 | 3.1089 | +3.63% |
| 100 mm | 23,448 | 30.253 | 30.438 | 3.0438 | +1.46% |
| 150 mm | 31,083 | 30.160 | 30.291 | 3.0291 | +0.97% |

数値は教材用の一時コピーを WATCAD の **Mesh and Run** で計算した例です。3 条件とも最大となった評価角は 89° でした。別の分割では最大の角度や値に小さな差が出るので、比較時には 90° の値も残します。

**なぜちょうど 3 にならないのでしょうか。** 無限に広がる薄い板を一方向に引く [Kirsch の解](https://www.fracturemechanics.org/hole.html) では、穴の縁の円周方向応力は σθ = σ₀(1 − 2 cos 2θ) です。X 方向を 0° とすると、右端は −10 MPa、上端は +30 MPa になります。現実の板には端があります。板が狭いほど、穴の脇の狭い材料に引張力が集中します。幅を広げると、この例では **3.1089 → 3.0438 → 3.0291** と理論値 3 に近づきました。

今回は幅だけを変え、全長は 200 mm のままです。荷重を与える端面までの距離は同じで、厚さもあり、メッシュで近似しています。差のすべてを板幅だけで説明したり、一番広い板の計算が十分に収束したと判断したりはできません。次に調べるなら、板幅を固定して穴の分割数だけを増やします。

## 困ったとき

| 症状 | 確認する場所 |
|---|---|
| 正面から面をクリックできない | 板を傾け、厚さ 1 mm の側面を選びます。面積で照合します。 |
| 計算時に拘束不足が出る | 左 X、下 Y、右上裏の 1 点 Z の組み合わせを確認します。 |
| Path A に **Out of Domain** が出る | **Center** の Z、**Normal**、半径 5、**Intersect nearby mesh surface** を確認します。 |
| 穴の右側も正の値に見える | **Von Mises** の色には負号がありません。**Path A > Hoop Stress** で 0° を読みます。 |
| 幅を変えたのに数値が同じ | 荷重の更新、ケースの **Up to date**、反力の X 成分、測っているファイル名を確認します。 |

<details>
<summary>練習　全幅を 120 mm にするときの縦寸法、力、頂点と Path B の終点は？</summary>

1/4 板の縦寸法は 60 mm、右の端面積は 60 mm²、分布力は X = +600 N です。Z だけを止める頂点は `100, 60, -0.5`、Path B の終点は `0, 60, 0` です。穴の寸法や Path A は変えません。

</details>

---

[← S02 全板](analysis-kirsch.md) · [P05 部品を作り直す](part-kirsch-quarter.md) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md) · [WATCADの導入](../../README.md#初回ビルド)
