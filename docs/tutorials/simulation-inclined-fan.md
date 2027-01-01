[WATCAD の導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [運動学の操作マニュアル](../manual/kinematics.md)

# S04　斜めの軸でファンを回し、羽根上の点の速さを調べる

**初級｜Simulation · Inclined Fan**　最初と最後のコマを見比べると、7 枚の羽根は同じ向きを向いています。この 1 秒間に羽根車は何回転したのでしょうか。回転角を読み、羽根上の 1 点を追いかけます。次に、回転数を半分にすると速さと加速度がそれぞれ何倍になるかを確かめます。

> [!IMPORTANT]
> 機構解析とこの作例は[開発版](../development/build.md)で使えます。公開版 0.1.0 には含まれません。

[![斜め軸ファンの完成例。フレーム中央の羽根車が Spin の軸まわりに回転し、評価点 Tip が羽根と一緒に移動する](../assets/tutorials/kinematics/inclined-fan.png)](../assets/tutorials/kinematics/inclined-fan.png)

| 段階 | 開くもの | ここまでできれば完了 |
|---|---|---|
| 動きを読む | **Help → Samples → Simulation → Inclined Fan** | 回転の向きと回転量を数値で説明できる |
| 2 条件を比べる | 同じタブでケースを複製 | −120 rpm と −60 rpm を `FanStudy.watSim` に保存できる |
| 自分で設定する | 保存した `FanStudy.watProduct` | 組立上で軸と評価点を選び、完成例と同じ運動を計算できる |

[準備](#白紙から始める) · [再生](#回転数を読み取る) · [評価点](#羽根車に乗る点の速さを調べる) · [条件の比較](#回転数を半分にする) · [保存](#保存して開き直す) · [組立からの設定](#組立から機構を作る) · [困ったとき](#困ったとき)

## 白紙から始める

1. [開発版の WATCAD を起動](../development/build.md#cadワークベンチを開く)します。白紙とロゴが表示されたら、**Help → Samples** を開きます。
2. **Simulation** までスクロールし、**Inclined Fan** をクリックします。計算済みの組立が独立したコピーとして開きます。ここで使うファンは、軸が斜めになるように組立全体を傾けてあります。
3. 左のツリーで **Mechanism.1** と **Kinematics.1** を見つけます。**Kinematics.1** の末尾に **Up to date** と出ていれば、すぐに結果を再生できます。

<a href="../assets/tutorials/kinematics/fan-tree.png"><img src="../assets/tutorials/kinematics/fan-tree.png" alt="Inclined Fan のツリー。Mechanism.1 に回転ジョイント Spin、Kinematics.1 に Drive.1 と Results が並ぶ" width="365"></a>

| ツリーの行 | この作例で確認できること |
|---|---|
| **Reference Model** | 元の組立。ブラケット、フレーム、羽根車、ねじ 4 本の計 7 配置 |
| **Mechanism.1 → Rigid Bodies** | 解析に使う固定台 **Ground** と羽根車 **Impeller.1** |
| **Mechanism.1 → Joints** | 固定台に取り付けた、回転だけを許すジョイント **Spin · Revolute** |
| **Kinematics.1** | 駆動条件 **Drives**、時間の設定 **Calculation Settings**、計算結果 **Results** |

**今回調べるのは運動です。** 羽根車は変形しない剛体として扱い、回転速度を与えて各点の位置・速度・加速度を求めます。回転に必要なモータートルクや、羽根が起こす風の量はこの計算の対象外です。

> [!TIP]
> **部品から作りたいとき**は、[P06 ブラケット](part-fan-bracket.md)、[P07 フレーム](part-fan-frame.md)、[P08 羽根車](part-impeller.md)、[P09 ねじ](part-socket-screw.md) と [A02 冷却ファンの組立](product-cooling-fan.md) を使えます。A02 で作る組立と **Products → Cooling Fan Unit** は、どちらもこの作例とは軸の向きが異なります。以下の X・Y・Z の値を照合するには **Simulation → Inclined Fan** を使います。

## 回転数を読み取る

### 1　ゆっくり再生する

1. **Kinematics.1** の下にある <img src="../assets/tutorials/kinematics/results.png" width="24" alt="Results · Up to date"> **Results · Up to date** をダブルクリックします。右下に再生パネルが現れ、最初の **0 s · 1 / 101** で止まっています。
2. **Stop** の隣にある再生倍率を **1×** から **0.25×** に変え、**Play** を押します。解析上の 1 秒間を、約 4 秒かけて見ることができます。
3. ブラケットとねじが静止したまま、中央の羽根車だけが回ることを確かめます。もう一度見るには最後のコマで **Play** を押します。連続して見るときは **Repeat** をオンにします。
4. 途中で **Pause** を押し、時間のスライダーを左端に戻します。**◀** と **▶** で 0.01 秒ずつ移動できます。数値表が隠れている場合は **Values** を押します。

**Pause** はそのコマで一時停止します。**Stop** を押すとパネルが閉じ、組立の初期姿勢に戻ります。次はパネルを開いたまま数値を読みます。

ケースを選び、右側の <img src="../assets/tutorials/kinematics/playback.png" width="24" alt="Playback"> **Playback…** からも再生パネルを開けます。

### 2　同じ姿勢に戻ったときの角度を読む

1. 再生パネルの一番上の一覧で **Joint · Spin** を選びます。表に回転角の **Rz (rad)** 行が表示されます。
2. スライダーを **0.25 s · 26 / 101** に合わせます。**Δq** は開始時点からの角度の変化です。約 −3.14 rad なので、ここで半回転しています。
3. 同じ行の **v (/s)** は角速度です。約 −12.57 rad/s になっていることを確認します。隣の **a (/s²)** は角加速度で、等速回転のためほぼ 0 です。
4. **0.5 s** と **1 s** でも **Δq** を読み、下表と照らし合わせます。セルにポインターを合わせると、表示より多くの桁を確認できます。

<a href="../assets/tutorials/kinematics/fan-angle.png"><img src="../assets/tutorials/kinematics/fan-angle.png" alt="最終コマの Joint · Spin。Rz の変化量は −12.5664 rad、角速度は −12.5664 rad/s" width="480"></a>

| 時刻 | コマ | 初期位置からの角度 Δq（rad） | 回転量（回） |
|---|---|---:|---:|
| 0 s | 1 / 101 | 0 | 0 |
| 0.25 s | 26 / 101 | −3.14159 | −0.5 |
| 0.5 s | 51 / 101 | −6.28319 | −1 |
| 1 s | 101 / 101 | −12.5664 | −2 |

**答えは負の向きに 2 回転です。** 1 回転は $2\pi$ rad なので、最後の **Δq** を $2\pi$ で割ると −2 になります。ジョイントの正の Z 軸側から原点を見ると、負の回転は時計回りです。

7 枚の羽根は等間隔に並んでいるので、どの羽根を見ていたか見失いやすくなります。次は羽根の 1 点に名前を付けた **Marker** を使います。

## 羽根車に乗る点の速さを調べる

### 1　回転軸上の原点を調べる

1. 再生パネルで **Body · Impeller.1** を選び、時刻を **0 s** に戻します。表の列が世界座標の **X・Y・Z** に変わります。
2. **Position (mm)** 行で羽根車の原点が (10, 20, −30) にあることを確認します。少しコマを進めても原点は軸上に留まり、**Velocity (m/s)** は各成分ともほぼ 0 です。
3. **ω (rad/s)** 行を読みます。角速度の X 成分はほぼ 0、Y 成分は約 −7.54、Z 成分は約 −10.05 です。

**回転だけなのに、なぜ Y と Z の両方に値があるのでしょうか。** 回転軸は世界座標で (0, 0.6, 0.8) の方向に傾いています。ジョイントで読んだ角速度 −12.5664 rad/s をこの方向に沿って分けると、表の 3 成分になります。

### 2　半径 30 mm の点を追う

1. 再生パネル上部を **Marker · Tip** に変えます。**Values** をオンにすると、羽根車と一緒に動く評価点の位置に小さな座標軸が表示されます。
2. **0 s** に戻して **Position (mm)** を見ます。Tip の X 座標は 40 mm です。羽根車の原点から X の正方向に 30 mm 離れています。
3. **0.25 s** に進め、羽根車が半回転すると Tip が反対側に移ることを確かめます。どの成分の符号が反転したか、速度と加速度も照合します。

| 0 秒の羽根車の原点 | 同じ時刻の評価点 |
|---|---|
| <a href="../assets/tutorials/kinematics/fan-hub.png"><img src="../assets/tutorials/kinematics/fan-hub.png" alt="Body · Impeller.1。原点の X は 10 mm、速度はほぼ 0" width="410"></a> | <a href="../assets/tutorials/kinematics/fan-tip.png"><img src="../assets/tutorials/kinematics/fan-tip.png" alt="Marker · Tip。X は 40 mm、加速度の X 成分は −4.7374 m/s²" width="410"></a> |

表の `e-17` は 10 の −17 乗を掛けるという意味です。この例で 0 のはずの成分に残るこの程度の値は、計算の丸め誤差として読めます。

| 行 | 0 s の (X, Y, Z) | 0.25 s の (X, Y, Z) |
|---|---|---|
| **Position (mm)** | (40, 20, −30) | (−20, 20, −30) |
| **Velocity (m/s)** | (0, −0.302, 0.226) | (0, 0.302, −0.226) |
| **Accel. (m/s²)** | (−4.737, 0, 0) | (4.737, 0, 0) |

**確認**　0.25 秒で **Δ position (mm)** の X 成分は −60 mm です。これは半回転の前後で測った位置の差です。実際に Tip が通った道のりは、半径 30 mm の半円に沿って約 94.2 mm になります。

### 3　角加速度が 0 でも、羽根には加速度がある

速さは速度の 3 成分から $v=\sqrt{v_x^2+v_y^2+v_z^2}$ で求めます。各成分の符号が反転しても、速さは変わりません。速度の向きが変わり続けるので、Tip には軸へ向かう加速度が生じます。これが**向心加速度**です。

回転数からも同じ値を求められます。rpm は 1 分あたりの回転数です。ここでは大きさを比べるため、回転数の絶対値 120 を使い、半径を 30 mm から 0.030 m に換算します。

| 量 | 式 | −120 rpm での大きさ |
|---|---|---:|
| 角速度 | $\omega = 2\pi \times 120/60$ | 12.5664 rad/s |
| 速さ | $v = 0.030\,\omega$ | 0.3770 m/s |
| 向心加速度 | $a = 0.030\,\omega^2$ | 4.7374 m/s² |

下図は完成例の 101 コマから作った教材用グラフです。破線の 0.5 秒で羽根車はちょうど 1 回転し、速度の各成分も初めの値に戻ります。下段の濃紺の線が Tip の速さです。

<a href="../assets/tutorials/kinematics/fan-history.png"><img src="../assets/tutorials/kinematics/fan-history.png" alt="回転量は毎秒 −2 回転。Tip の速度の X・Y・Z 成分は周期的に変化し、速さは 0.3770 m/s で一定" width="840"></a>

1. スライダーを動かし、加速度がどの時刻でも軸の方を向くことを位置と加速度の符号から確認します。
2. **Stop** を押します。再生パネルが閉じ、Product の確定姿勢に戻ります。

## 回転数を半分にする

**再生倍率**を変えても解析結果は同じです。今度は**駆動条件**を変更して、実際に羽根車がゆっくり回る場合の運動を計算します。

### 1　元のケースを残して複製する

1. **Kinematics.1 · Up to date** を右クリックして **Duplicate** を選びます。新しい **Kinematics.2 · Ready** が選択されます。
2. 両方のケースの **Mechanism Reference** が **Mechanism.1** であることを確認します。回転軸と Tip は共通です。駆動条件と計算時間はケースごとに変更できます。
3. **Kinematics.2 → Drives → Drive.1 · Spin** をダブルクリックします。**Angular velocity** が **rpm** になっていることを確認し、**Rz** を `-120` から `-60` に変更します。
4. **Angular velocity** を **deg/s** に切り替えます。**Rz** が `-360` に換算されれば、負方向に毎秒 1 回転の設定です。**rpm** に戻して **OK** を押します。

| 複製したケースを確認 | −60 rpm を deg/s に換算 |
|---|---|
| <a href="../assets/tutorials/kinematics/fan-compare.png"><img src="../assets/tutorials/kinematics/fan-compare.png" alt="Kinematics.2 が Ready になり、元の Kinematics.1 に結果が残っている" width="360"></a> | <a href="../assets/tutorials/kinematics/fan-half.png"><img src="../assets/tutorials/kinematics/fan-half.png" alt="Drive.1 の Rz は −360 deg/s" width="365"></a> |

> [!NOTE]
> ツリーの **Ready** はまだ結果がない状態です。**Kinematics.2** には計算後に **Results** が追加されます。計算済みのケースを直接編集したときは、以前の結果が残り、**Update Required** と表示されます。

### 2　再計算して同じ回転角で比べる

1. **Kinematics.2** をクリックします。太字で下線が付いたケースが計算対象です。
2. <img src="../assets/tutorials/kinematics/compute.png" width="24" alt="Insert → Mechanism Analysis → Run Kinematics"> **Insert → Mechanism Analysis → Run Kinematics** を選びます。計算が終わると **Kinematics.2** にも **Results · Up to date** が現れます。
3. 新しい **Results** をダブルクリックし、**Joint · Spin** で 1 秒後の **Δq** を確認します。約 −6.28319 rad、つまり −1 回転です。
4. **Marker · Tip** を選び、時刻を **0.5 s · 51 / 101** に合わせます。先ほどの −120 rpm での 0.25 秒と同じ半回転の位置です。**Position (mm)** の X が −20 mm であることを確認します。
5. **Velocity (m/s)** と **Accel. (m/s²)** を読みます。半回転時は加速度がほぼ X 成分だけになるので、2 条件の差が読み取りやすくなります。

| −120 rpm で 0.25 秒後 | −60 rpm で 0.5 秒後 |
|---|---|
| <a href="../assets/tutorials/kinematics/fan-faster.png"><img src="../assets/tutorials/kinematics/fan-faster.png" alt="Tip が半回転したときの X 加速度は約 4.7374 m/s²" width="410"></a> | <a href="../assets/tutorials/kinematics/fan-slower.png"><img src="../assets/tutorials/kinematics/fan-slower.png" alt="同じ位置で X 加速度は約 1.1844 m/s²" width="410"></a> |

| 半回転したとき | Kinematics.1 | Kinematics.2 |
|---|---:|---:|
| 回転数 | −120 rpm | −60 rpm |
| 開始からの時間 | 0.25 s | 0.50 s |
| Tip の速度の Y 成分 | +0.3016 m/s | +0.1508 m/s |
| Tip の速度の Z 成分 | −0.2262 m/s | −0.1131 m/s |
| Tip の速さ | 0.3770 m/s | 0.1885 m/s |
| Tip の向心加速度 | 4.7374 m/s² | 1.1844 m/s² |

**考察**　同じ半径で回転数を半分にすると、速さは半分になります。向心加速度は角速度の二乗に比例するため、**4 分の 1** になります。

6. **Stop** を押します。元の条件をもう一度確かめるには、**Kinematics.1** の **Results** をダブルクリックします。見終わったら **Stop** で閉じます。

## 保存して開き直す

1. **File → Save** を選びます。初回は解析・組立・部品をまとめて保存する画面が開きます。
2. 保存したい場所を選び、新しいフォルダに使う名前として `FanStudy` を入力して保存します。既に同名のフォルダがある場合は別の名前を付け、以降も読み替えてください。
3. 保存後、ファイル管理画面で次の構成を確認します。4 本のねじは同じ部品ファイルを参照するので、`Parts` の中のねじは 1 ファイルです。

```text
FanStudy/
├── FanStudy.watSim
├── FanStudy.watProduct
└── Parts/
    ├── Fan Bracket.watPart
    ├── Fan Frame.watPart
    ├── Impeller.watPart
    └── Socket Screw.watPart
```

4. タブの **×** を押して閉じ、**File → Open** で `FanStudy.watSim` を開きます。
5. 2 つのケースに **Results · Up to date** が残っていることを確認します。どちらも再計算せずに再生できます。別の場所へ移すときは、`FanStudy` フォルダごと移動します。

ここまでで 2 条件の比較が完了しました。次は保存した組立を使って、回転軸と駆動条件を自分で設定します。

## 組立から機構を作る

### 1　羽根車だけを剛体として登録する

1. `FanStudy.watSim` のタブを閉じ、**File → Open** で同じフォルダの **`FanStudy.watProduct`** を開きます。組立のタブが **Assembly Design** で開きます。
2. **Start → Simulation** を選びます。ツリーに **Reference Model** が表示され、まだ解析ケースはありません。
3. <img src="../assets/tutorials/kinematics/case.png" width="24" alt="Insert → Mechanism Analysis → Kinematics…"> **Insert → Mechanism Analysis → Kinematics…** を選びます。以後、この節では **Insert → Mechanism Analysis** の中のコマンドを使います。画面右側のツールバーからも選べます。
4. **Mechanism** は **New mechanism**、**Name** は `Mechanism.1` にします。**Rigid bodies** の **Clear** を押して、いったん全てのチェックを外します。
5. **Impeller.1** だけにチェックを付け、**1 of 7 occurrences selected** と表示されたら **OK** を押します。

<a href="../assets/tutorials/kinematics/fan-bodies.png"><img src="../assets/tutorials/kinematics/fan-bodies.png" alt="Rigid bodies で Impeller.1 だけにチェックを入れた状態" width="380"></a>

**確認**　**Mechanism.1 → Rigid Bodies** の下に **Ground** と **Impeller.1** が並び、**Kinematics.1** ができます。この解析ではフレームと固定具を静止させておくので、羽根車の軸を固定台 **Ground** で支えることにします。

### 2　ハブの円筒面から回転軸を決める

1. 3D 画面で中央のハブを斜め前から見ます。羽根の付け根と付け根の間に見える、直径 27 mm のハブの**外周側面**をクリックします。
2. 選択表示が **Impeller.1 · Cylinder** になることを確認します。縁を拾ったときは、同じ場所を右クリックし、**Other Selection… → Impeller.1 · Face · Cylinder** があれば選びます。別の部品を選んだときは **Esc** で選択を解除し、少し視点を変えます。
3. 面を選んだまま <img src="../assets/tutorials/kinematics/joint.png" width="24" alt="Joint…"> **Joint…** を開き、下表を設定します。

| 項目 | 指定する内容 | 意味 |
|---|---|---|
| **Name** | `Spin` | 結果から回転角を読むときの名前 |
| **Type** | **Revolute** | 1 本の軸まわりだけを回転できる |
| **Definition** | **Selected cylinder · Impeller.1** | ハブの円筒面と軸を関連付ける |
| **Parent body** | **Ground** | 固定側 |
| **Child body** | **Impeller.1** | 回転側 |

| 羽根の間に見えるハブの外周 | Spin の設定 |
|---|---|
| <a href="../assets/tutorials/kinematics/fan-detail.png"><img src="../assets/tutorials/kinematics/fan-detail.png" alt="教材用に黄色で示した、隣り合う羽根の根元の間にある円筒面" width="390"></a> | <a href="../assets/tutorials/kinematics/fan-spin.png"><img src="../assets/tutorials/kinematics/fan-spin.png" alt="ハブの円筒面で Ground と Impeller.1 に回転ジョイントを設定する" width="395"></a> |

図の黄色い部分がクリックする面です。**World origin (mm)** には、選んだ円筒面の軸上の点が入ります。図の (10, 19.631, −30.492) と羽根車の原点 (10, 20, −30) は同じ回転軸上にあります。

4. **World direction** が概ね `(0, 0.6, 0.8)` であることを確認し、**OK** を押します。**Mechanism.1 → Joints** に **Spin · Revolute** が表示されます。
5. <img src="../assets/tutorials/kinematics/diagnose.png" width="24" alt="Check Mechanism"> **Check Mechanism** を開きます。ここでは **Under-driven**、**Remaining DOF 1** と出ます。回転軸が決まっても、どちら向きに毎秒何回転するかはまだ決まっていないためです。内容を確認して閉じます。

<a href="../assets/tutorials/kinematics/fan-before.png"><img src="../assets/tutorials/kinematics/fan-before.png" alt="駆動の指定前。Under-driven で残りの自由度は 1" width="475"></a>

> [!TIP]
> **面が選べないとき**は、軸を数値で指定できます。面の選択を解除して **Joint…** を開き、**Definition** に **World frame** を選びます。上表の名前、種類、親子を設定し、**Origin (mm)** に `10, 20, -30`、**Z direction** に `0, 3, 4` を X・Y・Z の順に入れます。`(0, 3, 4)` を長さ 1 にすると `(0, 0.6, 0.8)` です。軸上のどの点を原点にしても同じ回転になります。直接入力した軸は後で面を変更しても追従しません。

### 3　羽根上に評価点を置く

1. <img src="../assets/tutorials/kinematics/marker.png" width="24" alt="Marker…"> **Marker…** を開き、**Name** を `Tip` にします。
2. **Body** は **Impeller.1**、**Definition** は **Body coordinates** にします。座標は羽根車の原点を基準に入力します。
3. **Origin (mm)** の X・Y・Z に `30, 0, 0`、**Z direction** に `0, 0, 1` を指定します。**Set X direction** はオフのまま **OK** を押します。
4. **Mechanism.1 → Markers** で **Tip · Impeller.1** を選びます。ハブの中心から離れた、羽根上の 1 点に座標軸が出ます。

<a href="../assets/tutorials/kinematics/fan-marker.png"><img src="../assets/tutorials/kinematics/fan-marker.png" alt="Impeller.1 の局所座標で Tip の X に 30 mm を入力" width="410"></a>

**確認**　この組立では羽根車の初期姿勢で局所 X 軸と世界の X 軸が一致します。世界座標での原点 (10, 20, −30) mm に局所 X 方向の 30 mm を足すと、最初に読んだ位置 (40, 20, −30) mm になります。

### 4　回転方向と回転数を指定する

1. <img src="../assets/tutorials/kinematics/drive.png" width="24" alt="Drive…"> **Drive…** を開き、**Joint** に **Spin · Revolute** を選びます。**Enable this drive** にチェックが付いていることを確認します。
2. **Angular velocity** を **rpm** にし、**Rz** にチェックを付けた状態で `-120` を入力して **OK** を押します。
3. **Kinematics.1 → Drives** に **Drive.1 · Spin** が追加されたことを確認します。

<a href="../assets/tutorials/kinematics/fan-drive.png"><img src="../assets/tutorials/kinematics/fan-drive.png" alt="Spin の Rz だけを有効にして −120 rpm を指定" width="365"></a>

**Rz だけで斜めの軸まわりに回る理由**　Rz が示すのはジョイントの局所 Z 軸まわりの回転です。円筒面から選んだ斜めの軸がその局所 Z 軸です。世界座標の Y・Z 成分への変換は WATCAD が行います。

### 5　計算時間を決めて自由度を確かめる

1. <img src="../assets/tutorials/kinematics/settings.png" width="24" alt="Calculation Settings…"> **Calculation Settings…** を開き、次の数値に設定して **OK** を押します。

| 項目 | 入力値 | 意味 |
|---|---:|---|
| **Start (s)** | `0` | 組立の初期姿勢に対応する時刻 |
| **End (s)** | `1` | 2 回転が終わる時刻 |
| **Output interval (s)** | `0.01` | 再生と数値表示に使うコマの間隔 |
| **Max. internal step (s)** | `0.005` | 計算を進める内部の時間幅の上限 |

2. **Check Mechanism** を開きます。診断画面で **Ready** と表示されたら、初期姿勢で運動を決める条件が揃っています。
3. **Mechanism DOF 1** と **Remaining DOF 0** を確認し、診断を閉じます。機構が持つ回転の自由度は 1 つで、その回転速度を指定したため未指定の自由度は 0 になりました。

| 1 秒間を 0.01 秒間隔で記録 | 駆動を加えた後の診断 |
|---|---|
| <a href="../assets/tutorials/kinematics/fan-time.png"><img src="../assets/tutorials/kinematics/fan-time.png" alt="Calculation Settings で終了時刻に 1、出力間隔に 0.01 を指定" width="340"></a> | <a href="../assets/tutorials/kinematics/fan-check.png"><img src="../assets/tutorials/kinematics/fan-check.png" alt="Ready になり Remaining DOF が 0 に変わる" width="425"></a> |

### 6　計算して完成例と照合する

1. **Kinematics.1** を選び、**Run Kinematics** を押します。計算中は進捗が表示されます。
2. **Up to date** が付いたら <img src="../assets/tutorials/kinematics/results.png" width="24" alt="Calculation Summary"> **Calculation Summary** を開きます。**101 samples** と表示されます。0.01 秒ごとに 100 区間あり、開始時刻のコマも含むためです。
3. **Impeller.1** の **ω (rad/s)** が約 **12.5664**、**v (m/s)** がほぼ 0 であることを確認し、**Close** で閉じます。ここでの値は剛体原点での大きさの最大値です。角速度の符号や Tip の速さは再生パネルで確認できます。
4. **Results** をダブルクリックします。**Joint · Spin** で 1 秒後の **Δq** が約 −12.5664 rad、**Marker · Tip** で 0 秒の **Position (mm)** が (40, 20, −30) になれば完成です。
5. **Stop** で再生を閉じ、**File → Save** を選びます。解析の保存先を聞かれたら、同じフォルダに `FanPractice.watSim` と入力して保存します。2 条件を比較した `FanStudy.watSim` も残しておきます。

<a href="../assets/tutorials/kinematics/fan-summary.png"><img src="../assets/tutorials/kinematics/fan-summary.png" alt="Calculation Summary にある Impeller.1 の角速度の最大値は 12.5664 rad/s" width="695"></a>

## 練習　1 秒で羽根車を 1 回転半させる

**Kinematics.1** を複製し、回転方向を保ったまま **Rz** を `-90` rpm に変えます。計算する前に、1 秒後の Tip の位置、速さ、向心加速度を予想してみましょう。

<details>
<summary>答えと確かめ方</summary>

−90 rpm は毎秒 −1.5 回転です。最後の半回転で Tip は初期位置の反対側に来ます。複製したケースで **Run Kinematics** を実行し、最後のコマで次の値を確認します。

- **Joint · Spin** の **Δq** は $-3\pi$ rad、約 −9.425 rad です。
- **Marker · Tip** の位置は (−20, 20, −30) mm です。
- 速さは $0.030\times 3\pi$ で約 0.283 m/s、向心加速度は $0.030\times(3\pi)^2$ で約 2.665 m/s² です。最後のコマで加速度は X の正方向を向きます。

</details>

## 困ったとき

| 画面の状態 | 確認すること |
|---|---|
| **Mechanism Analysis** が見当たらない | 開発版で `.watProduct` を開き、**Start → Simulation** を選びます。部品単体の `.watPart` では静解析のメニューが開きます。 |
| **Disconnected Body** が出る | **Rigid Bodies** で解析に入れた部品を確認します。今回動かすのは **Impeller.1** だけです。余計な剛体はその行を右クリックして **Delete** を選びます。 |
| **Under-driven** が続く | **Drive.1 · Spin** をダブルクリックし、**Enable this drive** と **Rz** をオンにします。`0` を入力すると、その角度を保つように指定したことになります。 |
| **Results** を開いても前回の集計値しか出ない | **Update Required** なら集計画面を閉じ、変更したケースを選んで **Run Kinematics** を実行します。 |
| ケースを切り替えたら再生パネルが消えた | ツリーの別の項目を選ぶと再生は終了します。見たいケースの **Results** をダブルクリックします。 |

## 次に試すこと

- [Python Scripts で回転量をグラフにする](../manual/kinematics.md#回転数を-python-scripts-で確かめmarkdown-に残す)　コードの `result.joint("Joint.1")` を `result.joint("Spin")` に変えます。−120 rpm ならグラフは右下がりになり、1 秒後の回転量は −2 回転です。
- [S05 スライダークランク](simulation-slider-crank.md)　次はクランクの回転だけを指定し、ピストンが往復する位置と速度を調べます。

[チュートリアル一覧](README.md) · [運動学の操作マニュアル](../manual/kinematics.md) · [WATCAD の導入](../../README.md#インストール)
