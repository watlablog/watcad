[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P07　ファンフレームを作る

**応用 ｜ Part Design ｜ Fan Frame**　主なツールは Arc・Line・Pad・Circular Pattern です。

← [P06 L字ブラケット](part-fan-bracket.md)　／　次へ → [P08 羽根車](part-impeller.md)

羽根車を囲む 80 mm 角のフレームを作ります。前後の板と円筒、ねじが通る柱を一体にしてから、中央の支えを4本並べます。保存名は **`Fan Frame.watPart`** です。

[![完成したファンフレーム。四隅の穴と中心の軸、4本の支持腕](../assets/tutorials/fan-frame/complete.jpg)](../assets/tutorials/fan-frame/complete.jpg)

完成見本は **Help → Samples → Parts → Fan Frame** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 後ろのフランジ](#1-後ろ側のフランジを描く) · [2 円筒と柱](#2-円筒と四隅の柱を前へ伸ばす) · [3 前のフランジ](#3-前側のフランジでふさぐ) · [4 貫通穴](#4-中央と4隅を貫通させる) · [5 支持腕](#5-支持腕を4方向に並べる) · [6 台座と軸](#6-羽根車を支える台座と軸を足す) · [7 入口の段](#7-入口の縁に深さ-1-mm-の段を作る) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![80角、厚み25のフレームの正面と軸方向断面。取付穴Ø4.5、中央開口Ø74、入口Ø76、軸Ø6と支持腕の座標](../assets/tutorials/fan-frame/drawing.svg)](../assets/tutorials/fan-frame/drawing.svg)

## 白紙から始める

1. **File → New Part** を選び、ツリーの `PartBody` の下線を確認します。組立で使う部品は同じ作業フォルダに保存します。
2. スケッチは平面を選んで <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** を開きます。必要な作図ツールは、右端の作図アイコンの三角から選べます。
3. マウスで概形を描き、選択を解除して <img src="../assets/icons/dimension.png" alt="Dimension" width="23"> **Dimension** で寸法線を置きます。数字をダブルクリックして表の値に合わせます。単位は長さが mm、角度が ° です。

[寸法の入れ方](README.md#概形を描いて寸法を入れる)　｜　表の **H、V** はスケッチ原点からの横・縦の寸法です。点を選んで上下に水平寸法、左右に垂直寸法を置きます。原点上は吸着、軸上は点と軸の **Coincidence** で合わせます。すでに決まった寸法は赤い括弧になるので、重ねて入れる必要はありません。

## 1. 後ろ側のフランジを描く

1. ツリーで **XY plane** を選びスケッチを開きます。H は X、V は Y です。
2. 右側の <img src="../assets/icons/arc.png" width="23" alt="Arc"> **Arc** で右上の丸みを描きます。**中心 → 始点 → 終点** の順にクリックします。始点を右、終点を上にすると反時計回りに短い円弧になります。
3. **Dimension** で弧の中心に H と V、弧の途中に半径 `5` を入れます。残り3つも表の位置に描いて寸法を付けます。

| 丸み | 中心 (H, V) | 始点 | 終点 |
|---|---|---|---|
| 右上 | (35, 35) | 右 | 上 |
| 左上 | (−35, 35) | 上 | 左 |
| 左下 | (−35, −35) | 左 | 下 |
| 右下 | (35, −35) | 下 | 右 |

![右上の円弧で H35、V35 と R5 の寸法を入れる位置。右から上へ描く](figures/flange.svg)

4. **Line** で隣り合う弧の上端同士を結びます。両方の端点で吸着マークを確認します。同様に左、下、右の辺も結んで一周させます。
5. 直線と弧を Ctrl／⌘ で選んで **Constraints → Tangency** を付け、個々の接続を滑らかにします。角に短い直線や隙間が残らず、縦横とも 80 になることを確認します。

[![四隅の R5 と直線をつないだ 80 × 80 mm の閉じた輪郭](../assets/tutorials/fan-frame/outline.jpg)](../assets/tutorials/fan-frame/outline.jpg)

6. **Exit Sketcher** から <img src="../assets/icons/pad.png" width="23" alt="Pad"> **Pad** を開き、**First Limit → Type** を **Length**、長さを `3` にします。**Preview** で +Z 方向に押し出せたら **OK** を押します。

## 2. 円筒と四隅の柱を前へ伸ばす

**後ろの板の下面が Z = 0** です。ここから 22 伸ばすので、厚さ 3 の後板から出る高さは 19 になります。

1. **XY plane** に `Sketch.2` を開きます。**Circle** で原点に吸着させて円を描き、**Dimension** で円周に直径 `78` を付けます。
2. **Exit Sketcher** で戻り、**Pad** で +Z 側に `22` 伸ばします。
3. 再び **XY plane** に `Sketch.3` を開き、丸みの中心と同じ位置に円を4つ描きます。**Dimension** で各中心に上表の H・V を、各円周に直径 `9` を入れます。
4. スケッチを抜け、**Pad** の **Length** を `22` にします。**Preview** で中央の円筒と柱の先端がそろえば **OK** です。

## 3. 前側のフランジでふさぐ

1. **XY plane** を選び、右の **Reference Geometry** から **Plane** を開きます。**Offset from plane** で **Offset** を `22`、**Reverse direction** をオフにし、**OK** で `Plane.1` を作ります。
2. `PartBody` に下線がなければ右クリックで **Define In Work Object** を選びます。`ShapeSet.1` を展開し、`Plane.1` に `Sketch.4` を開きます。
3. [後ろ側のフランジ](#1-後ろ側のフランジを描く) と同じ4つの弧と直線を作り、中心・半径・接線をそろえます。
4. **Exit Sketcher** で戻り、**Pad** で `3` 伸ばします。**Preview** で Z = 22 から 25 の前板ができたら **OK** を押します。

[![Pad.4 の Preview。円筒と4本の柱の前面にフランジが重なる](../assets/tutorials/fan-frame/front.jpg)](../assets/tutorials/fan-frame/front.jpg)

## 4. 中央と4隅を貫通させる

1. **XY plane** に `Sketch.5` を開き、**Circle** で原点に吸着させた円を描き、直径 `74` を入れます。
2. 同じスケッチに四隅の円も描きます。**Dimension** で中心を最初の表の H・V に合わせ、直径を `4.5` にします。Ø9 の柱の中心に穴がきます。
3. **Exit Sketcher** から <img src="../assets/icons/pocket.png" width="23" alt="Pocket"> **Pocket** を開き、**First Limit → Type** に **Through All** を選びます。**Reverse Direction** をオンにして、+Z へ削ります。
4. **Preview** で両方の板を貫通し、中央の開口と4つの穴ができたら **OK** です。中央の外径が 78、内径が 74 なので、片側の壁厚は 2 です。

## 5. 支持腕を4方向に並べる

1. **XY plane** に `Sketch.6` を開きます。<img src="../assets/icons/profile.png" width="23" alt="Profile"> **Profile** で表の順に点をクリックし、点 1 に吸着させて閉じます。点 2 と 3 は内壁に少し食い込む位置です。

| 点 | H | V |
|---|---:|---:|
| 1　内側下 | 5 | −2 |
| 2　外側下 | 37.5 | 4 |
| 3　外側上 | 37.5 | 7 |
| 4　内側上 | 5 | 2 |

2. 両端の短辺に **Vertical** を付けます。**Dimension** で点 1 と点 2 に H・V、点 3 と点 4 に V を入れます。上下の長い辺は傾きが異なるので、平行拘束が付いていないことを確認します。
3. **Exit Sketcher** で戻り、**Pad** で +Z 側に `3` 伸ばします。腕の先端と円筒がつながります。
4. ツリーで `Pad.5` を選び <img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="23"> **Circular Pattern** を開きます。**Object** は `Pad.5`、**Reference axis** は **Z Axis** にします。
5. **Parameters** を **Complete Crown**、**Instances** を `4`、**Variable pitch** をオフにします。**Preview** で元の腕を含む 4 本が 90° 間隔なら **OK** です。

[![Object に Pad.5、Reference axis に Z Axis、Instances に 4 を指定した支持腕のプレビュー](../assets/tutorials/fan-frame/arms.jpg)](../assets/tutorials/fan-frame/arms.jpg)

## 6. 羽根車を支える台座と軸を足す

1. **XY plane** に `Sketch.7` を開き、**Circle** で原点に円を描いて直径 `24` を入れます。スケッチを抜けて **Pad** で `6` 伸ばし、腕の内端がつながることを確認します。
2. **XY plane** に `Sketch.8` を開き、原点に直径 `6` の円を描きます。スケッチを抜けて **Pad** で `19` 伸ばします。台座の上面から軸先までの長さは 19 − 6 = 13 です。

## 7. 入口の縁に深さ 1 mm の段を作る

1. **XY plane** を基準に **Plane** で **Offset** を `25` にして `Plane.2` を作ります。作図先を `PartBody` に戻します。
2. `Plane.2` に `Sketch.9` を開き、原点に円を描き、直径 `76` を入れます。
3. **Exit Sketcher** から **Pocket** を開きます。**Type** は **Length**、長さは `1`、**Reverse Direction** はオフです。**Preview** で −Z 側に削れて入口だけが Ø76 に広がったら確定します。

**自由度の確認**　丸みの中心と半径だけを指定しても弧の端が動きます。白い弧が残ったら接線関係と端点の一致を確認します。腕の位置を変えるときは、元の 1 本が台座と内壁に確実に重なるかを確かめます。残り 3 本も同じ変更を受けます。

## 形と体積を確認する

1. 3D の空白をクリックし、下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** を開きます。
2. **Volume** が約 **28,640.24 mm³** に近いか確認し、**Cancel** で閉じます。 同梱部品の値が目安です。差が大きいときは、スケッチで白いままの線の位置や加工の向きを見直します。

> **ここで確認**　`Pad.1` から `Pad.4` までの外枠、`Pocket.1` の5つの穴、`Pad.5` と `CircularPattern.1` の腕、`Pad.6` の台座、`Pad.7` の軸、`Pocket.2` の段がそろいます。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の対象欄を **PartBody** にして **Color → Custom...** を開きます。
2. 色コード欄に `#384c60` を入力します。RGB 形式なら赤・緑・青の順に `(56, 76, 96)` です。
3. **OK** で色を決定し、**File → Save As…** で作業フォルダに `Fan Frame.watPart` として保存します。

ツリーの一番上が `Fan Frame` に変わります。次の部品も同じフォルダーに保存します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|板を押し出せない|四隅の弧が外側の四分円か見ます。270° の弧があればその始点と終点を入れ替えます。|
|厚みが 25 mm を超える|`Sketch.2` と `Sketch.3` の支持面を確認します。どちらも基準の `XY plane` から 22 mm です。|
|4本の腕が見えない|**Object** が `Pad.5`、軸が `Z Axis` かを確認します。**Instances** には元の腕を含めて `4` を入れます。|

**作図中の修正**　**Select / Edit** で空白から左ドラッグすると、枠に完全に入った図形、寸法の数字、拘束記号を選べます。まとめて Delete し、必要なら **Edit → Undo** で戻せます。線や円と一緒に関連する拘束や寸法も消える点に注意してください。

作図中の寸法が重なったら、Sketcher 下部の <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="23"> **Show Dimensions** で表示を切り替えます。平面を隠すには、ツリーの対象を選んで **Space** を押します。もう一度押すと表示に戻ります。

## 自主練習

腕を6本にすると角度間隔は何度になりますか。　組立に使うファイルを変更しないよう、確認の後は **Cancel** で閉じてください。

<details>
<summary>操作と答えを見る</summary>

1. `CircularPattern.1` をダブルクリックします。
2. **Instances** を `6` にします。
3. **Preview** をクリックします。
4. 360 ÷ 6 = 60° で並んだことを確認します。
5. **Cancel** をクリックします。

</details>

次へ → [P08 羽根車](part-impeller.md)

4部品がそろったら [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める) へ進めます。

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
