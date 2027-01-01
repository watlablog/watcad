[WATCAD の導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [運動学の操作マニュアル](../manual/kinematics.md)

# S05　クランクを回してピストンの往復を調べる

**中級｜Simulation · Slider Crank**　クランクが一定の速さで回っていても、ピストンは 1 回転の間に 2 回止まります。止まった瞬間、加速度も 0 になるでしょうか。再生を一時停止し、ピストンが折り返す前後の値を 1 コマずつ読みます。

> [!IMPORTANT]
> 機構解析は [開発版](../development/build.md) の機能です。公開版 0.1.0 には含まれません。この章から始められます。回転軸を 1 本だけ設定してみたい方は [S04 斜め軸ファン](simulation-inclined-fan.md) から始めてください。

| 段階 | 開くもの | 確かめること |
|---|---|---|
| 計算済みの完成例 | **Help → Samples → Simulation → Slider Crank** | 毎分 60 回転でピストンが動く距離 |
| 速度を変えた比較例 | この章で保存する `CrankStudy.watSim` | 毎分 30 回転にすると、折り返しの加速度がどう変わるか |
| 自分で解析を設定する練習 | 同じフォルダの `CrankStudy.watProduct` | 3 つの回転ジョイントと 1 つの直動ジョイントを作り、駆動を 1 つだけ与える方法 |

[![スライダークランクの初期姿勢。固定軸 O とクランクピン B の間が 50 mm、ピン B とピストン側のピン C の間が 200 mm](../assets/tutorials/kinematics/slider-crank.png)](../assets/tutorials/kinematics/slider-crank.png)

図の **O** は固定軸です。オレンジ色のクランク **OB** が回ると、銀色の連接棒 **BC** が青緑色のピストンを押したり引いたりします。**C** はピストンに付いたピンの中心です。これから読むピストンの X 位置は、O を原点にした C の位置です。

[再生](#ピストンの折り返しを見つける) · [ストローク](#ストロークを確かめる) · [速度の比較](#回転を遅くして同じ位置で比べる) · [保存](#比較した結果を保存して開き直す) · [組立からの設定](#組立から機構を作る) · [診断と計算](#駆動条件を決めて計算する) · [困ったとき](#うまくいかないとき)

## ピストンの折り返しを見つける

### 1　白紙から計算済みの例を開く

1. [開発版の WATCAD を起動](../development/build.md#cadワークベンチを開く)し、**Help → Samples** を開きます。**Simulation** までスクロールし、**Slider Crank** の画像をクリックします。同梱の原本を保ったまま、未保存のコピーが開きます。
2. ツリーに **Mechanism.1** と **Kinematics.1 · Up to date** があることを確認します。**Mechanism.1** には部品のつなぎ方、**Kinematics.1** にはこの機構を動かす条件と計算結果が入っています。
3. **Kinematics.1** の下の <img src="../assets/tutorials/kinematics/results.png" width="24" alt="Results · Up to date"> **Results · Up to date** をダブルクリックします。右下に再生パネルが開き、**0 s · 1 / 101** と表示されます。始点と終点を含む 101 コマの最初です。

<a href="../assets/tutorials/kinematics/crank-tree.png"><img src="../assets/tutorials/kinematics/crank-tree.png" alt="Slider Crank のツリー。Mechanism.1 に 4 つのジョイント、Kinematics.1 に駆動と計算結果がある" width="365"></a>

ケースを選び、右側の <img src="../assets/tutorials/kinematics/playback.png" width="24" alt="Playback"> **Playback…** からも再生パネルを開けます。

### 2　回転と往復を見分ける

1. 再生パネル上部の一覧で **Body · Piston.1** を選びます。表と一覧が見えないときは **Values** を押します。
2. 下段の再生倍率を **0.25×** にして **Repeat** をオンにし、**Play** を押します。1 秒分の動きを 4 秒かけて繰り返します。
3. 図の B と C を目で追います。B は O の周りに円を描き、C はガイドの溝に沿って往復します。クランクが 1 回転する間にピストンが 1 往復することを確認します。
4. **Pause** を押します。再生パネルを開いたまま、時刻の右にあるスライダーで **0.25 s · 26 / 101** に合わせます。近くまで動かし、**◀** と **▶** で 0.01 秒ずつ調整できます。

> [!TIP]
> **Pause** はその姿勢で値を読むための一時停止です。**Stop** は再生を閉じ、組立を初期姿勢に戻します。以降の時刻や対象の切り替えには右下のパネルを使います。ツリーで別の行を選ぶと再生が閉じます。

### 3　速度の符号が変わる瞬間を探す

1. 表の **X** 列を上から読みます。**Position (mm)** は位置、**Δ position (mm)** は開始位置からの変位、**Velocity (m/s)** は速度、**Accel. (m/s²)** は加速度です。0.25 秒では位置が **150 mm**、速度がほぼ **0** です。
2. **◀** で 0.24 秒に戻り、X 速度が負であることを確認します。ピストンは O に近づいています。
3. **▶** を 2 回押します。0.26 秒では X 速度が正に変わり、ピストンが O から離れ始めます。ちょうど折り返す 0.25 秒に **X 加速度が正** だったことと対応します。
4. **0.75 s · 76 / 101** に合わせ、同様に前後 1 コマを比べます。今度は X 速度が正から負に変わり、折り返す瞬間の X 加速度は負です。

| 0.25 秒で折り返す | 0.75 秒で再び折り返す |
|---|---|
| <a href="../assets/tutorials/kinematics/crank-left.png"><img src="../assets/tutorials/kinematics/crank-left.png" alt="X 位置は 150 mm、速度はほぼ 0、加速度は正" width="410"></a> | <a href="../assets/tutorials/kinematics/crank-right.png"><img src="../assets/tutorials/kinematics/crank-right.png" alt="X 位置は 250 mm、速度はほぼ 0、加速度は負" width="410"></a> |

| 時刻 | コマ | X 位置（mm） | X 速度（m/s） | X 加速度（m/s²） |
|---|---|---:|---:|---:|
| 0 s | 1 / 101 | 193.649 | −0.3142 | +0.5097 |
| 0.25 s | 26 / 101 | 150 | 0 | +1.4804 |
| 0.5 s | 51 / 101 | 193.649 | +0.3142 | +0.5097 |
| 0.75 s | 76 / 101 | 250 | 0 | −2.4674 |
| 1 s | 101 / 101 | 193.649 | −0.3142 | +0.5097 |

**2 つの折り返し位置を死点と呼びます。** ピストンの速度は一瞬 0 になり、加速度は次に進む方向を向きます。数値計算では 0 の欄にごく小さい値が残ることがあります。セルにポインターを合わせると、さらに細かい桁を確認できます。

**もう一つの観察**　0 秒と 0.5 秒に合わせると、C は同じ位置にあります。速度の符号と、B がガイドの中心線のどちら側にあるかを見比べてください。ピストンの位置だけでは、クランクが今どちらの姿勢にあるかを決められません。

下図は完成例の 101 コマから作った教材用グラフです。2 本の破線に沿って上から下へたどると、位置が最小・最大になる瞬間に速度が 0 を通り、加速度がそれぞれ違う向きを向くことを確認できます。

<a href="../assets/tutorials/kinematics/crank-history.png"><img src="../assets/tutorials/kinematics/crank-history.png" alt="ピストンの X 位置・速度・加速度の時間変化。2 つの死点の加速度は +1.4804 と −2.4674 m/s²" width="840"></a>

## ストロークを確かめる

### 1　部品とジョイントの両方で読む

ピストンの端から端までの移動量を **ストローク** と呼びます。表の最大位置から最小位置を引くと、**250 − 150 = 100 mm** です。往復で通る道のりはこの 2 倍です。

1. 再生パネルで **Body · Piston.1** を選び、0.25 秒と 0.75 秒の **Δ position (mm)** の X 値をメモします。
2. 一覧を **Joint · Slide** に切り替えます。ピストンの動く方向に付けたジョイントの座標軸が表示されます。
3. 同じ 2 時刻で **Z (m)** 行の **Δq** を読みます。直動ジョイントは局所 Z 軸に沿って動きます。この軸を組立全体の +X 方向へ向けたので、単位をそろえると同じ変位になります。

| 時刻 | Body · Piston.1 の X 変位（mm） | Joint · Slide の Δq（m） |
|---|---:|---:|
| 0.25 s | −43.649 | −0.043649 |
| 0.75 s | +56.351 | +0.056351 |
| 2 点の差 | 100.000 | 0.100000 |

<a href="../assets/tutorials/kinematics/crank-travel.png"><img src="../assets/tutorials/kinematics/crank-travel.png" alt="0.25 秒で Joint · Slide の Z 変位は −0.0436492 m。ピストンの X 変位 −43.6492 mm と一致" width="480"></a>

### 2　部品の寸法から計算する

1. 再生パネルを **Joint · Spin** に切り替え、0 秒に戻します。初期姿勢では、長さ 50 mm のクランク OB は世界座標の +Y 向きで、連接棒 BC は 200 mm です。三角形 OBC は O が直角なので、開始位置は次の値になります。

   $$OC=\sqrt{200^2-50^2}\approx193.649\ \mathrm{mm}$$

2. **0.25 s** に合わせます。**Rz (rad)** 行の **Δq** は約 **1.5708 rad** です。開始から 90° 回り、B が O の左側に来ます。B、O、C が一直線に並び、OC は **200 − 50 = 150 mm** です。
3. **0.75 s** では **Δq** が約 **4.7124 rad** です。開始から 270° 回り、O、B、C の順に並びます。OC は **200 + 50 = 250 mm** です。

**0.25 秒後、X = 150 mm**　真上から見た姿勢です。クランクの先端が固定軸の左側に来ます。

<a href="../assets/tutorials/kinematics/crank-pose-left.png"><img src="../assets/tutorials/kinematics/crank-pose-left.png" alt="左の死点。連接棒がクランクと重なり、青緑色のピストンが固定軸に最も近づく" width="735"></a>

**0.75 秒後、X = 250 mm**　ガイドの同じ位置を基準にして、ピストンがどこまで移ったか見比べます。

<a href="../assets/tutorials/kinematics/crank-pose-right.png"><img src="../assets/tutorials/kinematics/crank-pose-right.png" alt="右の死点。クランクと連接棒が右に伸び、ピストンが固定軸から最も離れる" width="735"></a>

4. **Stop** を押します。ツリーで **Kinematics.1** を選び、<img src="../assets/tutorials/kinematics/results.png" width="24" alt="Calculation Summary"> **Insert → Mechanism Analysis → Calculation Summary** を開きます。`101 samples` と、**Piston.1** 行の **Δr (mm)** が約 **56.351** であることを確認して **Close** を押します。

**なぜ 100 mm と 56.351 mm の両方が出る？**　**Δr** は開始位置からの変位の大きさの最大値です。開始位置 193.649 mm はストロークの中点 200 mm より O に近いため、遠い側の死点までの **250 − 193.649 = 56.351 mm** が表示されます。

<a href="../assets/tutorials/kinematics/crank-summary.png"><img src="../assets/tutorials/kinematics/crank-summary.png" alt="Calculation Summary の Piston.1 行。開始位置からの最大変位は約 56.351 mm" width="695"></a>

## 回転を遅くして同じ位置で比べる

再生倍率を変えると画面の動きだけが変わります。今度は回転数そのものを半分にして計算し、同じ 1 回転の中で速度と加速度がどう変わるかを調べます。

### 1　元の結果を残して駆動を変える

1. ツリーで **Kinematics.1** を右クリックし、**Duplicate** を選びます。**Kinematics.2 · Ready** が追加されます。複製直後は計算結果がまだありません。
2. 2 ケースの **Mechanism Reference** がどちらも **Mechanism.1** を指すことを確認します。同じ部品とジョイントを共有し、回転数と計算時間はケースごとに指定できます。
3. **Kinematics.2 → Drives → Drive.1 · Spin** をダブルクリックし、**Joint** が **Spin · Revolute**、**Angular velocity** が **rpm** であることを確認します。
4. **Rz** の値を `60` から `30` に変更し、**OK** を押します。**Rz** は回転ジョイントの局所 Z 軸まわりの回転です。

<a href="../assets/tutorials/kinematics/crank-half.png"><img src="../assets/tutorials/kinematics/crank-half.png" alt="Drive.1 で Spin の Rz に 30 rpm を指定" width="365"></a>

### 2　1 回転分の時間を設定して実行する

1. **Kinematics.2** の **Calculation Settings** をダブルクリックします。30 rpm は 1 秒間に半回転です。**Start (s)** は `0`、**End (s)** は `2` にします。
2. **Output interval (s)** は `0.01`、**Max. internal step (s)** は `0.005` のまま **OK** を押します。

| 終了時刻を 2 秒に変更 | 計算前のツリーで 2 ケースの時間を確認 |
|---|---|
| <a href="../assets/tutorials/kinematics/crank-time.png"><img src="../assets/tutorials/kinematics/crank-time.png" alt="終了時刻を 2 秒に変更した Calculation Settings" width="360"></a> | <a href="../assets/tutorials/kinematics/crank-compare.png"><img src="../assets/tutorials/kinematics/crank-compare.png" alt="Kinematics.2 と Kinematics.1 の機構参照を確認する" width="360"></a> |

3. **Kinematics.2** を選び、<img src="../assets/tutorials/kinematics/compute.png" width="24" alt="Insert → Mechanism Analysis → Run Kinematics"> **Insert → Mechanism Analysis → Run Kinematics** を押します。ケースの表示が **Up to date** に変わるまで待ちます。
4. **Kinematics.2** の **Results** をダブルクリックします。最初のコマは **0 s · 1 / 201** です。**Body · Piston.1** を選びます。

### 3　同じ回転角で比較する

1. **0.5 s · 51 / 201** に合わせます。X 位置が 150 mm になり、最初のケースの 0.25 秒と同じ姿勢になります。
2. **1.5 s · 151 / 201** に合わせます。X 位置は 250 mm です。2 つの死点での X 加速度を下表と照らし合わせます。
3. 死点では速度がどちらも 0 なので、速度の違いは最初のコマに戻って比べます。0 秒の X 速度が約 **−0.1571 m/s** であることを確認します。

<a href="../assets/tutorials/kinematics/crank-slower.png"><img src="../assets/tutorials/kinematics/crank-slower.png" alt="30 rpm での 0.5 秒後。51 / 201 コマでピストンの X 位置が 150 mm、加速度が約 +0.3701 m/s²" width="480"></a>

| 比較する量 | Kinematics.1 · 60 rpm | Kinematics.2 · 30 rpm |
|---|---:|---:|
| 1 回転の時間 | 1 s | 2 s |
| ストローク | 100 mm | 100 mm |
| 開始時の X 速度 | −0.3142 m/s | −0.1571 m/s |
| X = 150 mm の X 加速度 | +1.4804 m/s² | +0.3701 m/s² |
| X = 250 mm の X 加速度 | −2.4674 m/s² | −0.6169 m/s² |

**設計の観点**　回転数を半分にしても、クランク半径が 50 mm ならストロークは 100 mm のままです。同じ経路を 2 倍の時間でたどると、同じ回転角での速度は半分、加速度は 4 分の 1 になります。往復回数と加速度の両方に条件があるときは、この関係を使って回転数を検討できます。

## 比較した結果を保存して開き直す

1. **Stop** でパネルを閉じ、**File → Save** を選びます。保存先を選び、新しいフォルダ名を `CrankStudy` として保存します。既に同名のフォルダがある場合は別名を使います。
2. 保存が終わったらタブを閉じ、**File → Open** で次の構成の `CrankStudy.watSim` を開きます。

   ```text
   CrankStudy/
   ├── CrankStudy.watSim
   ├── CrankStudy.watProduct
   └── Parts/
       ├── Guide.watPart
       ├── Crank.watPart
       ├── Rod.watPart
       └── Piston.watPart
   ```

3. ツリーで 2 ケースが **Up to date** であることを確認します。各 **Results** を順にダブルクリックし、元のケースが 101 コマ、複製先が 201 コマあることを確認します。ケースを切り替える前に **Stop** を押します。

**ここまでで 2 ケースの比較は完成です。** 次回も比較を続けるには `.watSim` を開きます。別の場所に移すときは、同じフォルダの組立と部品も一緒に移動してください。

## 組立から機構を作る

次は保存した組立を使って、60 rpm の例を自分で作ります。**Assembly Design** で確定した配置が運動の出発点になります。**Simulation** では、どの部品がどの方向へ動けるかをジョイントで定義します。

### 1　動く 3 部品を登録する

1. 解析のタブを閉じ、**File → Open** で今度は `CrankStudy.watProduct` を開きます。**Assembly Design** に組立が表示されます。
2. **Start → Simulation** に切り替えます。ツリーに **Reference Model** があり、先ほどの解析ケースは表示されません。
3. <img src="../assets/tutorials/kinematics/case.png" width="24" alt="Insert → Mechanism Analysis → Kinematics…"> **Insert → Mechanism Analysis → Kinematics…** を選びます。ここからの各コマンドは同じ **Mechanism Analysis** メニューまたは右側のツールバーから開けます。
4. **Mechanism** に **New mechanism** を選び、**Name** は `Mechanism.1` のまま **Clear** を押します。
5. **Crank.1**、**Rod.1**、**Piston.1** にチェックを付けます。**3 of 4 occurrences selected** になったら **OK** を押します。

<a href="../assets/tutorials/kinematics/crank-bodies.png"><img src="../assets/tutorials/kinematics/crank-bodies.png" alt="Crank.1、Rod.1、Piston.1 のみ選択。Guide.1 はチェックを外す" width="380"></a>

**確認**　**Mechanism.1 → Rigid Bodies** に **Ground** と動く 3 部品があります。固定ガイド **Guide.1** は画面に残ります。今回の固定側のジョイントには、位置も向きも変わらない基準 **Ground** を使います。

### 2　回転ジョイントを作る場所を決める

[冒頭の図](../assets/tutorials/kinematics/slider-crank.png) の O、B、C にはピンの周りの回転を許す **Revolute** を使います。円筒面を 1 枚選ぶと、軸の位置と向きが決まります。**Parent body** と **Child body** では、その軸でつなぐ 2 部品を指定します。

| Name | クリックする円筒面 | Parent body | Child body | 軸の世界座標 X, Y（mm） |
|---|---|---|---|---|
| `Spin` | O のオレンジ色のボス外周（直径 36 mm） | Ground | Crank.1 | 0, 0 |
| `Pin B` | B のオレンジ色のピン外周（直径 15 mm） | Crank.1 | Rod.1 | 0, 50 |
| `Pin C` | C の青緑色のピン外周（直径 15 mm） | Rod.1 | Piston.1 | 193.649167310371, 0 |

**面の選び方**　ピンの近くを中ボタンで 1 回クリックして画面中央に移し、ホイールで拡大します。空白を左ドラッグして少し傾け、ピンの平らな上面と銀色の連接棒の間に見える、細い円筒面を狙います。[マウスとトラックパッドの操作](../manual/navigation.md)

### 3　固定軸 O にクランクを取り付ける

1. クランクの根元で、濃いグレーの軸を囲むオレンジ色の段の外周をクリックします。選択表示が **Crank.1 · Cylinder** になることを確認します。
2. <img src="../assets/tutorials/kinematics/joint.png" width="24" alt="Joint…"> **Joint…** を開きます。**Name** を `Spin`、**Type** を **Revolute**、**Definition** を **Selected cylinder · Crank.1** にします。
3. **Parent body** に **Ground**、**Child body** に **Crank.1** を指定します。
4. **World origin (mm)** の X と Y がともに 0 付近、**World direction** がほぼ `(0, 0, 1)` であることを確認し、**OK** を押します。ツリーの **Joints** に **Spin · Revolute** が加わります。

| 固定軸 O の円筒面 | Spin の設定 |
|---|---|
| <a href="../assets/tutorials/kinematics/crank-spin-face.png"><img src="../assets/tutorials/kinematics/crank-spin-face.png" alt="固定軸周辺の拡大図。オレンジ色のボスの外周を黄色で表示" width="380"></a> | <a href="../assets/tutorials/kinematics/crank-spin.png"><img src="../assets/tutorials/kinematics/crank-spin.png" alt="Ground と Crank.1 をつなぐ Revolute の設定" width="395"></a> |

> [!TIP]
> 縁や平面を拾うときは **Esc** で選択を解除し、狙った場所を右クリックします。**Other Selection…** に **Crank.1 · Face · Cylinder** が出たら選びます。候補になければ、もう少し横から見てください。

### 4　連接棒の両端 B、C をつなぐ

1. B の六角穴があるオレンジ色のピンの外周をクリックします。**Crank.1 · Cylinder** の表示を確認して **Joint…** を開きます。
2. **Name** を `Pin B`、**Type** を **Revolute** にします。**Definition** は **Selected cylinder · Crank.1** です。**World origin (mm)** の Y が **50** なら B を選べています。
3. **Child body** を **Rod.1**、**Parent body** を **Crank.1** にして **OK** を押します。O では子だったクランクが、B では連接棒の親になります。
4. C の青緑色のピンの外周をクリックします。選択表示が **Piston.1 · Cylinder** になったら **Joint…** を開きます。
5. **Name** を `Pin C`、**Type** を **Revolute**、**Definition** を **Selected cylinder · Piston.1** にします。**World origin (mm)** の X が約 **193.649** であることを確認します。
6. **Parent body** に **Rod.1**、**Child body** に **Piston.1** を指定して **OK** を押します。**Joints** に 3 本の回転ジョイントが並びます。

拡大図の黄色い帯が選ぶ円筒面です。選択したピンの位置と、右側の **World origin (mm)** の X・Y を照合します。`e-15` と付く小さな値は、この例では 0 と読めます。

| ピンの外周側面 | 親子の指定と軸の位置 |
|---|---|
| <a href="../assets/tutorials/kinematics/crank-pin-b-face.png"><img src="../assets/tutorials/kinematics/crank-pin-b-face.png" alt="B でオレンジ色のピンの外周側面を選ぶ" width="380"></a> | <a href="../assets/tutorials/kinematics/crank-pin-b.png"><img src="../assets/tutorials/kinematics/crank-pin-b.png" alt="Pin B は Crank.1 から Rod.1。軸の Y は 50 mm" width="395"></a> |
| <a href="../assets/tutorials/kinematics/crank-pin-c-face.png"><img src="../assets/tutorials/kinematics/crank-pin-c-face.png" alt="C で青緑色のピンの外周側面を選ぶ" width="380"></a> | <a href="../assets/tutorials/kinematics/crank-pin-c.png"><img src="../assets/tutorials/kinematics/crank-pin-c.png" alt="Pin C は Rod.1 から Piston.1。軸の X は約 193.649 mm" width="395"></a> |

**円筒面を選べないとき**　**Esc** で選択を解除し、**Joint… → Definition → World frame** に切り替えます。上の表の X、Y を **Origin (mm)** に入れ、Z を `0`、**Z direction** を `0, 0, 1` にします。回転軸上のどの高さに原点を置いても同じ運動になります。直接入力した軸は、後から部品の寸法を変更しても面に追従しません。

### 5　ピストンを直線に沿って動かす

ここまでで **Ground → クランク → 連接棒 → ピストン** がつながりました。最後にピストンを **Ground** にもつなぎ、ガイドに沿った移動だけを許します。こうして一周するつながりを **閉ループ** と呼びます。

1. **Joint…** を開き、**Name** を `Slide`、**Type** を **Prismatic**（直動）、**Definition** を **World frame** にします。
2. **Parent body** に **Ground**、**Child body** に **Piston.1** を選びます。
3. **Origin (mm)** と **Z direction** を下表に合わせます。**Set X direction** はオフのままにします。

   | 行 | X | Y | Z |
   |---|---:|---:|---:|
   | Origin (mm) | 0 | 0 | 0 |
   | Z direction | 1 | 0 | 0 |

4. **OK** を押し、**Joints** に **Slide · Prismatic** が加わったことを確認します。

<a href="../assets/tutorials/kinematics/crank-slide.png"><img src="../assets/tutorials/kinematics/crank-slide.png" alt="Slide の World frame。Z direction に左から 1、0、0 を指定" width="410"></a>

**なぜ Z direction の X に 1 を入れる？**　直動ジョイントが動くのは局所 Z 軸の方向です。その向きを世界座標の X、Y、Z 成分で指定します。`1, 0, 0` を入れると、最初に **Joint · Slide** で読んだ変位の正方向が、ガイドに沿う +X になります。

## 駆動条件を決めて計算する

### 1　駆動を入れる前後の自由度を比べる

1. **Kinematics.1** を選んで <img src="../assets/tutorials/kinematics/diagnose.png" width="24" alt="Check Mechanism"> **Check Mechanism** を押します。ここではまだ駆動を指定していません。**Under-driven** と表示され、**Mechanism DOF 1**、**Remaining DOF 1** であれば、自由に動ける成分が 1 つ残っています。診断を閉じます。
2. <img src="../assets/tutorials/kinematics/drive.png" width="24" alt="Drive…"> **Drive…** を開きます。**Name** は `Drive.1`、**Joint** は **Spin · Revolute** にします。
3. **Enable this drive** と **Rz** にチェックが付いていることを確認します。**Angular velocity** を **rpm**、**Rz** を `60` にして **OK** を押します。ツリーの **Kinematics.1 → Drives** に **Drive.1 · Spin** が加わります。
4. もう一度 **Check Mechanism** を押します。今度は **Ready**、**Mechanism DOF 1**、**Remaining DOF 0** です。診断を閉じます。

<a href="../assets/tutorials/kinematics/crank-drive.png"><img src="../assets/tutorials/kinematics/crank-drive.png" alt="Spin の Rz を有効にして 60 rpm を設定" width="365"></a>

| 駆動を指定する前 | Spin に 60 rpm を指定した後 |
|---|---|
| <a href="../assets/tutorials/kinematics/crank-before.png"><img src="../assets/tutorials/kinematics/crank-before.png" alt="Under-driven で Remaining DOF は 1" width="407"></a> | <a href="../assets/tutorials/kinematics/crank-check.png"><img src="../assets/tutorials/kinematics/crank-check.png" alt="Ready で Remaining DOF は 0" width="407"></a> |

**なぜ駆動は 1 つだけ？**　4 つのジョイントで、クランクの角度に応じてピストンの位置が決まります。**Spin** に回転速度を与えると、ピストンの速度も計算で決まります。**Slide** に一定速度を追加すると、折り返しで速度が変わる運動と両立しません。

> [!NOTE]
> この例では 3 本の回転軸が平行で、直動案内も同じ平面内の動きを保ちます。複数のジョイントが同じ向きの動きを制限するため、診断に **Redundant Constraint** が出ます。上の接続先と軸を確認し、駆動後が **Ready** で残りの自由度が 0 なら、この例はそのまま計算できます。

### 2　計算する時間と記録する間隔を決める

1. <img src="../assets/tutorials/kinematics/settings.png" width="24" alt="Calculation Settings…"> **Calculation Settings…** を開き、次の値を入れます。

   | 入力欄 | 値（秒） | 意味 |
   |---|---:|---|
   | Start (s) | 0 | 組立の初期姿勢から開始 |
   | End (s) | 1 | 60 rpm で 1 回転するまで |
   | Output interval (s) | 0.01 | 1 コマごとに記録する時間間隔 |
   | Max. internal step (s) | 0.005 | 記録する時刻の間で計算を進める時間幅の上限 |

2. **OK** を押し、**Kinematics.1** を選んで **Run Kinematics** を押します。**Running** が **Up to date** に変わるまで待ちます。
3. **Results** をダブルクリックし、**Body · Piston.1** を選びます。0.25 秒で 150 mm、0.75 秒で 250 mm、1 秒で約 193.649 mm に戻れば、[完成例の動き](#ピストンの折り返しを見つける)を再現できています。
4. **Stop** を押して **File → Save** を選びます。保存先の候補が `CrankStudy.watSim` なら、必ず名前を **`CrankPractice.watSim`** に変えて組立と同じフォルダに保存します。最初の `CrankStudy.watSim` は比較用に残します。

**確認**　タブを閉じ、**File → Open** で `CrankPractice.watSim` を開くと、自分で作った 1 ケースを再生できます。比較用と練習用の 2 ファイルは同じ組立と部品を参照します。形状も変えて試すときは、[組立と部品をまとめて複製](../manual/files.md#参照先を切り替えるフォルダごと複製する) しておきます。

## 練習　1 秒間の計算で両方の死点を見られるか

30 rpm のケースで **End (s)** を 1 にすると、最後のコマではピストンはどこにあるでしょうか。右の死点まで見るには最低何秒必要でしょうか。

<details>
<summary>答えと確かめ方</summary>

30 rpm では 1 秒で半回転します。ピストンは左の死点を通り、開始時と同じ X = 193.649 mm 付近まで戻ります。このときの X 速度は正です。右の死点の X = 250 mm に着くのは 4 分の 3 回転した **1.5 秒後** です。

`CrankStudy.watSim` の **Kinematics.2** を開き、**Body · Piston.1** の **101 / 201** と **151 / 201** を順に表示して確かめます。保存した 2 秒間の結果を使えば、条件を変えずに比較できます。

</details>

## うまくいかないとき

| 画面の状態 | 確認すること |
|---|---|
| **Selected cylinder** を選べない | ダイアログを閉じ、先に 3D 画面で円筒面を選びます。選択表示の部品が **Rigid Bodies** にあるか確認します。 |
| ピストンがガイドの方向に動かない | **Slide** の局所 Z 軸が世界座標の +X に向くかを確認します。作り直す場合は **World frame** で **Z direction** を `1, 0, 0` にします。 |
| 駆動を入れても **Under-driven** | **Joints** の 4 行と親子の組を確認します。**Drive.1 · Spin** に **Disabled** が付いていたら、ダブルクリックして **Enable this drive** をオンにします。 |
| **Ready** でも **Results** がない | ケース名の横の **Ready** はまだ結果がない状態です。**Check Mechanism** で初期姿勢を診断し、**Run Kinematics** で計算します。 |
| **Update Required** と表示される | 条件変更前の結果が残っています。対象ケースを選び、**Run Kinematics** で計算し直します。 |
| 30 rpm で X = 250 mm の死点に届かない | **Calculation Settings** の **End (s)** が `2` か確認します。1 秒で終えるとクランクは半回転で止まります。**Repeat** をオンにしても、計算した時間範囲は変わりません。 |

[前へ　S04 斜め軸ファン](simulation-inclined-fan.md) · [機構の設定と再計算](../manual/kinematics.md#機構の設定と再計算) · [チュートリアル一覧](README.md) · [WATCAD の導入](../../README.md#インストール)
