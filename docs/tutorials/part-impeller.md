[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P08　羽根車を作る

**応用 ｜ Part Design ｜ Impeller**　主なツールは Shaft・Plane・Arc・Circular Pattern です。

← [P07 ファンフレーム](part-fan-frame.md)　／　次へ → [P09 六角穴付きねじ](part-socket-screw.md)

軸穴のあるハブを作り、前面を回転形状でふさぎます。30° 傾けた平面に最初の羽根を描き、回転軸の周りに7枚並べる部品です。保存名は **`Impeller.watPart`** です。

[![完成した羽根車。傾きがそろった7枚の羽根と中央のハブ](../assets/tutorials/impeller/complete.jpg)](../assets/tutorials/impeller/complete.jpg)

完成見本は **Help → Samples → Parts → Impeller** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 ハブ](#1-軸穴のある円筒を作る) · [2 キャップ](#2-前面のキャップで片側をふさぐ) · [3 傾斜平面](#3-羽根用の傾斜平面を作る) · [4 羽根の輪郭](#4-3つの円弧と3本の線で羽根を作る) · [5 円形パターン](#5-同じ向きの羽根を全周に並べる) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![羽根車のハブ断面と羽根のスケッチ。ハブ外径27、軸穴6.2、外周の弧の半径34.967842、両端の丸みR3とR4、羽根の厚さ1.5](../assets/tutorials/impeller/drawing.svg)](../assets/tutorials/impeller/drawing.svg)

|工程|どの面・軸を選ぶか|役割|
|---|---|---|
|ハブの後端|XY plane から −8 mm の Plane.1|ここから 15 mm 押し出す|
|前のキャップ|ZX plane と Z Axis|片側の断面を一周させる|
|羽根の傾き|XY plane と X Axis|Plane.2 を 30° 傾ける|
|羽根の配置|Pad.2 と Z Axis|最初の1枚を含めて7枚にする|

## 白紙から始める

1. **File → New Part** を選び、ツリーの `PartBody` の下線を確認します。組立で使う部品は同じ作業フォルダに保存します。
2. スケッチは平面を選んで <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** を開きます。必要な作図ツールは、右端の作図アイコンの三角から選べます。
3. マウスで概形を描き、選択を解除して <img src="../assets/icons/dimension.png" alt="Dimension" width="23"> **Dimension** で寸法線を置きます。数字をダブルクリックして表の値に合わせます。単位は長さが mm、角度が ° です。

[寸法の入れ方](README.md#概形を描いて寸法を入れる)　｜　表の **H、V** はスケッチ原点からの横・縦の寸法です。点を選んで上下に水平寸法、左右に垂直寸法を置きます。原点上は吸着、軸上は点と軸の **Coincidence** で合わせます。すでに決まった寸法は赤い括弧になるので、重ねて入れる必要はありません。

## 1. 軸穴のある円筒を作る

1. **XY plane** を選び、**Reference Geometry → Plane** を開きます。**Offset from plane** で **Offset** を `-8` にし、**Preview** で Z = −8 の位置を確認して **OK** を押します。
2. `PartBody` に下線がなければ右クリックから **Define In Work Object** を選び、`ShapeSet.1` の `Plane.1` に `Sketch.1` を開きます。
3. **Circle** で原点を中心に大小2つの円を描きます。**Dimension** で外側に直径 `27`、内側に `6.2` を入れます。円周を選んで **Radius (R)** がオフか確認します。
4. **Exit Sketcher** で戻り、**Pad** の **First Limit → Type** を **Length**、長さを `15` にします。**Preview** で Z = −8 から +7 に伸び、軸穴を見通せたら確定します。

[![後端から15 mm押し出してできたハブ。中央に Ø6.2 の貫通穴](../assets/tutorials/impeller/hub.jpg)](../assets/tutorials/impeller/hub.jpg)

## 2. 前面のキャップで片側をふさぐ

1. **ZX plane** に `Sketch.2` を開きます。H は Z 方向、V は X 方向です。ハブ前面と軸が交差するあたりを拡大します。
2. <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** で表の点を順にクリックして概形を描き、最後に点 1 に吸着させて閉じます。細かな段差がグリッドに合わないときは Shift を押しながら描きます。端点に吸着するときは離します。

| 点 | H | V | 場所 |
|---|---:|---:|---|
| 1 | 6 | 0 | 軸穴の底 |
| 2 | 7.5 | 0 | キャップの中心 |
| 3 | 7.5 | 9 | 段の始まり |
| 4 | 8 | 9.5 | 段の前端 |
| 5 | 8 | 12 | 外周の斜辺の始まり |
| 6 | 7 | 13.5 | ハブ外周 |
| 7 | 7 | 3.1 | 軸穴の縁 |
| 8 | 6 | 3.1 | 穴の底の縁 |

3. 1–2 の両端を H 軸上に **Coincidence** で合わせます。2–3、4–5、6–7、8–1 は垂直、7–8 は水平にします。すでに付いた水平・垂直はそのまま使います。
4. **Dimension** で点 1、2、4、6 に H を、点 3、4、5、6、7 に V を入れて表に合わせます。3–4 と 5–6 は斜辺です。

[![ZX 平面上の Sketch.2。ハブの前端で段と斜辺のある断面を閉じたところ](../assets/tutorials/impeller/cap.jpg)](../assets/tutorials/impeller/cap.jpg)

5. スケッチを抜け、<img src="../assets/icons/shaft.png" width="23" alt="Shaft"> **Shaft** を開きます。**Axis** の **Selection** を右クリックし **Z Axis** を選びます。
6. **Angle** を `360` にし、**Preview** で軸穴の前側がふさがったら **OK** を押します。軸穴の深さは 6 − (−8) = 14 です。

## 3. 羽根用の傾斜平面を作る

1. **XY plane** を選んで **Plane** を開き、**Type** を **Angle / Normal to plane** にします。
2. **Plane** は **XY plane**、**Axis** は右クリックで **X Axis** を選び、**Angle** に `30` を指定します。**Project axis onto plane**、**Reverse direction**、**Repeat** はオフです。
3. **Preview** で傾きを確認し、**OK** を押して `Plane.2` を作ります。作図先を `PartBody` に戻します。

[![XY plane を X Axis の周りに30°傾ける Plane.2 の設定](../assets/tutorials/impeller/angle.jpg)](../assets/tutorials/impeller/angle.jpg)

## 4. 3つの円弧と3本の線で羽根を作る

傾いた平面の正面から見て、根元から右へ羽根を伸ばします。図の A → B → C → D → E → F → A が一周です。最初に外周の弧 C–D を決めると、羽根の外径が決まります。

| 点 | H | V | 役割 |
|---|---:|---:|---|
| A | 10 | −3.3 | 根元の下 |
| B | 約 30.00 | 約 −10.55 | 下辺と R3 の接点 |
| C | 約 33.93 | −8.459487 | 外周の始点 |
| D | 約 32.86 | 11.959706 | 外周の終点 |
| E | 約 26.97 | 約 13.98 | R4 と上辺の接点 |
| F | 10 | 3.3 | 根元の上 |

![羽根の輪郭。外周を決める R と端点の垂直寸法、根元の位置、4つの接点](figures/blade.svg)

### 外周の弧

1. `Plane.2` に `Sketch.3` を開き、<img src="../assets/icons/arc.png" width="23" alt="Arc"> **Arc** で **中心 → 始点 → 終点** をクリックします。中心は原点に吸着、始点は右下の C、終点は右上の D です。短い弧が右側にできます。
2. **Dimension** で弧の途中に半径 `34.967842` を付けます。これは厚さ 1.5 を含めて最大半径を 35 に収めるための値です。
3. C を選んだら寸法線を右へ出して垂直寸法 `-8.459487` を入れ、D も同じように `11.959706` にします。H は半径から決まります。

### 根元と2つの丸み

1. **Line** で A から F へ縦の根元を描きます。**Vertical** を確認し、**Dimension** で A に H = `10`、V = `-3.3`、F に V = `3.3` を入れます。
2. **Arc** で D–E を描きます。中心は (29.1, 10.6) 付近、始点は D に吸着させ、終点は E の近くです。弧に半径 `4` を入れます。
3. 同様に B–C を描きます。中心は (31.0, −7.7) 付近、始点は B 付近、終点は C の近くです。半径は `3` にします。終点は弧の半径上に置かれるため、C とずれたら端点同士を Ctrl／⌘ で選択し、**Constraints → Coincidence** で一致させます。
4. **Line** で A–B と F–E を結びます。各端点への吸着を確認します。
5. C と D では外周と丸みの弧、B と E では直線と丸みの弧をそれぞれ Ctrl／⌘ で選び、**Constraints → Tangency** を付けます。丸みの中心座標は接線から決まるので、表の概数で固定しません。

[![傾斜平面を正面から見た Sketch.3。羽根の根元がハブの内側に入る](../assets/tutorials/impeller/blade.jpg)](../assets/tutorials/impeller/blade.jpg)

**自由度の確認**　端点の一致だけでは丸みが折れ曲がったり、白い弧の端が動いたりします。接点での滑らかさ、根元の高さ 6.6、ハブと重なる位置を確認します。羽根を薄くしたり傾きを変えたりしたときは、外径とフレームの隙間を再確認します。

### 1枚の羽根を押し出す

1. **Exit Sketcher** から **Pad** を開き、**Length** を `1.5` にします。**Normal to profile** を使い、**Reverse Direction** はオフにします。
2. **Preview** で傾斜面に垂直な羽根が 1 枚でき、根元がハブにつながったら **OK** を押します。

[![平面に垂直に 1.5 mm 押し出した1枚の羽根](../assets/tutorials/impeller/seed.jpg)](../assets/tutorials/impeller/seed.jpg)

## 5. 同じ向きの羽根を全周に並べる

1. `Pad.2` を選び、右側の <img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="23"> **Circular Pattern** を開きます。**Object** は羽根 1 枚分の `Pad.2` です。
2. **Reference axis** はハブの中心軸 **Z Axis**、**Parameters** は **Complete Crown**、**Instances** は `7` にします。**Variable pitch** はオフです。
3. **Preview** で元の羽根を含む7枚が約 51.43° 間隔なら **OK** で確定します。

[![羽根車の Preview。Complete Crown の Instances が 7、中心軸が Z Axis](../assets/tutorials/impeller/crown.jpg)](../assets/tutorials/impeller/crown.jpg)

## 形と体積を確認する

1. 3D の空白をクリックし、下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** を開きます。
2. **Volume** が約 **12,786.50 mm³** に近いか確認し、**Cancel** で閉じます。 同梱部品の値が目安です。差が大きいときは、スケッチで白いままの線の位置や加工の向きを見直します。

> **ここで確認**　ハブの `Pad.1` と `Shaft.1`、羽根の `Pad.2` と `CircularPattern.1` が並びます。ハブ後面からだけ穴が見え、7枚の羽根が均等に並びます。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の対象欄を **PartBody** にして **Color → Custom...** を開きます。
2. 色コード欄に `#16bfb5` を入力します。RGB 形式なら赤・緑・青の順に `(22, 191, 181)` です。
3. **OK** で色を決定し、**File → Save As…** で作業フォルダに `Impeller.watPart` として保存します。

ツリーの一番上が `Impeller` に変わります。次の部品も同じフォルダーに保存します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|回転後も前が開いている|`Sketch.2` の最初の2点がともに V = 0 か確認します。**Shaft** の軸は `Z Axis` です。|
|輪郭が閉じない|端点の一致を確認します。下側の丸みは B → C、上側は D → E です。|
|羽根がまっすぐ立つ|`Pad.2` の **More >>** で **Normal to profile** をオンにします。`Plane.2` に垂直に 1.5 mm 押し出します。|
|羽根が軸に沿って並ぶ|`Plane.2` は X 軸まわり 30°、`CircularPattern.1` は Z 軸まわりに7枚です。|

**作図中の修正**　**Select / Edit** で空白から左ドラッグすると、枠に完全に入った図形、寸法の数字、拘束記号を選べます。まとめて Delete し、必要なら **Edit → Undo** で戻せます。線や円と一緒に関連する拘束や寸法も消える点に注意してください。

作図中の寸法が重なったら、Sketcher 下部の <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="23"> **Show Dimensions** で表示を切り替えます。平面を隠すには、ツリーの対象を選んで **Space** を押します。もう一度押すと表示に戻ります。

## 自主練習

羽根を5枚に減らすと、角度間隔はいくつになりますか。　組立に使うファイルを変更しないよう、確認の後は **Cancel** で閉じてください。

<details>
<summary>操作と答えを見る</summary>

1. `CircularPattern.1` をダブルクリックします。
2. **Instances** に `5` を入力します。
3. **Preview** をクリックします。
4. **Angular spacing** が 72° になることを確認します。
5. **Cancel** をクリックします。

</details>

次へ → [P09 六角穴付きねじ](part-socket-screw.md)

4部品がそろったら [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める) へ進めます。

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
