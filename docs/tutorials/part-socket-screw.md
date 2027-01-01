[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P09　六角穴付きねじを作る

**応用 ｜ Part Design ｜ Socket Screw**　主なツールは Profile・Shaft・Chamfer・Pocket です。

← [P08 羽根車](part-impeller.md)　／　次へ → [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める)

1枚の断面から軸と頭を作り、頭の外周を面取りして六角穴を掘ります。組立で位置を合わせるための簡略形状で、ねじ山は省略します。保存名は **`Socket Screw.watPart`** です。

[![完成した六角穴付きねじ。頭の外周の面取りと六角穴、先端を斜めに落とした軸](../assets/tutorials/socket-screw/complete.jpg)](../assets/tutorials/socket-screw/complete.jpg)

完成見本は **Help → Samples → Parts → Socket Screw** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 軸と頭](#1-軸と頭の半断面を回転させる) · [2 面取り](#2-頭の外周だけを面取りする) · [3 六角穴](#3-頭の正面に六角穴を掘る) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![ねじの半断面と頭の正面図。軸長28、軸径4、頭径7、頭高さ3.8、面取り0.35、六角穴の対辺3と深さ2.2](../assets/tutorials/socket-screw/drawing.svg)](../assets/tutorials/socket-screw/drawing.svg)

## 白紙から始める

1. **File → New Part** を選び、ツリーの `PartBody` の下線を確認します。組立で使う部品は同じ作業フォルダに保存します。
2. スケッチは平面を選んで <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** を開きます。必要な作図ツールは、右端の作図アイコンの三角から選べます。
3. マウスで概形を描き、選択を解除して <img src="../assets/icons/dimension.png" alt="Dimension" width="23"> **Dimension** で寸法線を置きます。数字をダブルクリックして表の値に合わせます。単位は長さが mm、角度が ° です。

[寸法の入れ方](README.md#概形を描いて寸法を入れる)　｜　表の **H、V** はスケッチ原点からの横・縦の寸法です。点を選んで上下に水平寸法、左右に垂直寸法を置きます。原点上は吸着、軸上は点と軸の **Coincidence** で合わせます。すでに決まった寸法は赤い括弧になるので、重ねて入れる必要はありません。

## 1. 軸と頭の半断面を回転させる

1. **ZX plane** で `Sketch.1` を開きます。H が軸方向 Z、V が半径方向 X です。
2. <img src="../assets/icons/profile.png" width="23" alt="Profile"> **Profile** で軸先から頭へ、下表の順にクリックします。先端の小さな斜辺は拡大し、Shift を押してグリッド吸着を避けます。最後は Shift を離して点 1 に吸着させ、断面を閉じます。

| 点 | H | V | 位置 |
|---|---:|---:|---|
| 1 | −28 | 0 | 先端の中心 |
| 2 | −28 | 1.6 | 先端の縁 |
| 3 | −27.6 | 2 | 斜辺の終わり |
| 4 | 0 | 2 | 軸と座面の境目 |
| 5 | 0 | 3.5 | 座面の外側 |
| 6 | 3.8 | 3.5 | 頭の前端 |
| 7 | 3.8 | 0 | 頭の中心 |

3. **Constraints** で 7–1 を H 軸に、4–5 を V 軸に **Coincidence** で合わせます。1–2 と 6–7 は垂直、3–4 と 5–6 は水平です。
4. **Dimension** で点 1、3、6 に H、点 2、3、6 に V を付けて表の値にします。軸に使う値は半径 `2`、頭は半径 `3.5` です。

[![Sketch.1 の閉じた半断面。軸先の斜めの線、右端の段、中心軸上の底辺を確認](../assets/tutorials/socket-screw/profile.jpg)](../assets/tutorials/socket-screw/profile.jpg)

5. **Exit Sketcher** で戻り <img src="../assets/icons/shaft.png" alt="Shaft" width="23"> **Shaft** を開きます。**Axis** の **Selection** を右クリックして **Z Axis** にし、**Angle** を `360` にします。
6. **Preview** で Ø4 の軸と Ø7 の頭ができ、軸先だけが少し細くなったら **OK** を押します。

[![Z Axis を指定した Shaft.1 の Preview。頭は左側、ねじ先は右側](../assets/tutorials/socket-screw/turn.jpg)](../assets/tutorials/socket-screw/turn.jpg)

## 2. 頭の外周だけを面取りする

1. 3D 画面の空白から左ドラッグし、ねじの頭を手前に向けます。
2. 右の **Dress-Up Features** から <img src="../assets/icons/chamfer.png" alt="Chamfer" width="23"> **Chamfer** を開き、頭の一番手前、Z = 3.8 の円周だけをクリックします。座面は組立用に残します。
3. **Mode** を **Length 1 / Angle** にし、**Length 1** に `0.35`、**Angle** に `45` を入れます。**Preview** で縁に細い斜面ができたら **OK** を押します。

[![Chamfer.1 の選択。オレンジの円周は頭の外側の1本だけ](../assets/tutorials/socket-screw/chamfer.jpg)](../assets/tutorials/socket-screw/chamfer.jpg)

## 3. 頭の正面に六角穴を掘る

1. **XY plane** から **Reference Geometry → Plane** を開き、**Offset from plane** で **Offset** を `3.8` にします。**Preview** で頭の前面と重なることを確認して確定します。
2. `PartBody` に下線がなければ右クリックで **Define In Work Object** を選びます。`ShapeSet.1` の `Plane.1` にスケッチを開き、頭を拡大します。
3. **Profile** で右端から反時計回りに6点をクリックし、始点に吸着させます。点が密集するので、小さな辺は Shift を押しながら描き、最後の吸着では離します。

| 点 | H | V |
|---|---:|---:|
| 1　右 | 1.732051 | 0 |
| 2　右上 | 0.866025 | 1.5 |
| 3　左上 | −0.866025 | 1.5 |
| 4　左 | −1.732051 | 0 |
| 5　左下 | −0.866025 | −1.5 |
| 6　右下 | 0.866025 | −1.5 |

![右端から反時計回りの6頂点と、上下の辺に入れる垂直寸法](figures/hex.svg)

4. 2–3 と 5–6 に **Horizontal**、点 1 と 4 にそれぞれ H 軸との **Coincidence** を付けます。
5. **Dimension** で上辺と下辺の位置を決めます。点 2 の V を `1.5`、点 5 の V を `-1.5` にすると対辺間隔が 3 になります。各点の H を表に合わせます。

[![頭の中心を囲む六角形。上下の辺は水平で左右に頂点がある](../assets/tutorials/socket-screw/hex.jpg)](../assets/tutorials/socket-screw/hex.jpg)

**自由度の確認**　対辺だけを決めると左右の頂点はまだ動きます。白い辺が残る場合は、六角形が中心からずれていないか、左右の張り出しが等しいかを見直します。

6. スケッチを抜け、**Pocket** の **First Limit → Type** を **Length**、長さを `2.2` にします。**Reverse Direction** はオフです。
7. **Preview** で −Z 側へ切り込み、穴の底が Z = 1.6 に残ったら、**OK** を押します。

## 形と体積を確認する

1. 3D の空白をクリックし、下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** を開きます。
2. **Volume** が約 **478.71 mm³** に近いか確認し、**Cancel** で閉じます。 同梱部品の値が目安です。差が大きいときは、スケッチで白いままの線の位置や加工の向きを見直します。

> **ここで確認**　`PartBody` 内の順番は `Shaft.1 → Chamfer.1 → Pocket.1` です。軸長は 28 mm、頭も含めた全長は 31.8 mm です。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の対象欄を **PartBody** にして **Color → Custom...** を開きます。
2. 色コード欄に `#95a7b6` を入力します。RGB 形式なら赤・緑・青の順に `(149, 167, 182)` です。
3. **OK** で色を決定し、**File → Save As…** で作業フォルダに `Socket Screw.watPart` として保存します。

ツリーの一番上が `Socket Screw` に変わります。組立ではこのファイルを4回挿入します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|軸が太すぎる|回転断面の V に半径を使います。軸では 2、頭では 3.5 です。|
|面取りの選択が見えない|部品を回転し、頭の一番外側で平らな面と外周が交わる円を選びます。|
|六角穴が貫通する|`Pocket.1` の **First Limit → Type** を **Length** にし、長さに `2.2` を入れます。|

**作図中の修正**　**Select / Edit** で空白から左ドラッグすると、枠に完全に入った図形、寸法の数字、拘束記号を選べます。まとめて Delete し、必要なら **Edit → Undo** で戻せます。線や円と一緒に関連する拘束や寸法も消える点に注意してください。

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

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
