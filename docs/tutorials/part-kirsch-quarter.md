[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P05　円孔板の 1/4 対称モデルを作る

**初級｜Part Design · Kirsch Plate Quarter**　白紙から全板の右上 1/4 を作ります。左下の角から半径 5 mm の円弧を切り欠き、左と下に対称条件を与える面を残します。全板のファイルは使いません。S03 で解析に使うファイル名は `KirschPlateQuarter.watPart` です。

[![完成した1/4 板。左下に円弧の切り欠きと材料名](../assets/tutorials/kirsch-quarter/complete.jpg)](../assets/tutorials/kirsch-quarter/complete.jpg)

[1 寸法](#1-原点と板厚を図で確認する) · [2 基準平面](#2-白紙から底面の基準を作る) · [3 矩形](#3-原点を左下にして板を描く) · [4 押し出し](#4-1-mm-押し出す) · [5 円](#5-左下の角を中心に円を描く) · [6 切り欠き](#6-下から上へ貫通させる) · [7 材料](#7-引張試験片の材料を設定する) · [8 保存](#8-部品を保存する)

## 1. 原点と板厚を図で確認する

[P04 の全板](part-kirsch-plate.md) を穴の中心で十字に切ったところを想像してください。右上の区画は X = 0 ～ 100、Y = 0 ～ 50 mm です。穴の中心は左下の角と重なります。幅と長さは半分になりますが、**板厚と穴の半径は変えません**。

![1/4 板の下辺100、左辺50、隅のR5と、Z方向の断面寸法](../assets/tutorials/kirsch-quarter/dimensions.svg)

解析では板厚の中央を Z = 0 として応力を読みます。そこで、底面を置く平面を **XY plane より 0.5 mm 下**に作り、そこから 1 mm 上へ押し出します。

## 2. 白紙から底面の基準を作る

1. WATCAD のメニューバーで **File** をクリックします。
2. **New Part** をクリックします。左上に基準平面と `PartBody` が並びます。
3. ツリーの **XY plane** をクリックします。
4. 右端の **Reference Geometry** グループでアイコンの左下の三角をクリックします。初回は青い平面の絵です。
5. <img src="../assets/icons/plane.png" width="25" alt="Plane"> **Plane** をクリックします。**Type** が **Offset from plane**、**Plane** が **XY plane** であることを確認します。
6. **Offset** 欄の値を `-0.5` に置き換えます。**Reverse direction** はオフにします。
7. **Preview** をクリックします。下向きの矢印と `-0.5 mm` が現れます。

[![XY plane からマイナス0.5 mmに平面を作る](../assets/tutorials/kirsch-quarter/plane.jpg)](../assets/tutorials/kirsch-quarter/plane.jpg)

8. **OK** をクリックします。新しくできた `ShapeSet.1` の下に `Plane.1` が入ります。
9. ツリーの **PartBody** を右クリックします。
10. **Define In Work Object** をクリックします。すでに **PartBody** に下線があり項目を押せない場合は、メニューの外をクリックして閉じます。
11. `ShapeSet.1` が閉じている場合は左の三角をクリックして開きます。
12. 中の **Plane.1** をクリックします。これからスケッチを置く平面です。

[![PartBodyを作図先にし、ShapeSet.1内のPlane.1を選択](../assets/tutorials/kirsch-quarter/support.jpg)](../assets/tutorials/kirsch-quarter/support.jpg)

## 3. 原点を左下にして板を描く

1. 右端の <img src="../assets/icons/sketch.png" width="25" alt="Sketch"> **Sketch** をクリックします。黄色の H の矢印が右、V が上を向きます。
2. 右側の **Select** の下にある作図アイコンの左下の三角をクリックします。初回の絵は <img src="../assets/icons/line.png" width="25" alt="Line"> **Line** です。
3. <img src="../assets/icons/rectangle.png" width="25" alt="Rectangle"> **Rectangle** を **1 回**クリックします。
4. 図の上はクリックせずに **N** キーを押します。右の <img src="../assets/icons/numeric.png" width="25" alt="Numeric Input"> **Numeric Input** でも入力欄を開けます。
5. **X (mm)** の値を `0` に置き換えます。
6. **Tab** キーで **Y (mm)** に移り、`0` と入力します。
7. **Apply** をクリックします。始点が原点に重なります。
8. 最初の角より**右上**にポインターを動かし、仮の長方形が見えたら、クリックせずに **N** キーを押します。
9. **Width (mm)** に `100` を入力します。
10. **Tab** キーで **Height (mm)** に移り、`50` を入力します。
11. **Apply** をクリックします。

| 1 回目の N で決める左下の角 | 2 回目の N で決める大きさ |
|---|---|
| [![始点は0, 0](../assets/tutorials/kirsch-quarter/origin.jpg)](../assets/tutorials/kirsch-quarter/origin.jpg) | [![Width 100、Height 50](../assets/tutorials/kirsch-quarter/size.jpg)](../assets/tutorials/kirsch-quarter/size.jpg) |

12. 画面下の <img src="../assets/icons/fit-all.png" width="25" alt="Fit All"> **Fit All** をクリックします。黄色の矢印の根元が長方形の左下にあります。縦の寸法 50 は後で板幅を変えるために使います。

[![確定した矩形の位置と横・縦の寸法](../assets/tutorials/kirsch-quarter/profile.jpg)](../assets/tutorials/kirsch-quarter/profile.jpg)

## 4. 1 mm 押し出す

1. 右下の <img src="../assets/icons/exit.png" width="25" alt="Exit Sketcher"> **Exit Sketcher** をクリックします。`Sketch.1` が選択されて立体表示へ戻ります。
2. 右端の **Sketch** の下にある加工アイコンの左下の三角をクリックします。
3. <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** をクリックします。**Selection** が `Sketch.1`、**Target body** が `PartBody` になっています。
4. **Length** に `1` を入力します。**Reverse Direction** はオフのままにします。
5. **Preview** をクリックします。平面の上に薄い板ができます。

[![Plane.1を起点にLength 1 mmでPadをプレビュー](../assets/tutorials/kirsch-quarter/pad.jpg)](../assets/tutorials/kirsch-quarter/pad.jpg)

6. **OK** をクリックします。ツリーに `Pad.1` ができます。
7. 下端の **Fit All** をクリックします。

## 5. 左下の角を中心に円を描く

半径 5 mm の円を丸ごと描きます。板と重なるのは円の 1/4 だけなので、次の Pocket でちょうど 90° の切り欠きになります。

1. ツリーの `ShapeSet.1` の中で、先ほどの **Plane.1** をクリックします。板の底面の位置です。
2. 右端の **Sketch** をクリックします。
3. 右端の作図アイコンの左下の三角をクリックします。先ほど使った **Rectangle** の絵が目印です。
4. <img src="../assets/icons/circle.png" width="25" alt="Circle"> **Circle** を **1 回**クリックします。
5. 図をクリックせず **N** キーを押します。
6. **X (mm)** に `0` を入力します。
7. **Tab** キーで **Y (mm)** に移り、`0` を入力します。
8. **Apply** をクリックし、中心を決めます。
9. ポインターを中心から右へ少し離し、仮の円が見えたら、クリックせずに **N** キーを押します。
10. **Diameter (mm)** に `10` を入力します。半径はこの半分の 5 mm です。
11. **Apply** をクリックします。

| 円の中心 | 円の直径 |
|---|---|
| [![中心のXとYはいずれも0](../assets/tutorials/kirsch-quarter/center.jpg)](../assets/tutorials/kirsch-quarter/center.jpg) | [![Diameter 10 mmを指定](../assets/tutorials/kirsch-quarter/diameter.jpg)](../assets/tutorials/kirsch-quarter/diameter.jpg) |

12. 下端の **Fit All** をクリックします。円が拡大され、中心と直径寸法を確認できます。

[![板の角を中心にした直径10 mmの円](../assets/tutorials/kirsch-quarter/circle.jpg)](../assets/tutorials/kirsch-quarter/circle.jpg)

## 6. 下から上へ貫通させる

1. **Exit Sketcher** をクリックします。`Sketch.2` が選択されています。
2. 右端で **Pad** の左下の三角をクリックします。
3. <img src="../assets/icons/pocket.png" width="25" alt="Pocket"> **Pocket** をクリックします。**Selection** が `Sketch.2` かを確認します。
4. **Through All** にチェックを入れます。**Length** がグレーになります。
5. **Reverse Direction** を 1 回クリックしてオンにします。今回は板の底から +Z に向かって削ります。
6. **Preview** をクリックします。板の角が円弧に変わります。

[![Through All と Reverse Direction が両方オンの Pocket](../assets/tutorials/kirsch-quarter/pocket.jpg)](../assets/tutorials/kirsch-quarter/pocket.jpg)

7. **OK** をクリックします。`PartBody` に `Pad.1` と `Pocket.1` が並びます。
8. 下端の **Fit All** をクリックします。

## 7. 引張試験片の材料を設定する

1. 下端の <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. **Metals** の **SS400** をクリックし、物性の入力を始めます。
3. **Name** を `Elastic steel · 210 GPa` に置き換えます。
4. **Young's Modulus (GPa)** に `210` を入力します。密度 **7,850 kg/m³** とポアソン比 **0.30** はそのままです。

[![SS400のプリセットをもとに部品のヤング率を210 GPaへ変更](../assets/tutorials/kirsch-quarter/material.jpg)](../assets/tutorials/kirsch-quarter/material.jpg)

5. **OK** をクリックします。ツリーの材料名の横に **Modified** が付きます。変更はこの部品だけに保存されます。

## 8. 部品を保存する

1. **File** をクリックします。
2. **Save** をクリックします。
3. 保存先に作業用フォルダを選びます。
4. ファイル名を `KirschPlateQuarter.watPart` にします。拡張子が付いている場合は名前の部分だけを変更します。
5. 保存ダイアログの **Save** をクリックします。タブから未保存の `*` が消えます。

**完成チェック**　左下の角が滑らかな 1/4 円になり、X = 0 と Y = 0 に平らな側面が残ります。体積は 100 × 50 × 1 − π × 5² × 1 ÷ 4 ≈ **4,980.365 mm³** です。 [計測](../manual/measure.md)でも確認できます。

タブを開いたまま [S03 1/4 板の対称条件を設定する](analysis-kirsch-quarter.md#解析を始める) に進みます。完成例を見たい場合は **Help** → **Samples** の **Parts** で **Kirsch Plate Quarter** を選びます。

## うまくいかないとき

| 状態 | 確認すること |
|---|---|
| **Pad** を使えない | `PartBody` に下線があるかを確認します。`ShapeSet.1` が作図先なら、`PartBody` を右クリックして **Define In Work Object** を選びます。 |
| 穴が板の中央にある | `Pad.1` の下の `Sketch.1` で、矩形の最初の角が (0, 0) か確認します。`Sketch.2` の円の中心は (0, 0) です。 |
| **Pocket** のプレビューで削れない | `Sketch.2` が `Plane.1` 上なら、**Reverse Direction** をオンにします。板の上面に描いた場合は向きが逆になります。 |
| 板厚の中央が Z = 0 に来ない | `Plane.1` をダブルクリックして **Offset** の符号を見ます。`-0.5`、**Reverse direction** オフで下に置きます。 |

## 練習　解析に使う板幅を考える

全板の幅を 120 mm に変更したい場合、1/4 板のどの寸法をいくつにしますか。

<details>
<summary>答えと考え方</summary>

`Pad.1` の下にある `Sketch.1` の縦寸法を 50 から **60 mm** にします。全板の幅の半分です。板厚は 1 mm、穴は直径 10 mm のままです。続けて解析する場合は、まず元の 50 mm のままで計算します。

</details>

[← P04 Kirsch Plate](part-kirsch-plate.md) · [次の部品 P06 Fan Bracket →](part-fan-bracket.md) · [この板を解析する S03 →](analysis-kirsch-quarter.md#解析を始める)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
