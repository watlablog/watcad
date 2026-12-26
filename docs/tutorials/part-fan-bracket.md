[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P06　L字ブラケットを作る

**応用 ｜ Part Design ｜ Fan Bracket**　主なツールは Plane・Profile・Edge Fillet・Pocket です。

← [部品一覧](README.md)　／　次へ → [P07 ファンフレーム](part-fan-frame.md)

板厚 3 mm の L 字材から、中央の通風口と取付穴、足の長穴を切り、左右に補強リブを加えます。冷却ファンの組立で最初に固定する部品です。保存名は **`Fan Bracket.watPart`** です。

[![完成したL字ブラケット。取付面に通風口と4穴、足に長穴2つ、両端に三角リブ](../assets/tutorials/fan-bracket/complete.jpg)](../assets/tutorials/fan-bracket/complete.jpg)

完成見本は **Help → Samples → Parts → Fan Bracket** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 L字断面](#1-l-字の断面を幅-88-mm-まで押し出す) · [2 四隅](#2-板の外側の4隅を丸める) · [3 通風口と取付穴](#3-通風口と4つの取付穴を開ける) · [4 長穴](#4-足に幅-6-mm-の長穴を2つ開ける) · [5 リブ](#5-左右に三角形の補強リブを加える) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![ブラケットの正面、側面と足の平面図。幅88、高さ90、奥行47、取付穴ピッチ70、通風口Ø74、長穴16×6](../assets/tutorials/fan-bracket/drawing.svg)](../assets/tutorials/fan-bracket/drawing.svg)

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
|3D|3番目|**Dress-Up Features**（Edge Fillet、Chamfer）|
|3D|6番目|**Reference Geometry**（Plane）|
|Sketcher|2番目|**Geometry**（Line、Profile、Circle、Arc）|

スケッチでは <img src="../assets/icons/numeric.png" alt="Numeric Input" width="23"> **N** キーで座標欄を開きます。`X (mm)` は黄色の **H**、`Y (mm)` は **V** に沿った原点からの距離です。欄の数値が選択されていなければ欄をクリックし、⌘A（Windows では Ctrl+A）で全選択してから入力します。**N** を押す前に作図面をクリックすると、その場所に点が入ります。数値入力のときは、ツールを選んだらそのまま **N** を押します。各 **Apply** の後は、画面下の表示が次の入力待ちに変わってから進みます。

## 1. L 字の断面を幅 88 mm まで押し出す

幅の中央を X = 0 に置きます。最初に左端となる X = −44 にスケッチ面を作り、そこから右へ押し出します。

### Plane.1 を X = -44 に置く

1. ツリーで `YZ plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `YZ plane` であることを確認します。
7. **Offset** に `-44` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

[![YZ plane を基準に Offset を -44 mm にした Plane の設定](../assets/tutorials/fan-bracket/plane.jpg)](../assets/tutorials/fan-bracket/plane.jpg)

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.1` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.1 を Plane.1 に描く

1. ツリーの `Plane.1` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は Y、V は Z です。黄色い矢印の根元が `(0, 0)` です。

画面下の <img src="../assets/icons/auto-constraints.png" alt="Auto Constraints" width="22"> **Auto Constraints** がオフのときは、クリックしてオンにしておきます。始点へ戻る操作で使います。

**Profile** で次の順に折れ線を引きます。表の1行が1点です。最後は始点をクリックして閉じます。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|-44|0|
|2|3|0|
|3|3|90|
|4|0|90|
|5|0|3|
|6|-44|3|

点3を入力する場面です。点3が画面の上に出た場合は、ホイールを手前に回して縮小します。

[![点3の数値入力欄に (3, 90) を入れたところ。Apply で縦線が伸びる](../assets/tutorials/fan-bracket/input.jpg)](../assets/tutorials/fan-bracket/input.jpg)

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `-44` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `3` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `0` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `3` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `90` を入力します。
19. **Apply** をクリックします。
20. 点4の入力を開くため **N** を押します。
21. **X (mm)** に `0` を入力します。
22. **Tab** で次の欄へ移ります。
23. **Y (mm)** に `90` を入力します。
24. **Apply** をクリックします。
25. 点5の入力を開くため **N** を押します。
26. **X (mm)** に `0` を入力します。
27. **Tab** で次の欄へ移ります。
28. **Y (mm)** に `3` を入力します。
29. **Apply** をクリックします。
30. 点6の入力を開くため **N** を押します。
31. **X (mm)** に `-44` を入力します。
32. **Tab** で次の欄へ移ります。
33. **Y (mm)** に `3` を入力します。
34. **Apply** をクリックします。
35. 点1 `(-44, 0)` の近くまでポインターを動かします。
36. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

[![Sketch.1 の L 字輪郭。右の縦板と下の足はどちらも 3 mm](../assets/tutorials/fan-bracket/profile.jpg)](../assets/tutorials/fan-bracket/profile.jpg)

### Pad.1 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.1` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `88` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　X = −44 から +44 まで、立ち上がりと足のある断面が同じ幅で続きます。

8. **OK** をクリックして `Pad.1` を確定します。

## 2. 板の外側の4隅を丸める

選ぶのは板厚を横切る **長さ 3 mm の短い辺**です。上端で2本、足先で2本を選びます。下の3つ組は部品全体の (X, Y, Z) 座標で、辺を探すための目安です。入力欄に打ち込む操作はありません。見えにくい辺は、中央ボタンと右ボタンを押しながらドラッグして手前に向けます。

1. 3D 画面の空白をクリックします。
2. 下部の **Selection** をクリックします。
3. **Edge** をクリックします。
4. 右側の **Dress-Up Features** の左下の三角をクリックします。
5. 展開した <img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="23"> **Edge Fillet** をクリックします。
6. 立ち上がりの左上、中央が `(-44, 1.5, 90)` の辺をクリックします。
7. 右上、中央が `(44, 1.5, 90)` の辺をクリックします。
8. 足の左手前、中央が `(-44, -44, 1.5)` の辺をクリックします。
9. 足の右手前、中央が `(44, -44, 1.5)` の辺をクリックします。
10. **Radius** に `5` を入力します。
11. **Propagation** をクリックします。
12. **Tangency** をクリックします。

[![左上、右上、左手前、右手前にある短辺を選んだ Edge Fillet。4 edges と表示される](../assets/tutorials/fan-bracket/edges.jpg)](../assets/tutorials/fan-bracket/edges.jpg)

13. **Objects to fillet** が `4 edges` になっていることを確認します。
14. **Preview** をクリックします。
15. 4隅だけが丸くなったら **OK** をクリックします。
16. 下部の **Selection** をクリックします。
17. **All** をクリックします。

## 3. 通風口と4つの取付穴を開ける

通風口の中心を床から 46 mm の高さに置きます。ZX 平面では **X 欄が高さ、Y 欄が左右位置** です。例えば右上の穴なら高さ 81、左右位置 35 の順に入力します。

|円|位置|X 欄（高さ）|Y 欄（左右）|直径|
|---|---|---:|---:|---:|
|1|通風口|46|0|74|
|2|左上|81|-35|4.2|
|3|右上|81|35|4.2|
|4|右下|11|35|4.2|
|5|左下|11|-35|4.2|

### Sketch.2 を ZX plane に描く

1. ツリーの `ZX plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は Z、V は X です。黄色い矢印の根元が `(0, 0)` です。

次の円を**同じスケッチ内**に描きます。円2以降は折りたたんだ手順を1つずつ開いてください。中心の入力後にもう一度 **N** を押すと直径欄になります。

**円1　中心 (46, 0)、Ø74**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
5. 円1の中心の入力を開くため **N** を押します。
6. **X (mm)** に `46` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. **N** を押します。
11. **Diameter (mm)** に `74` を入力します。
12. **Apply** をクリックします。

<details>
<summary>円2　中心 (81, -35)、Ø4.2 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円2の中心の入力を開くため **N** を押します。
4. **X (mm)** に `81` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.2` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円3　中心 (81, 35)、Ø4.2 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円3の中心の入力を開くため **N** を押します。
4. **X (mm)** に `81` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.2` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円4　中心 (11, 35)、Ø4.2 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円4の中心の入力を開くため **N** を押します。
4. **X (mm)** に `11` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.2` を入力します。
10. **Apply** をクリックします。

</details>

<details>
<summary>円5　中心 (11, -35)、Ø4.2 の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/circle.png" alt="Circle" width="23"> **Circle** をクリックします。
3. 円5の中心の入力を開くため **N** を押します。
4. **X (mm)** に `11` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-35` を入力します。
7. **Apply** をクリックします。
8. **N** を押します。
9. **Diameter (mm)** に `4.2` を入力します。
10. **Apply** をクリックします。

</details>

### Pocket.1 でくり抜く

この設定で5つの円を一度にくり抜きます。

[![Sketch.2 の5つの円から Pocket.1 を設定。Through All と Reverse Direction の両方がオン](../assets/tutorials/fan-bracket/main-cut.jpg)](../assets/tutorials/fan-bracket/main-cut.jpg)

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.2` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pocket.png" alt="Pocket" width="23"> **Pocket** をクリックします。
5. **Through All** をクリックしてオンにします。
6. **Reverse Direction** をクリックしてオンにします。
7. **Preview** をクリックします。

> **ここで確認**　円のある Y = 0 から +Y 方向に 3 mm の縦板を抜きます。足は残ります。

8. **OK** をクリックして `Pocket.1` を確定します。

## 4. 足に幅 6 mm の長穴を2つ開ける

左右それぞれの穴に半円2本と直線2本を使います。半円の中心間は 10 mm、両端まで含めた長さは 16 mm です。左端は上から下、右端は下から上へ弧を描きます。

### Sketch.3 を XY plane に描く

1. ツリーの `XY plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

円弧は **中心 → 始点 → 終点** の順に指定します。始点から終点へ反時計回りに進むので、順序を守ります。各行を開いて、すべて同じスケッチに入力してください。

**左穴の左端　中心 (-31, -34)　(-31, -31) → (-31, -37)**

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
5. 中心の入力を開くため **N** を押します。
6. **X (mm)** に `-31` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `-34` を入力します。
9. **Apply** をクリックします。
10. 始点の入力を開くため **N** を押します。
11. **X (mm)** に `-31` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `-31` を入力します。
14. **Apply** をクリックします。
15. 終点の入力を開くため **N** を押します。
16. **X (mm)** に `-31` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `-37` を入力します。
19. **Apply** をクリックします。

<details>
<summary>左穴の右端　中心 (-21, -34)　(-21, -37) → (-21, -31) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `-21` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-34` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `-21` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-37` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `-21` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-31` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>左穴の上辺　(-31, -31) → (-21, -31) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-31` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-31` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `-21` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-31` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>左穴の下辺　(-31, -37) → (-21, -37) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `-31` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-37` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `-21` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-37` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>右穴の左端　中心 (21, -34)　(21, -31) → (21, -37) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `21` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-34` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `21` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-31` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `21` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-37` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>右穴の右端　中心 (31, -34)　(31, -37) → (31, -31) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/arc.png" alt="Arc" width="23"> **Arc** をクリックします。
3. 中心の入力を開くため **N** を押します。
4. **X (mm)** に `31` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-34` を入力します。
7. **Apply** をクリックします。
8. 始点の入力を開くため **N** を押します。
9. **X (mm)** に `31` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-37` を入力します。
12. **Apply** をクリックします。
13. 終点の入力を開くため **N** を押します。
14. **X (mm)** に `31` を入力します。
15. **Tab** で次の欄へ移ります。
16. **Y (mm)** に `-31` を入力します。
17. **Apply** をクリックします。

</details>

<details>
<summary>右穴の上辺　(21, -31) → (31, -31) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `21` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-31` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `31` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-31` を入力します。
12. **Apply** をクリックします。

</details>

<details>
<summary>右穴の下辺　(21, -37) → (31, -37) の入力手順を開く</summary>

1. 右側の **Geometry** の左下の三角をクリックします。
2. 展開した <img src="../assets/icons/line.png" alt="Line" width="23"> **Line** をクリックします。
3. 始点の入力を開くため **N** を押します。
4. **X (mm)** に `21` を入力します。
5. **Tab** で次の欄へ移ります。
6. **Y (mm)** に `-37` を入力します。
7. **Apply** をクリックします。
8. 終点の入力を開くため **N** を押します。
9. **X (mm)** に `31` を入力します。
10. **Tab** で次の欄へ移ります。
11. **Y (mm)** に `-37` を入力します。
12. **Apply** をクリックします。

</details>

[![足に並ぶ2つの長穴。左右とも半円2本と横線2本の輪郭](../assets/tutorials/fan-bracket/slots.jpg)](../assets/tutorials/fan-bracket/slots.jpg)

### Pocket.2 でくり抜く

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.3` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pocket.png" alt="Pocket" width="23"> **Pocket** をクリックします。
5. **Through All** がオンなら、クリックして外します。
6. **Length** に `5` を入力します。
7. **Reverse Direction** をクリックしてオンにします。
8. **Preview** をクリックします。

> **ここで確認**　Z = 0 の下面から +Z に 5 mm 切り込むので、板厚 3 mm の足に長穴が2つ貫通します。

9. **OK** をクリックして `Pocket.2` を確定します。

## 5. 左右に三角形の補強リブを加える

左右とも YZ 平面からの距離を使います。外端から 0.5 mm 内側にリブの外面が来るよう、押し出し開始位置だけを変えます。

### Plane.2 を X = -43.5 に置く

1. ツリーで `YZ plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `YZ plane` であることを確認します。
7. **Offset** に `-43.5` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.2` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.4 を Plane.2 に描く

1. ツリーの `Plane.2` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は Y、V は Z です。黄色い矢印の根元が `(0, 0)` です。

**Profile** で次の順に折れ線を引きます。最後は始点に戻ります。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|0|3|
|2|-29|3|
|3|0|28|

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `3` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `-29` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `3` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `0` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `28` を入力します。
19. **Apply** をクリックします。
20. 点1 `(0, 3)` の近くまでポインターを動かします。
21. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

### Pad.2 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.4` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `3` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

> **ここで確認**　リブの X 範囲は -43.5 ～ -40.5 mm。底辺 29 mm、高さ 25 mm の三角形が足と縦板の両方に接します。

8. **OK** をクリックして `Pad.2` を確定します。

### Plane.3 を X = 40.5 に置く

1. ツリーで `YZ plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `YZ plane` であることを確認します。
7. **Offset** に `40.5` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.3` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.5 を Plane.3 に描く

1. ツリーの `Plane.3` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は Y、V は Z です。黄色い矢印の根元が `(0, 0)` です。

**Profile** で次の順に折れ線を引きます。最後は始点に戻ります。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|0|3|
|2|-29|3|
|3|0|28|

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `3` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `-29` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `3` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `0` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `28` を入力します。
19. **Apply** をクリックします。
20. 点1 `(0, 3)` の近くまでポインターを動かします。
21. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

### Pad.3 で厚みを付ける

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.5` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pad.png" alt="Pad" width="23"> **Pad** をクリックします。
5. **Length** に `3` を入力します。
6. **Reverse Direction** がオンならクリックして外します。
7. **Preview** をクリックします。

[![Pad.3 の Preview。左右の三角リブが足と縦板を結ぶ](../assets/tutorials/fan-bracket/web.jpg)](../assets/tutorials/fan-bracket/web.jpg)

> **ここで確認**　リブの X 範囲は 40.5 ～ 43.5 mm。底辺 29 mm、高さ 25 mm の三角形が足と縦板の両方に接します。

8. **OK** をクリックして `Pad.3` を確定します。

## 形と体積を確認する

1. 画面下部の <img src="../assets/icons/fit-all.png" alt="Fit All" width="23"> **Fit All** をクリックします。
2. 3D 画面の空白をクリックします。
3. 画面下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** をクリックします。
4. **Volume** が約 **23,888.20 mm³** になっていることを確認します。
5. **Cancel** をクリックして計測を閉じます。

> **ここで確認**　幅 88、高さ 90、足先から背面まで 47 mm。`PartBody` の加工順は `Pad.1 → EdgeFillet.1 → Pocket.1 → Pocket.2 → Pad.2 → Pad.3` です。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の **Selection** と表示される対象欄の右端をクリックします。
2. **PartBody** をクリックします。
3. **Color** をクリックします。
4. **Custom...** をクリックします。
5. 色コード欄に `#c7d4de` を入力します。RGB 形式なら赤・緑・青の順に `(199, 212, 222)` です。
6. **OK** で色を決定します。
7. メニューの **File** をクリックします。
8. **Save As…** をクリックします。
9. 保存先に冷却ファンの作業フォルダーを選びます。
10. ファイル名に `Fan Bracket.watPart` を入力します。
11. **Save** をクリックします。

ツリーの一番上が `Fan Bracket` に変わります。次の部品も同じフォルダーに保存します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|R5 で全体が丸くなる|パネルで **Clear** を押し、板の厚さ方向に向いた短辺4本だけを選びます。|
|通風口が横にずれる|`Sketch.2` で中心が `(46, 0)` か確認します。ZX 平面の X 欄は高さです。|
|長穴が抜けない|`Pocket.2` は XY 平面から +Z に削ります。**Reverse Direction** をオンにし、両端の半円の向きを確認します。|

**作図中の修正**　入力欄がまだ開いていれば **Esc** でその欄を閉じ、**N** で開き直せます。作図を確定した直後なら **Edit → Undo** を使います。**Cancel Sketch** は今のスケッチ編集全体を取り消します。

作図中の寸法が重なったら、Sketcher 下部の <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="23"> **Show Dimensions** で表示を切り替えます。平面を隠すには、ツリーの対象を選んで **Space** を押します。もう一度押すと表示に戻ります。

## 自主練習

足の板厚に対して `Pocket.2` の長さを 2 mm にしたら、貫通するでしょうか。　組立に使うファイルを変更しないよう、確認の後は **Cancel** で閉じてください。

<details>
<summary>操作と答えを見る</summary>

1. ツリーの `Pocket.2` をダブルクリックします。
2. **Length** を `2` にします。
3. **Preview** をクリックします。
4. 中ボタンと右ボタンでドラッグし、足を上から見ます。上側に 1 mm の材料が残ります。
5. **Cancel** をクリックします。

</details>

次へ → [P07 ファンフレーム](part-fan-frame.md)

4部品がそろったら [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める) へ進めます。

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
