[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P07　ファンフレームを作る

**応用 ｜ Part Design ｜ Fan Frame**　主なツールは Arc・Line・Pad・Circular Pattern です。

← [P06 L字ブラケット](part-fan-bracket.md)　／　次へ → [P08 羽根車](part-impeller.md)

羽根車を囲む 80 mm 角のフレームを作ります。前後の板と円筒、ねじが通る柱を一体にしてから、中央の支えを4本並べます。保存名は **`Fan Frame.watPart`** です。

[![完成したファンフレーム。四隅の穴と中心の軸、4本の支持腕](../assets/tutorials/fan-frame/complete.jpg)](../assets/tutorials/fan-frame/complete.jpg)

完成見本は **Help → Samples → Parts → Fan Frame** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 後ろのフランジ](#1-後ろ側のフランジを描く) · [2 円筒と柱](#2-円筒と四隅の柱を前へ伸ばす) · [3 前のフランジ](#3-前側のフランジでふさぐ) · [4 貫通穴](#4-中央と4隅を貫通させる) · [5 支持腕](#5-支持腕を4方向に並べる) · [6 台座と軸](#6-羽根車を支える台座と軸を足す) · [7 入口の段](#7-入口の縁に深さ-1-mm-の段を作る) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![80角、厚み25のフレームの正面と軸方向断面。取付穴Ø4.5、中央開口Ø74、入口Ø76、軸Ø6と支持腕の座標](../assets/tutorials/fan-frame/drawing.svg)](../assets/tutorials/fan-frame/drawing.svg)

寸法は mm、角度は ° です。図の **Ø** は直径、**R** は半径です。数値入力は新規部品で、加工途中の形状は同梱部品の履歴を各段階まで表示して撮影しました。この手順では座標を入力するため、寸法記号や線の色が画像と異なることがあります。

## 白紙から始める

1. WATCAD の白紙画面で **File** をクリックします。
2. **New Part** をクリックします。
3. 左のツリーに `PartBody` が表示され、下線が付いていることを確認します。

前の部品が開いていても **New Part** で別タブに作れます。組立まで進む場合は、4部品を同じ作業フォルダーに保存します。

右端のアイコンは左下の小さな三角を押すと候補が横に並びます。絵にポインターを合わせると英語名が出ます。今回はすべて**シングルクリック**です。

|画面|上から数えた位置|開くグループ|
|---|---|---|
|3D|2番目|**Sketch-Based Features**（Pad、Pocket、Shaft）|
|3D|6番目|**Reference Geometry**（Plane）|
|Sketcher|2番目|**Geometry**（Line、Profile、Circle、Arc）|

スケッチでは <img src="../assets/icons/numeric.png" alt="Numeric Input" width="23"> **N** キーで座標欄を開きます。`X (mm)` は黄色の **H**、`Y (mm)` は **V** に沿った原点からの距離です。欄の数値が選択されていなければ欄をクリックし、⌘A（Windows では Ctrl+A）で全選択してから入力します。**N** を押す前に作図面をクリックすると、その場所に点が入ります。数値入力のときは、ツールを選んだらそのまま **N** を押します。各 **Apply** の後は、画面下の表示が次の入力待ちに変わってから進みます。

## 1. 後ろ側のフランジを描く

フランジは前後に付く角丸の板です。4隅は、スケッチの段階で R5 の円弧にします。円弧の終点と直線の端点を同じ座標にそろえて、1周つなぎます。

### Sketch.1 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円弧は **中心 → 始点 → 終点** の順に指定します。始点から終点へ反時計回りに進むので、順序を守ります。各行を開いて、すべて同じスケッチに入力してください。

**右上の円弧　中心 (35, 35)　(40, 35) → (35, 40)**

最初の円弧の終点を指定した画面です。円弧がまだ表示されていなくても、値を入れて **Apply** を押すと確定します。

[![右上の弧の終点を (35, 40) に指定した直後の入力欄](../assets/tutorials/fan-frame/input.jpg)](../assets/tutorials/fan-frame/input.jpg)

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
5. 中心の入力を開くため **N** を押します。
6. **X (mm)** に `35` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `35` を入力します。
9. **Apply** をクリックします。
10. 始点の入力を開くため **N** を押します。
11. **X (mm)** に `40` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `35` を入力します。
14. **Apply** をクリックします。
15. 終点の入力を開くため **N** を押します。
16. **X (mm)** に `35` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `40` を入力します。
19. **Apply** をクリックします。

<details>
<summary>左上の円弧　中心 (-35, 35)　(-35, 40) → (-40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `-35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `40` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `-40` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `35` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>左下の円弧　中心 (-35, -35)　(-40, -35) → (-35, -40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `-40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-35` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `-35` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-40` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>右下の円弧　中心 (35, -35)　(35, -40) → (40, -35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-40` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `40` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-35` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>左辺　(-40, -35) → (-40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-40` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `-40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `35` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>下辺　(-35, -40) → (35, -40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-40` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-40` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>右辺　(40, -35) → (40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `40` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `35` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>上辺　(-35, 40) → (35, 40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `40` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `40` を入力します。
12. **Apply** をクリックします。

</details>

[![四隅の R5 と直線をつないだ 80 × 80 mm の閉じた輪郭](../assets/tutorials/fan-frame/outline.jpg)](../assets/tutorials/fan-frame/outline.jpg)

### Pad.1 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.1` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `3` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　後ろ側の板は Z = 0 ～ 3 mm です。

8. **OK** をクリックして `Pad.1` を確定します。

## 2. 円筒と四隅の柱を前へ伸ばす

ここからは基準の `XY plane` に戻り、元の板と重なる部分を含めて 22 mm 押し出します。高さの基準を間違えると前のフランジとつながりません。前の加工が終わるたび、次のスケッチはツリー最上部の `XY plane` を選び直します。

|スケッチ|平面の Z 位置|形状|加工後の Z 位置|
|---|---:|---|---:|
|Sketch.2|0|外筒 Ø78|22|
|Sketch.3|0|四隅の柱 Ø9|22|
|Sketch.4|22|前板 80 × 80|25|
|Sketch.5|0|通風口、ねじ穴|貫通|

### Sketch.2 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円の中心を入力した後、もう一度 **N** を押して直径を決めます。

**円1　中心 (0, 0)、Ø78**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `78` を入力します。
12. **Apply** をクリックします。

### Pad.2 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.2` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `22` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　円の始まりが Z = 0、終わりが Z = 22 mm です。後板から突き出た部分は 19 mm になります。

8. **OK** をクリックして `Pad.2` を確定します。

### Sketch.3 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

次の円を**同じスケッチ内**に描きます。円2以降は折りたたんだ手順を1つずつ開いてください。中心の入力後にもう一度 **N** を押すと直径欄になります。

**円1　中心 (-35, 35)、Ø9**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `-35` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `35` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `9` を入力します。
12. **Apply** をクリックします。

<details>
<summary>円2　中心 (35, 35)、Ø9 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円2の中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `9` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円3　中心 (35, -35)、Ø9 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円3の中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `9` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円4　中心 (-35, -35)、Ø9 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円4の中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `9` を入力します。
10. **Apply** をクリックします。

</details>

### Pad.3 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.3` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `22` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　4隅に Ø9 の柱が1本ずつ立ち、円筒と同じ高さまで届きます。

8. **OK** をクリックして `Pad.3` を確定します。

## 3. 前側のフランジでふさぐ

XY 平面と平行な面を Z = 22 mm に作ります。後ろと同じ形をここから 3 mm 押し出すと厚みは 25 mm になります。

### Plane.1 を Z = 22 に置く

1. ツリーで `XY plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `XY plane` であることを確認します。
7. **Offset** に `22` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.1` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.4 を Plane.1 に描く

1. ツリーの `Plane.1` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円弧は **中心 → 始点 → 終点** の順に指定します。始点から終点へ反時計回りに進むので、順序を守ります。各行を開いて、すべて同じスケッチに入力してください。

**右上の円弧　中心 (35, 35)　(40, 35) → (35, 40)**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
5. 中心の入力を開くため **N** を押します。
6. **X (mm)** に `35` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `35` を入力します。
9. **Apply** をクリックします。
10. 始点の入力を開くため **N** を押します。
11. **X (mm)** に `40` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `35` を入力します。
14. **Apply** をクリックします。
15. 終点の入力を開くため **N** を押します。
16. **X (mm)** に `35` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `40` を入力します。
19. **Apply** をクリックします。

<details>
<summary>左上の円弧　中心 (-35, 35)　(-35, 40) → (-40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `-35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `40` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `-40` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `35` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>左下の円弧　中心 (-35, -35)　(-40, -35) → (-35, -40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `-40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-35` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `-35` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-40` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>右下の円弧　中心 (35, -35)　(35, -40) → (40, -35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-40` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `40` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-35` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>左辺　(-40, -35) → (-40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-40` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `-40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `35` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>下辺　(-35, -40) → (35, -40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-40` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-40` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>右辺　(40, -35) → (40, 35) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `40` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `40` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `35` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>上辺　(-35, 40) → (35, 40) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `40` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `35` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `40` を入力します。
12. **Apply** をクリックします。

</details>

### Pad.4 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.4` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `3` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

[![Pad.4 の Preview。円筒と4本の柱の前面にフランジが重なる](../assets/tutorials/fan-frame/front.jpg)](../assets/tutorials/fan-frame/front.jpg)

> **ここで確認**　前側の板は Z = 22 ～ 25 mm です。ここまでは中央も四隅も埋まっています。

8. **OK** をクリックして `Pad.4` を確定します。

## 4. 中央と4隅を貫通させる

奥の XY 平面から手前へ削ります。通風口は Ø74、ねじの通り穴は Ø4.5 です。

### Sketch.5 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

次の円を**同じスケッチ内**に描きます。円2以降は折りたたんだ手順を1つずつ開いてください。中心の入力後にもう一度 **N** を押すと直径欄になります。

**円1　中心 (0, 0)、Ø74**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `74` を入力します。
12. **Apply** をクリックします。

<details>
<summary>円2　中心 (-35, 35)、Ø4.5 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円2の中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.5` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円3　中心 (35, 35)、Ø4.5 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円3の中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.5` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円4　中心 (35, -35)、Ø4.5 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円4の中心の入力を開くため **N** を押します。
4. **X (mm)** に `35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.5` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円5　中心 (-35, -35)、Ø4.5 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円5の中心の入力を開くため **N** を押します。
4. **X (mm)** に `-35` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.5` を入力します。
10. **Apply** をクリックします。

</details>

### Pocket.1 でくり抜く

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.5` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pocket.png" alt="Pocket" width="23"> **Pocket** をクリックします。
5. **Through All** をクリックしてオンにします。
6. **Reverse Direction** をクリックしてオンにします。
7. **Preview** をクリックします。

[![貫通する Pocket.1 の Preview。円筒内側と四隅の材料が取り除かれる](../assets/tutorials/fan-frame/bore.jpg)](../assets/tutorials/fan-frame/bore.jpg)

> **ここで確認**　円筒の外径は 78、内径は 74 なので、片側の壁厚は 2 mm です。

8. **OK** をクリックして `Pocket.1` を確定します。

## 5. 支持腕を4方向に並べる

腕の外端は X = 37.5 mm。開口の半径 37 mm より外に出して円筒につなぎます。内端には後で台座が重なります。

### Sketch.6 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

画面下の <img src="../assets/icons/auto-constraints.png" alt="Auto Constraints" width="22"> **Auto Constraints** がオフのときは、クリックしてオンにしておきます。始点へ戻る操作で使います。

**Profile** で次の順に折れ線を引きます。表の1行が1点です。最後は始点をクリックして閉じます。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|5|-2|
|2|37.5|4|
|3|37.5|7|
|4|5|2|

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `5` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `-2` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `37.5` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `4` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `37.5` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `7` を入力します。
19. **Apply** をクリックします。
20. 点4の入力を開くため **N** を押します。
21. **X (mm)** に `5` を入力します。
22. **Tab** で次の欄へ移ります。
23. **Y (mm)** に `2` を入力します。
24. **Apply** をクリックします。
25. 点1 `(5, -2)` の近くまでポインターを動かします。
26. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

### Pad.5 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.6` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `3` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　中央の少し右側から円筒内壁まで、細い台形が1本伸びています。

8. **OK** をクリックして `Pad.5` を確定します。

### 元の1つを含む 4 個を並べる

ツリーでは **PartBody** 左の三角で加工一覧を開けます。作った形全体を繰り返さないよう、ここでは `Pad.5` の行を選びます。

1. ツリーの `Pad.5` をクリックします。
2. 右側の <img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="23"> **Circular Pattern** をクリックします。
3. **Object** が `Pad.5` でなければ、欄の右端の矢印をクリックします。
4. 一覧を開いた場合は `Pad.5` をクリックします。
5. **Reference axis** 欄の **右端の矢印** をクリックします。
6. **Z Axis** をクリックします。
7. **Parameters** 欄の右端の矢印をクリックします。
8. **Complete Crown** をクリックします。
9. **Instances** に `4` を入力します。
10. **Variable pitch** がオンならクリックして外します。
11. **Reverse direction** がオンならクリックして外します。
12. **Preview** をクリックします。

[![Object に Pad.5、Reference axis に Z Axis、Instances に 4 を指定した支持腕のプレビュー](../assets/tutorials/fan-frame/arms.jpg)](../assets/tutorials/fan-frame/arms.jpg)

13. **OK** をクリックして `CircularPattern.1` を確定します。

## 6. 羽根車を支える台座と軸を足す

腕の中央に Ø24 の台座を作ります。次に、同じ XY 平面から Ø6 の軸を作ります。

### Sketch.7 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円の中心を入力した後、もう一度 **N** を押して直径を決めます。

**円1　中心 (0, 0)、Ø24**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `24` を入力します。
12. **Apply** をクリックします。

### Pad.6 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.7` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `6` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　4本の腕の内端を覆うように台座がつながります。

8. **OK** をクリックして `Pad.6` を確定します。

### Sketch.8 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円の中心を入力した後、もう一度 **N** を押して直径を決めます。

**円1　中心 (0, 0)、Ø6**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `6` を入力します。
12. **Apply** をクリックします。

### Pad.7 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.8` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `19` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　台座の上面から軸先まで 19 − 6 = 13 mm です。

8. **OK** をクリックして `Pad.7` を確定します。

## 7. 入口の縁に深さ 1 mm の段を作る

### Plane.2 を Z = 25 に置く

1. ツリーで `XY plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `XY plane` であることを確認します。
7. **Offset** に `25` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.2` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.9 を Plane.2 に描く

1. ツリーの `Plane.2` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円の中心を入力した後、もう一度 **N** を押して直径を決めます。

**円1　中心 (0, 0)、Ø76**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `76` を入力します。
12. **Apply** をクリックします。

### Pocket.2 でくり抜く

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.9` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pocket.png" alt="Pocket" width="23"> **Pocket** をクリックします。
5. **Through All** がオンなら、クリックして外します。
6. **Length** に `1` を入力します。
7. **Reverse Direction** がオンならクリックして外します。
8. **Preview** をクリックします。

[![前面から 1 mm だけ削る Pocket.2 のプレビュー](../assets/tutorials/fan-frame/lip.jpg)](../assets/tutorials/fan-frame/lip.jpg)

> **ここで確認**　前面から −Z 方向へ削ります。入口だけ Ø76 に広がり、奥は Ø74 のままです。

9. **OK** をクリックして `Pocket.2` を確定します。

## 形と体積を確認する

1. 画面下部の <img src="../assets/icons/fit-all.png" alt="Fit All" width="23"> **Fit All** をクリックします。
2. 3D 画面の空白をクリックします。
3. 画面下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** をクリックします。
4. **Volume** が約 **28,640.24 mm³** になっていることを確認します。
5. **Cancel** をクリックして計測を閉じます。

> **ここで確認**　`Pad.1` から `Pad.4` までの外枠、`Pocket.1` の5つの穴、`Pad.5` と `CircularPattern.1` の腕、`Pad.6` の台座、`Pad.7` の軸、`Pocket.2` の段がそろいます。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の **Selection** と表示される対象欄の右端をクリックします。
2. **PartBody** をクリックします。
3. **Color** をクリックします。
4. **Custom...** をクリックします。
5. 色コード欄に `#384c60` を入力します。RGB 形式なら赤・緑・青の順に `(56, 76, 96)` です。
6. **OK** で色を決定します。
7. メニューの **File** をクリックします。
8. **Save As…** をクリックします。
9. 保存先に冷却ファンの作業フォルダーを選びます。
10. ファイル名に `Fan Frame.watPart` を入力します。
11. **Save** をクリックします。

ツリーの一番上が `Fan Frame` に変わります。次の部品も同じフォルダーに保存します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|板を押し出せない|四隅の弧が外側の四分円か見ます。270° の弧があればその始点と終点を入れ替えます。|
|厚みが 25 mm を超える|`Sketch.2` と `Sketch.3` の支持面を確認します。どちらも基準の `XY plane` から 22 mm です。|
|4本の腕が見えない|**Object** が `Pad.5`、軸が `Z Axis` かを確認します。**Instances** には元の腕を含めて `4` を入れます。|

**作図中の修正**　入力欄がまだ開いていれば **Esc** でその欄を閉じ、**N** で開き直せます。作図を確定した直後なら **Edit → Undo** を使います。**Cancel Sketch** は今のスケッチ編集全体を取り消します。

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

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
