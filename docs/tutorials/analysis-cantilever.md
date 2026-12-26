[WATCADの導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# S01　片持ち梁を作り、先端のたわみを測る

**初級｜Analysis · Cantilever Bending**　片側を固定した鋼の棒を下向きに押します。荷重を半分にすると、先端はどれくらい戻るでしょうか。自分で作った梁に 100 N と 50 N を加え、色と数値の両方で確かめます。

[![完成例。青い梁が変形後、薄いグレーが元の形。表示倍率20倍で右端が下がる](../assets/tutorials/analysis-cantilever/beam.png)](../assets/tutorials/analysis-cantilever/beam.png)

[準備](#白紙から始める) · [条件設定](#解析を始める) · [計算](#メッシュと計算) · [先端の計測](#先端の変位を読む) · [理論値](#梁理論と比べる) · [保存](#保存して開き直す) · [寸法を変える](#長さと高さを変える) · [メッシュの比較](#メッシュを細かくするとどうなるか)

## 白紙から始める

1. [静解析用のパッケージを導入して起動](../../README.md#静解析を試す任意)します。白紙と WATCAD のロゴが見えます。
2. [P03 片持ち梁を作る](part-cantilever-beam.md) を開きます。
3. P03 の最後まで進めて `Cantilever Beam.watPart` を保存します。
4. P03 末尾の解析へのリンクからこのページへ戻ります。部品のタブは開いたままにします。

**すでに保存した方**は **File** → **Open** で自分の `Cantilever Beam.watPart` を選びます。形状が X = 0～200、Y = 0～20、Z = 0～10 mm で、材料が **SS400** ならここから同じ操作です。

**完成例と照らし合わせるとき**は **Help** → **Samples** → **Analysis** 内の **Cantilever Bending** をクリックします。計算済みの別文書で開きます。自作の条件を設定するときは元の部品タブに戻ります。

## 解析を始める

### 1　部品のタブで解析ケースを作る

1. 梁のタブをクリックします。
2. メニューバーの **Start** をクリックします。
3. **Simulation** をクリックします。左上に **Reference Model** が現れます。
4. ツリーの **Reference Model** の左の三角を開き、部品名を確認します。
5. **Insert** をクリックします。
6. **Static Analysis** をクリックします。`Mesh.1` と `Static Analysis.1` ができます。
7. `Static Analysis.1` を右クリックします。
8. **Rename…** をクリックします。
9. 名前欄を `Beam · 100 N` に置き換えます。
10. **OK** をクリックします。
11. ケースの左の三角を開きます。**Material** の行に **SS400 (Part)** と出れば、部品のヤング率 205 GPa、ポアソン比 0.30 を引き継いでいます。

[![Simulationに切り替えた直後。Reference Modelの下に梁のPartBodyがある](../assets/tutorials/analysis-cantilever/start.png)](../assets/tutorials/analysis-cantilever/start.png)

### 2　梁の両端に名前を付ける

固定端と自由端はどちらも **20 × 10 mm、面積 200 mm²** です。長い面を押さないよう、先に 2 面を別々の **Face Group** にします。X 軸の矢印が向く側が自由端です。

[![固定端のX座標は0、荷重端は200。オレンジの矢印は下向きの合計100 N](../assets/simulation/conditions.png)](../assets/simulation/conditions.png)

1. 空白を左ドラッグし、X = 0 側の小さな長方形が見えるまで回します。
2. 右側の <img src="../assets/tutorials/simulation-tools/group.png" alt="group" width="25"> **Face Group** をクリックします。
3. **Name** に `Fixed end` と入力します。
4. X = 0 側の端面の中央をクリックします。リストに面が 1 行だけ現れます。
5. 面積が **200 mm²** であることを確認して **OK** をクリックします。
6. 空白を左ドラッグして反対側の小さな端面を手前に向けます。
7. **Face Group** をクリックします。
8. **Name** に `Free end` と入力します。
9. X = 200 側の端面の中央をクリックします。
10. リストが **200 mm²** の 1 面だけになったら **OK** をクリックします。

<a href="../assets/tutorials/analysis-cantilever/fixed-end.png"><img alt="Fixed end の入力欄。平面1枚の面積は200平方ミリメートル" width="365" src="../assets/tutorials/analysis-cantilever/fixed-end.png"></a>

**確認**　ツリーの **Face Groups** を開くと `Fixed end` と `Free end` があります。面の番号は作り方で変わります。間違えたときはグループをダブルクリックし、**Clear** を押して選び直します。

### 3　左端を完全固定し、右端を押す

1. 右側の <img src="../assets/tutorials/simulation-tools/clamp.png" alt="clamp" width="25"> **Clamp** をクリックします。別の拘束の絵が出ているときは左下の小さな三角を押して **Clamp** を選びます。
2. **Support** の選択欄を開きます。
3. `Fixed end` をクリックします。
4. **OK** をクリックします。固定端に緑の記号が付きます。
5. 右側の <img src="../assets/tutorials/simulation-tools/force.png" alt="force" width="25"> **Distributed Force** をクリックします。見当たらない場合は荷重アイコンの三角を押して選びます。
6. **Support** の選択欄を開きます。
7. `Free end` をクリックします。
8. **X** を `0` N にします。
9. **Y** を `0` N にします。
10. **Z** に負号を付けて `-100` N と入力します。
11. **OK** をクリックします。

| 固定する面 | 力を加える面 |
|---|---|
| <a href="../assets/tutorials/analysis-cantilever/clamp.png"><img alt="ClampのSupportはFixed end" width="350" src="../assets/tutorials/analysis-cantilever/clamp.png"></a> | <a href="../assets/tutorials/analysis-cantilever/force.png"><img alt="Distributed ForceのSupportはFree end、Zはマイナス100" width="350" src="../assets/tutorials/analysis-cantilever/force.png"></a> |

この力は面全体で合計 100 N です。分布させる面は垂直でも、力の方向はグローバル座標の −Z です。**Gravity** は追加しません。

### 4　要素サイズを決める

1. ツリーの <img src="../assets/tutorials/simulation-tools/mesh.png" alt="Mesh" width="25"> `Mesh.1` をダブルクリックします。
2. **Global** をクリックします。
3. **Element Size** に `5` mm と入力します。
4. **Element Order** の一覧を開きます。
5. **Parabolic · TET10** を選びます。四面体の角 4 点と辺の中間 6 点で変位を表します。
6. **Midside Nodes** を **Follow CAD surfaces** にします。
7. **Absolute Sag** がオフであることを確認します。
8. **OK** をクリックします。メッシュの生成はこの後で行います。

<a href="../assets/tutorials/analysis-cantilever/global.png"><img alt="全体の目標サイズ5 mm、2次四面体、曲面追従を指定" width="405" src="../assets/tutorials/analysis-cantilever/global.png"></a>

### 5　50 N のケースを複製で作る

1. ツリーの `Beam · 100 N` を右クリックします。
2. **Duplicate** をクリックします。
3. 増えたケースを右クリックします。
4. **Rename…** をクリックします。
5. 名前を `Beam · 50 N` にします。
6. **OK** をクリックします。
7. `Beam · 50 N` をダブルクリックします。作業中のケースに下線が付きます。
8. そのケースの **Loads** の左の三角を開きます。
9. `Distributed Force.1` をダブルクリックします。
10. **Z** だけを `-50` N にします。
11. **OK** をクリックします。
12. 元の `Beam · 100 N` をダブルクリックします。

[![100 NのSetup。2ケースが同じMesh.1と面グループを使い、緑の固定とオレンジの荷重が反対の端にある](../assets/tutorials/analysis-cantilever/setup.png)](../assets/tutorials/analysis-cantilever/setup.png)

**ここで確認**　2 ケースの違いは力だけです。緑の固定とオレンジの荷重が反対の端にあり、荷重が −Z を向くことを確認します。

## メッシュと計算

1. 右側の <img src="../assets/tutorials/simulation-tools/compute.png" alt="compute" width="25"> **Compute** をクリックします。
2. **ALL** がオフならクリックし、2 行ともチェックします。
3. **Mesh Only** をクリックします。
4. 進捗表示が消えたら、右上の **Mesh** をクリックします。
5. **Show Setup** をオンにします。端面を回して、緑の点が固定側、オレンジの三角形が荷重側にあることを確認します。

| 計算対象を選ぶ | メッシュ生成後 |
|---|---|
| <a href="../assets/tutorials/analysis-cantilever/compute-mesh.png"><img alt="ALLを選んで左下のMesh Onlyを押す" width="370" src="../assets/tutorials/analysis-cantilever/compute-mesh.png"></a> | <a href="../assets/tutorials/analysis-cantilever/compute.png"><img alt="両方がMeshedになったらMesh and Runへ" width="370" src="../assets/tutorials/analysis-cantilever/compute.png"></a> |

[![Mesh画面。梁全体を分割し、両端の条件を確認する](../assets/tutorials/analysis-cantilever/mesh.png)](../assets/tutorials/analysis-cantilever/mesh.png)

6. 再び **Compute** をクリックします。
7. **ALL** にチェックが入っていなければクリックします。
8. **Mesh and Run** をクリックします。
9. ツリーで両方が **Up to date** になったら、`Beam · 100 N` をダブルクリックします。
10. 右上の **Results** をクリックします。

## 先端の変位を読む

1. 右上の結果項目の一覧を開きます。
2. **Uz [mm]** を選びます。Z 方向の変位で、下向きは負です。
3. **Deformation scale** に `20` を入力します。
4. Enter を押します。
5. **Show Undeformed Shape** をオンにします。元の形と曲がった形が重なります。
6. **Reaction XYZ [N]** の 3 番目の数を読みます。約 `+100` N なら、加えた −100 N とつり合います。
7. **Probe** をクリックします。
8. **Quantity** を開きます。
9. **Displacement Z [mm]** を選びます。
10. **Point [mm]** に `200, 10, 5` を入力します。これは変形前の右端面の中心です。
11. **Interpolation** は **Incident element mean** のまま、値が約 **−0.77567 mm** と出ることを確認します。
12. **OK** をクリックします。ケースの **Results** に `Probe.1` が残ります。

| 先端の 1 点 | 中心線に沿った 101 点 |
|---|---|
| <a href="../assets/tutorials/analysis-cantilever/beam-readout.png"><img alt="Probeで先端中央のUzを読み取る" width="380" src="../assets/tutorials/analysis-cantilever/beam-readout.png"></a> | <a href="../assets/tutorials/analysis-cantilever/centerline.png"><img alt="Lineで中心線に沿って変位が増える様子を見る" width="380" src="../assets/tutorials/analysis-cantilever/centerline.png"></a> |

### 固定端から先端までのグラフを作る

1. 右上の **Path** をクリックします。
2. **Path type** で **Line** を選びます。
3. **Quantity** で **Displacement Z [mm]** を選びます。
4. **Start** に `0, 10, 5` と入力します。
5. **End** に `200, 10, 5` と入力します。
6. **Samples** に `101` と入力します。
7. スライダーを左端へ動かします。固定端の値はほぼ 0 です。
8. スライダーを右端へ動かします。先ほどの **Probe** と同じ値です。
9. **OK** をクリックします。

### 2 ケースを同じ色の範囲で見る

1. 右側の <img src="../assets/tutorials/simulation-tools/compare.png" alt="compare" width="25"> **Compare** をクリックします。
2. **A** に `Beam · 100 N` を指定します。
3. **B** に `Beam · 50 N` を指定します。
4. ダイアログの **Compare** をクリックします。
5. 右上の **A** をクリックします。
6. 次に **B** をクリックします。色の範囲と変形倍率が同じなので、曲がり方をそのまま比較できます。

[![同じ視点と変形倍率で荷重の違いを見るAとBのボタンと数値表](../assets/tutorials/analysis-cantilever/compare.png)](../assets/tutorials/analysis-cantilever/compare.png)

**読み分け**　表の変位の大きさの最大値は 0.776224 mm と 0.388112 mm です。**Probe** で取った値は先端中央の Z 成分です。場所と量の定義が違うので、わずかに異なります。表示を 20 倍にしても測定値を 20 で割る必要はありません。

## 梁理論と比べる

X 方向の長さを L、Y 方向の幅を b、Z 方向の高さを h とします。片持ち梁の先端に下向きの力 F が働くとき、細長い梁の曲げ理論では次のようになります。[Purdue 大学の梁の公式表](https://www.purdue.edu/freeform/me323/wp-content/uploads/sites/2/2023/10/Exam2-Equations-_Superposition_Fall-2023_10_27_2023.pdf#page=2)

| 量 | 代入する値 |
|---|---|
| 断面二次モーメント I = bh³ / 12 | 20 × 10³ / 12 = 1,666.667 mm⁴ |
| ヤング率 E | 205 GPa = 205,000 N/mm² |
| 先端の変位 Uz = −FL³ / (3EI) | −100 × 200³ / (3 × 205,000 × 1,666.667) ≈ **−0.78049 mm** |
| 大きさの相対差 | (0.77567 / 0.78049 − 1) × 100 ≈ **−0.62%** |

ここでは自分でクリックして再現できる **端面中央の 1 点** を比べています。[自動検証の梁](../manual/simulation.md#5-梁理論との比較) は端面全体で面積平均した値を使います。三次元の固定端では横方向の変形も拘束され、力も端面に分布します。単純な梁の式との差には、境界条件や三次元の変形、メッシュの粗さが含まれます。

## 保存して開き直す

1. **File** をクリックします。
2. **Save** をクリックします。P03 で部品を保存していない場合は先に部品名を指定します。
3. 解析の保存先に部品と同じフォルダを選びます。
4. ファイル名を `Cantilever Bending.watSim` にします。
5. **Save** をクリックします。
6. タブの **×** をクリックします。
7. **File** をクリックします。
8. **Open** をクリックします。
9. `Cantilever Bending.watSim` を選択します。
10. **Open** をクリックします。
11. `Beam · 100 N` の **Results** を開きます。
12. `Probe.1` をダブルクリックし、先端の値を確認します。
13. **Cancel** で閉じます。

**ここまでで基本の作例は完成です。** `.watSim` が部品を参照します。次回、解析を続けるときも `.watSim` を開きます。下の実習は自分の作業フォルダに追加する比較用のコピーを使います。

## 長さと高さを変える

同じ力をかけるとき、長さを半分にする方法と高さを倍にする方法ではどちらが効くでしょうか。基準とするのは 200 × 20 × 10 mm、100 N、5 mm メッシュの梁です。撮影には同梱部品の一時コピーを使ったため、画像のタブには元の部品名が表示されています。手元では比較用の名前を付けて保存します。

[![先端中央のたわみの実測値を横棒、梁理論を縦線で比較。長さを半分、高さを倍とした梁はいずれも約0.097 mm](../assets/tutorials/analysis-cantilever/study.svg)](../assets/tutorials/analysis-cantilever/study.svg)

### 1　比較用のファイルを作る

1. 基準の `Cantilever Bending.watSim` のタブを開きます。
2. **File** をクリックします。
3. **Save As…** をクリックします。
4. **Part** の保存画面で `Short.watPart` と入力します。
5. **Save** をクリックします。
6. **Simulation** の保存画面で `Short.watSim` と入力します。
7. **Save** をクリックします。これでコピーの部品と解析が互いに関連付けられます。

形状は同じタブの全ケースで共通です。荷重だけを変えるときに使った **Duplicate** では、両ケースの長さが一緒に変わります。

### 2　長さだけを 100 mm にする

1. **Start** をクリックします。
2. **Part Design** をクリックします。
3. ツリーの `Pad.1` の左の三角を開きます。
4. `Sketch.1` をダブルクリックします。
5. 長辺に付いた **200** の寸法文字をダブルクリックします。
6. **Edit Dimension** に `100` を入力します。
7. Enter を押します。原点側が動かず、長辺が半分になったことを確認します。
8. **Exit Sketcher** をクリックします。
9. **Start** をクリックします。
10. **Simulation** をクリックします。
11. 右上の **Setup** をクリックします。
12. `Beam · 100 N` をダブルクリックします。

[![スケッチの長辺に100を入力。短辺の20はそのまま](../assets/tutorials/analysis-cantilever/short-edit.png)](../assets/tutorials/analysis-cantilever/short-edit.png)

### 3　再計算し、測る場所を新しい先端へ移す

1. **Face Groups** を開きます。固定側が X = 0、荷重側が X = 100 の端面であることを確認します。参照が切れたら該当グループをダブルクリックし、**Clear** → 新しい端面 → **OK** の順に選び直します。
2. **Compute** をクリックします。
3. `Beam · 100 N` にだけチェックを付けます。
4. **Mesh and Run** をクリックします。
5. **Up to date** を確認して **Results** をクリックします。
6. ツリーの `Probe.1` をダブルクリックします。元の X = 200 は梁の外にあり、**Out of Domain** になることがあります。
7. **Point [mm]** を `100, 10, 5` に変更します。
8. 約 **−0.09673 mm** と読めたら **OK** を押します。
9. 中心線の `Path.1` をダブルクリックします。
10. **End** を `100, 10, 5` に変更します。
11. **OK** をクリックします。
12. ⌘S で比較用の組を保存します。

| 長さ 100 mm の変形 | 新しい先端の測定 |
|---|---|
| <a href="../assets/tutorials/analysis-cantilever/short.png"><img alt="短くした梁のUz" width="610" src="../assets/tutorials/analysis-cantilever/short.png"></a> | <a href="../assets/tutorials/analysis-cantilever/short-readout.png"><img alt="長さ100の先端中央" width="315" src="../assets/tutorials/analysis-cantilever/short-readout.png"></a> |

### 4　基準に戻り、高さだけを 20 mm にする

1. **File** をクリックします。
2. **Open** をクリックします。
3. 元の `Cantilever Bending.watSim` を選びます。
4. **Open** をクリックします。
5. **File** をクリックします。
6. **Save As…** をクリックします。
7. 部品の名前を `Tall.watPart` にします。
8. **Save** をクリックします。
9. 解析の名前を `Tall.watSim` にします。
10. **Save** をクリックします。
11. **Start** を開きます。
12. **Part Design** をクリックします。
13. `Pad.1` をダブルクリックします。
14. **Length** に `20` mm を入力します。
15. **Preview** をクリックし、長さが 200 mm のまま断面が正方形になったことを確認します。
16. **OK** をクリックします。
17. **Start** を開きます。
18. **Simulation** をクリックします。
19. **Setup** で両端を確認します。今度の端面は **400 mm²** です。
20. **Compute** をクリックします。
21. `Beam · 100 N` だけにチェックを付けます。
22. **Mesh and Run** をクリックします。
23. 計算後、100 N のケースの `Probe.1` をダブルクリックします。
24. **Point [mm]** を `200, 10, 10` にします。高さが倍なので中央の Z 座標も倍です。
25. 約 **−0.09754 mm** と読めたら **OK** をクリックします。
26. `Path.1` をダブルクリックします。
27. **Start** を `0, 10, 10` にします。
28. **End** を `200, 10, 10` にします。
29. **OK** をクリックします。
30. ⌘S で保存します。

| 押し出し高さ | 高さ 20 mm の変形 | 測定位置 |
|---|---|---|
| <a href="../assets/tutorials/analysis-cantilever/thick-edit.png"><img alt="PadのLengthを20に設定" width="260" src="../assets/tutorials/analysis-cantilever/thick-edit.png"></a> | <a href="../assets/tutorials/analysis-cantilever/thick.png"><img alt="高さを倍にした梁のUz" width="480" src="../assets/tutorials/analysis-cantilever/thick.png"></a> | <a href="../assets/tutorials/analysis-cantilever/thick-readout.png"><img alt="端面中央のZ座標は10" width="275" src="../assets/tutorials/analysis-cantilever/thick-readout.png"></a> |

### 数値を比べる

| 条件 | 先端中央の Uz 実測 (mm) | 梁理論 (mm) | 固定端の Z 反力 (N) |
|---|---:|---:|---:|
| 基準 100 N | −0.775671 | −0.780488 | +100 |
| 荷重 50 N | −0.387836 | −0.390244 | +50 |
| 長さ 100 mm、100 N | −0.096734 | −0.097561 | +100 |
| 高さ 20 mm、100 N | −0.097537 | −0.097561 | +100 |

長さ L は式の分子に 3 乗で、高さ h は分母に 3 乗で入ります。どちらの形状変更も理論上は元の **1/8** です。上の数値は WATCAD の一時コピーを使って **Mesh and Run** で求めた例です。要素分割の違いで末尾の桁は変わります。

## メッシュを細かくするとどうなるか

さらに調べる場合は元の 200 × 20 × 10 mm の梁を使います。形状や荷重はそのままにして、要素サイズだけを変えます。

1. `Cantilever Bending.watSim` を開き直します。
2. `Beam · 100 N` を右クリックします。
3. **Duplicate** をクリックします。
4. 増えたケースを右クリックします。
5. **Rename…** をクリックします。
6. 名前を `Beam · 10 mm mesh` にします。
7. **OK** をクリックします。
8. 今作ったケース配下の **Mesh** の行をダブルクリックします。
9. **Global** の **Element Size** を `10` にします。
10. 共有先の選択欄で **Duplicate for Beam · 10 mm mesh only** を選びます。
11. **OK** をクリックします。元のケースは `Mesh.1` のままです。
12. **Compute** をクリックします。
13. 新しいケースだけにチェックを付けます。
14. **Mesh and Run** をクリックします。
15. そのケースの **Results** で **Probe** をクリックします。
16. **Quantity** を **Displacement Z [mm]** にします。
17. **Point [mm]** に `200, 10, 5` を入力します。
18. 値を記録して **Cancel** をクリックします。
19. 手順 2～18 を元の `Beam · 100 N` からもう一度行います。新しい名前は `Beam · 2.5 mm mesh`、サイズは `2.5`、複製先はそのケースだけにします。

| 要素サイズ | 自由度 | 先端中央 Uz (mm) | 実画面 |
|---|---:|---:|---|
| 10 mm | 2,931 | −0.771632 | [変形図](../assets/tutorials/analysis-cantilever/coarse.png) · [測定値](../assets/tutorials/analysis-cantilever/coarse-readout.png) |
| 5 mm | 12,504 | −0.775671 | [変形図](../assets/tutorials/analysis-cantilever/beam.png) · [測定値](../assets/tutorials/analysis-cantilever/beam-readout.png) |
| 2.5 mm | 64,932 | −0.776488 | [変形図](../assets/tutorials/analysis-cantilever/fine.png) · [測定値](../assets/tutorials/analysis-cantilever/fine-readout.png) |

10 → 5 mm では約 0.00404 mm、5 → 2.5 mm では約 0.00082 mm の変化です。細分化で先端変位の変化が小さくなっても、固定端の最大応力については別に調べる必要があります。

## 困ったとき

| 症状 | 確認する場所 |
|---|---|
| 右端が上がる | 荷重 Z の負号と右上の Z 軸を確認します。 |
| 同じ色に見える | **Compare** で A と B が違うケースか確認します。個別表示では凡例の範囲が変わります。 |
| 部品だけが開く | **File > Open** で `.watSim` を選びます。 |
| 計算後に値が変わらない | 使うケースに下線があり、その行が **Up to date** であるか確かめます。 |
| 変形は見えるのに値が正 | **Displacement** は変位の大きさです。**Uz** または **Displacement Z** を選びます。 |

<details>
<summary>練習　高さを 10 mm のまま、幅だけを 40 mm にしたらどうなる？</summary>

I は幅 b に比例するので、100 N に対する理論たわみは元の半分、約 0.39024 mm です。比較用の組で `Sketch.1` の 20 を 40 に変更します。**Probe** の位置は `200, 20, 5` です。端面の面積が倍になっても、入力する分布力の合計は −100 N のままです。

</details>

---

[← P03 梁の作図](part-cantilever-beam.md) · [S02 円孔板の引張 →](analysis-kirsch.md) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md) · [WATCADの導入](../../README.md#初回ビルド)
