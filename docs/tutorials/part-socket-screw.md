[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P09　六角穴付きねじを作る

**応用 ｜ Part Design ｜ Socket Screw**　主なツールは Profile・Shaft・Chamfer・Pocket です。

← [P08 羽根車](part-impeller.md)　／　次へ → [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める)

1枚の断面から軸と頭を作り、頭の外周を面取りして六角穴を掘ります。組立で位置を合わせるための簡略形状で、ねじ山は省略します。保存名は **`Socket Screw.watPart`** です。

[![完成した六角穴付きねじ。頭の外周の面取りと六角穴、先端を斜めに落とした軸](../assets/tutorials/socket-screw/complete.jpg)](../assets/tutorials/socket-screw/complete.jpg)

完成見本は **Help → Samples → Parts → Socket Screw** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 軸と頭](#1-軸と頭の半断面を回転させる) · [2 面取り](#2-頭の外周だけを面取りする) · [3 六角穴](#3-頭の正面に六角穴を掘る) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![ねじの半断面と頭の正面図。軸長28、軸径4、頭径7、頭高さ3.8、面取り0.35、六角穴の対辺3と深さ2.2](../assets/tutorials/socket-screw/drawing.svg)](../assets/tutorials/socket-screw/drawing.svg)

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

## 1. 軸と頭の半断面を回転させる

組立で板に当たる頭の座面を Z = 0 に置きます。軸は負側へ 28 mm、頭は正側へ 3.8 mm 伸びます。ZX 平面で X 欄は軸方向の Z、Y 欄は中心からの半径です。

### Sketch.1 を ZX plane に描く

1. ツリーの `ZX plane` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は Z、V は X です。黄色い矢印の根元が `(0, 0)` です。

画面下の <img src="../assets/icons/auto-constraints.png" alt="Auto Constraints" width="22"> **Auto Constraints** がオフのときは、クリックしてオンにしておきます。始点へ戻る操作で使います。

**Profile** で次の順に折れ線を引きます。表の1行が1点です。最後は始点をクリックして閉じます。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|-28|0|
|2|-28|1.6|
|3|-27.6|2|
|4|0|2|
|5|0|3.5|
|6|3.8|3.5|
|7|3.8|0|

点3は先端の斜めの線の終点です。数値を入力している間にポインターがずれても、**Apply** で座標欄の値が使われます。

[![軸の先端の点3に (−27.6, 2) を入れた Numeric Input](../assets/tutorials/socket-screw/input.jpg)](../assets/tutorials/socket-screw/input.jpg)

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `-28` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `-28` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `1.6` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `-27.6` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `2` を入力します。
19. **Apply** をクリックします。
20. 点4の入力を開くため **N** を押します。
21. **X (mm)** に `0` を入力します。
22. **Tab** で次の欄へ移ります。
23. **Y (mm)** に `2` を入力します。
24. **Apply** をクリックします。
25. 点5の入力を開くため **N** を押します。
26. **X (mm)** に `0` を入力します。
27. **Tab** で次の欄へ移ります。
28. **Y (mm)** に `3.5` を入力します。
29. **Apply** をクリックします。
30. 点6の入力を開くため **N** を押します。
31. **X (mm)** に `3.8` を入力します。
32. **Tab** で次の欄へ移ります。
33. **Y (mm)** に `3.5` を入力します。
34. **Apply** をクリックします。
35. 点7の入力を開くため **N** を押します。
36. **X (mm)** に `3.8` を入力します。
37. **Tab** で次の欄へ移ります。
38. **Y (mm)** に `0` を入力します。
39. **Apply** をクリックします。
40. 点1 `(-28, 0)` の近くまでポインターを動かします。
41. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

[![Sketch.1 の閉じた半断面。軸先の斜めの線、右端の段、中心軸上の底辺を確認](../assets/tutorials/socket-screw/profile.jpg)](../assets/tutorials/socket-screw/profile.jpg)

### Shaft.1 で一回転させる

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.1` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/shaft.png" alt="Shaft" width="23"> **Shaft** をクリックします。
5. 下側の **Axis** にある **Selection** を右クリックします。
6. **Z Axis** をクリックします。
7. **Angle** に `360` を入力します。
8. **Reverse Direction** がオンならクリックして外します。
9. **Preview** をクリックします。

[![Z Axis を指定した Shaft.1 の Preview。頭は左側、ねじ先は右側](../assets/tutorials/socket-screw/turn.jpg)](../assets/tutorials/socket-screw/turn.jpg)

> **ここで確認**　Ø4 の軸の一端に Ø7 の頭が付き、反対側の先端だけ少し細くなります。

10. **OK** をクリックして `Shaft.1` を確定します。

## 2. 頭の外周だけを面取りする

ねじ頭を正面から見て、一番手前の円を選びます。軸との段差がある座面は組立の基準として残します。

1. 3D 画面の空白をクリックします。
2. 下部の **Selection** をクリックします。
3. **Edge** をクリックします。
4. 中ボタンと右ボタンを押しながらドラッグし、太い頭の平らな面が見える向きにします。
5. 右側の **Dress-Up Features** の左下の三角をクリックします。
6. 展開した <img src="../assets/icons/chamfer.png" alt="Chamfer" width="23"> **Chamfer** をクリックします。
7. 頭の先端 Z = 3.8 mm にある Ø7 の円周をクリックします。
8. **Mode** をクリックします。
9. **Length 1 / Angle** をクリックします。
10. **Length 1** に `0.35` を入力します。
11. **Angle** に `45` を入力します。

[![Chamfer.1 の選択。オレンジの円周は頭の外側の1本だけ](../assets/tutorials/socket-screw/chamfer.jpg)](../assets/tutorials/socket-screw/chamfer.jpg)

12. **Preview** をクリックします。
13. 頭の縁に細い斜面ができたら **OK** をクリックします。
14. 下部の **Selection** をクリックします。
15. **All** をクリックします。

## 3. 頭の正面に六角穴を掘る

頭の上面と同じ位置に平面を作ります。六角形の向かい合う平らな辺どうしを 3 mm 離すため、上辺の Y は 1.5、下辺は −1.5 にします。六角形は非常に小さいため、頭が画面いっぱいになるまでホイールで拡大しておくと、最後に点1が選びやすくなります。

### Plane.1 を Z = 3.8 に置く

1. ツリーで `XY plane` をクリックします。
2. 右側の **Reference Geometry** の左下の三角をクリックします。
3. 展開した <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** をクリックします。
4. **Type** 欄の右端の矢印をクリックします。
5. **Offset from plane** をクリックします。
6. **Plane** が `XY plane` であることを確認します。
7. **Offset** に `3.8` を入力します。
8. **Reverse direction** がオンならクリックして外します。
9. **Repeat** がオンならクリックして外します。
10. **Preview** をクリックします。

11. **OK** をクリックします。
12. ツリーで `PartBody` に下線がなければ、`PartBody` を右クリックします。
13. メニューを開いた場合は **Define In Work Object** をクリックします。
14. `Plane.1` が見えなければ `ShapeSet.1` 左の三角をクリックします。

### Sketch.2 を Plane.1 に描く

1. ツリーの `Plane.1` をクリックします。
2. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** をクリックします。

この平面では H は X、V は Y です。黄色い矢印の根元が `(0, 0)` です。

**Profile** で次の順に折れ線を引きます。最後は始点に戻ります。

|点|X (mm)|Y (mm)|
|---|---:|---:|
|1|1.732051|0|
|2|0.866025|1.5|
|3|-0.866025|1.5|
|4|-1.732051|0|
|5|-0.866025|-1.5|
|6|0.866025|-1.5|

3. 右側の **Geometry** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/profile.png" alt="Profile" width="23"> **Profile** をクリックします。
5. 点1の入力を開くため **N** を押します。
6. **X (mm)** に `1.732051` を入力します。
7. **Tab** で次の欄へ移ります。
8. **Y (mm)** に `0` を入力します。
9. **Apply** をクリックします。
10. 点2の入力を開くため **N** を押します。
11. **X (mm)** に `0.866025` を入力します。
12. **Tab** で次の欄へ移ります。
13. **Y (mm)** に `1.5` を入力します。
14. **Apply** をクリックします。
15. 点3の入力を開くため **N** を押します。
16. **X (mm)** に `-0.866025` を入力します。
17. **Tab** で次の欄へ移ります。
18. **Y (mm)** に `1.5` を入力します。
19. **Apply** をクリックします。
20. 点4の入力を開くため **N** を押します。
21. **X (mm)** に `-1.732051` を入力します。
22. **Tab** で次の欄へ移ります。
23. **Y (mm)** に `0` を入力します。
24. **Apply** をクリックします。
25. 点5の入力を開くため **N** を押します。
26. **X (mm)** に `-0.866025` を入力します。
27. **Tab** で次の欄へ移ります。
28. **Y (mm)** に `-1.5` を入力します。
29. **Apply** をクリックします。
30. 点6の入力を開くため **N** を押します。
31. **X (mm)** に `0.866025` を入力します。
32. **Tab** で次の欄へ移ります。
33. **Y (mm)** に `-1.5` を入力します。
34. **Apply** をクリックします。
35. 点1 `(1.732051, 0)` の近くまでポインターを動かします。
36. **Shift** を離したまま、水色の二重丸と `Click to close the profile.` が出たら、点1をクリックして閉じます。

[![頭の中心を囲む六角形。上下の辺は水平で左右に頂点がある](../assets/tutorials/socket-screw/hex.jpg)](../assets/tutorials/socket-screw/hex.jpg)

### Pocket.1 でくり抜く

1. 右側の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="23"> **Exit Sketcher** をクリックします。
2. ツリーで `Sketch.2` が選択されていることを確認します。
3. 右側の **Sketch-Based Features** の左下の三角をクリックします。
4. 展開した <img src="../assets/icons/pocket.png" alt="Pocket" width="23"> **Pocket** をクリックします。
5. **Through All** がオンなら、クリックして外します。
6. **Length** に `2.2` を入力します。
7. **Reverse Direction** がオンならクリックして外します。
8. **Preview** をクリックします。

[![Pocket.1 の Preview。六角形を頭の奥へ 2.2 mm 掘ったところ](../assets/tutorials/socket-screw/socket.jpg)](../assets/tutorials/socket-screw/socket.jpg)

> **ここで確認**　外側から −Z 方向へ 2.2 mm 削ります。穴の底は Z = 1.6 mm です。

9. **OK** をクリックして `Pocket.1` を確定します。

## 形と体積を確認する

1. 画面下部の <img src="../assets/icons/fit-all.png" alt="Fit All" width="23"> **Fit All** をクリックします。
2. 3D 画面の空白をクリックします。
3. 画面下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** をクリックします。
4. **Volume** が約 **478.71 mm³** になっていることを確認します。
5. **Cancel** をクリックして計測を閉じます。

> **ここで確認**　`PartBody` 内の順番は `Shaft.1 → Chamfer.1 → Pocket.1` です。軸長は 28 mm、頭も含めた全長は 31.8 mm です。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の **Selection** と表示される対象欄の右端をクリックします。
2. **PartBody** をクリックします。
3. **Color** をクリックします。
4. **Custom...** をクリックします。
5. 色コード欄に `#95a7b6` を入力します。RGB 形式なら赤・緑・青の順に `(149, 167, 182)` です。
6. **OK** で色を決定します。
7. メニューの **File** をクリックします。
8. **Save As…** をクリックします。
9. 保存先に冷却ファンの作業フォルダーを選びます。
10. ファイル名に `Socket Screw.watPart` を入力します。
11. **Save** をクリックします。

ツリーの一番上が `Socket Screw` に変わります。組立ではこのファイルを4回挿入します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|軸が太すぎる|回転断面の Y に半径を使います。軸では 2、頭では 3.5 です。|
|面取りの選択が見えない|部品を回転し、頭の一番外側で平らな面と外周が交わる円を選びます。|
|六角穴が貫通する|`Pocket.1` の **Through All** を外し、長さに `2.2` を入れます。|

**作図中の修正**　入力欄がまだ開いていれば **Esc** でその欄を閉じ、**N** で開き直せます。作図を確定した直後なら **Edit → Undo** を使います。**Cancel Sketch** は今のスケッチ編集全体を取り消します。

作図中の寸法が重なったら、Sketcher 下部の <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="23"> **Show Dimensions** で表示を切り替えます。平面を隠すには、ツリーの対象を選んで **Space** を押します。もう一度押すと表示に戻ります。

## 自主練習

頭の底に 1 mm の厚みを残すには穴を何 mm 掘ればよいでしょうか。　組立に使うファイルを変更しないよう、確認の後は **Cancel** で閉じてください。

<details>
<summary>操作と答えを見る</summary>

1. `Pocket.1` をダブルクリックします。
2. **Length** に `2.8` を入力します。
3. **Preview** をクリックします。
4. 頭の高さ 3.8 − 深さ 2.8 = 1 mm となります。
5. **Cancel** をクリックします。

</details>

次へ → [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
