[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P04　中央に穴のある引張試験片を作る

**初級｜Part Design · Kirsch Plate**　白紙から長さ 200 mm、幅 100 mm、厚さ 1 mm の板を作り、中心に直径 10 mm の貫通穴を開けます。S02 で解析に使うファイル名は `KirschPlate.watPart` です。

[![完成した全板。中心に貫通穴と材料名](../assets/tutorials/kirsch-plate/complete.jpg)](../assets/tutorials/kirsch-plate/complete.jpg)

[1 寸法](#1-原点と板厚を図で確認する) · [2 基準平面](#2-白紙から底面の基準を作る) · [3 矩形](#3-原点を中心にして板を描く) · [4 押し出し](#4-1-mm-押し出す) · [5 円](#5-板の中央に円を描く) · [6 貫通穴](#6-下から上へ貫通させる) · [7 材料](#7-引張試験片の材料を設定する) · [8 保存](#8-部品を保存する)

## 1. 原点と板厚を図で確認する

原点を穴の中心に置きます。長さの半分は 100 mm、幅の半分は 50 mm です。左下の角を **X = −100、Y = −50 mm** に置くと、右上が X = 100、Y = 50 mm になります。

![全板の始点、幅200、高さ100、中心の直径10と、Z方向の断面寸法](../assets/tutorials/kirsch-plate/dimensions.svg)

解析では板厚の中央を Z = 0 として応力を読みます。そこで、底面を置く平面を **XY plane より 0.5 mm 下**に作り、そこから 1 mm 上へ押し出します。

## 2. 白紙から底面の基準を作る

1. WATCAD のメニューバーで **File** をクリックします。
2. **New Part** をクリックします。左上に基準平面と `PartBody` が並びます。
3. ツリーの **XY plane** をクリックします。
4. 右端の **Reference Geometry** グループでアイコンの左下の三角をクリックします。初回は青い平面の絵です。
5. <img src="../assets/icons/plane.png" width="25" alt="Plane"> **Plane** をクリックします。**Type** が **Offset from plane**、**Plane** が **XY plane** であることを確認します。
6. **Offset** 欄の値を `-0.5` に置き換えます。**Reverse direction** はオフにします。
7. **Preview** をクリックします。下向きの矢印と `-0.5 mm` が現れます。

[![XY plane からマイナス0.5 mmに平面を作る](../assets/tutorials/kirsch-plate/plane.jpg)](../assets/tutorials/kirsch-plate/plane.jpg)

8. **OK** をクリックします。新しくできた `ShapeSet.1` の下に `Plane.1` が入ります。
9. ツリーの **PartBody** を右クリックします。
10. **Define In Work Object** をクリックします。すでに **PartBody** に下線があり項目を押せない場合は、メニューの外をクリックして閉じます。
11. `ShapeSet.1` が閉じている場合は左の三角をクリックして開きます。
12. 中の **Plane.1** をクリックします。これからスケッチを置く平面です。

[![PartBodyを作図先にし、ShapeSet.1内のPlane.1を選択](../assets/tutorials/kirsch-plate/support.jpg)](../assets/tutorials/kirsch-plate/support.jpg)

## 3. 原点を中心にして板を描く

1. 右端の <img src="../assets/icons/sketch.png" width="25" alt="Sketch"> **Sketch** をクリックします。黄色の H の矢印が右、V が上を向きます。
2. 右側の **Select** の下にある作図アイコンの左下の三角をクリックします。初回の絵は <img src="../assets/icons/line.png" width="25" alt="Line"> **Line** です。
3. <img src="../assets/icons/rectangle.png" width="25" alt="Rectangle"> **Rectangle** を **1 回**クリックします。
4. ポインターを中央へ置いてホイールを縮小方向に回し、左下に余白を作ります。寸法は数値で指定するので、倍率は任意です。
5. 図の上はクリックせずに **N** キーを押します。右の <img src="../assets/icons/numeric.png" width="25" alt="Numeric Input"> **Numeric Input** でも入力欄を開けます。
6. **X (mm)** の値を `-100` に置き換えます。
7. **Tab** キーで **Y (mm)** に移り、`-50` と入力します。
8. **Apply** をクリックします。最初の角が原点の左下に決まります。
9. 最初の角より**右上**にポインターを動かし、仮の長方形が見えたら、クリックせずに **N** キーを押します。
10. **Width (mm)** に `200` を入力します。
11. **Tab** キーで **Height (mm)** に移り、`100` を入力します。
12. **Apply** をクリックします。

| 1 回目の N で決める左下の角 | 2 回目の N で決める大きさ |
|---|---|
| [![始点は−100, −50](../assets/tutorials/kirsch-plate/origin.jpg)](../assets/tutorials/kirsch-plate/origin.jpg) | [![Width 200、Height 100](../assets/tutorials/kirsch-plate/size.jpg)](../assets/tutorials/kirsch-plate/size.jpg) |

13. 画面下の <img src="../assets/icons/fit-all.png" width="25" alt="Fit All"> **Fit All** をクリックします。黄色の矢印の根元が長方形の中央にあれば成功です。

[![確定した矩形の位置と横・縦の寸法](../assets/tutorials/kirsch-plate/profile.jpg)](../assets/tutorials/kirsch-plate/profile.jpg)

## 4. 1 mm 押し出す

1. 右下の <img src="../assets/icons/exit.png" width="25" alt="Exit Sketcher"> **Exit Sketcher** をクリックします。`Sketch.1` が選択されて立体表示へ戻ります。
2. 右端の **Sketch** の下にある加工アイコンの左下の三角をクリックします。
3. <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** をクリックします。**Selection** が `Sketch.1`、**Target body** が `PartBody` になっています。
4. **Length** に `1` を入力します。**Reverse Direction** はオフのままにします。
5. **Preview** をクリックします。平面の上に薄い板ができます。

[![Plane.1を起点にLength 1 mmでPadをプレビュー](../assets/tutorials/kirsch-plate/pad.jpg)](../assets/tutorials/kirsch-plate/pad.jpg)

6. **OK** をクリックします。ツリーに `Pad.1` ができます。
7. 下端の **Fit All** をクリックします。

## 5. 板の中央に円を描く

穴を板の中央に置くため、矩形と同じ座標系を使います。中心は X = 0、Y = 0 mm です。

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
| [![中心のXとYはいずれも0](../assets/tutorials/kirsch-plate/center.jpg)](../assets/tutorials/kirsch-plate/center.jpg) | [![Diameter 10 mmを指定](../assets/tutorials/kirsch-plate/diameter.jpg)](../assets/tutorials/kirsch-plate/diameter.jpg) |

12. 下端の **Fit All** をクリックします。円が拡大され、中心と直径寸法を確認できます。

[![原点を中心にした直径10 mmの円](../assets/tutorials/kirsch-plate/circle.jpg)](../assets/tutorials/kirsch-plate/circle.jpg)

## 6. 下から上へ貫通させる

1. **Exit Sketcher** をクリックします。`Sketch.2` が選択されています。
2. 右端で **Pad** の左下の三角をクリックします。
3. <img src="../assets/icons/pocket.png" width="25" alt="Pocket"> **Pocket** をクリックします。**Selection** が `Sketch.2` かを確認します。
4. **Through All** にチェックを入れます。**Length** がグレーになります。
5. **Reverse Direction** を 1 回クリックしてオンにします。今回は板の底から +Z に向かって削ります。
6. **Preview** をクリックします。円の内側に背景が見えます。

[![Through All と Reverse Direction が両方オンの Pocket](../assets/tutorials/kirsch-plate/pocket.jpg)](../assets/tutorials/kirsch-plate/pocket.jpg)

7. **OK** をクリックします。`PartBody` に `Pad.1` と `Pocket.1` が並びます。
8. 下端の **Fit All** をクリックします。

## 7. 引張試験片の材料を設定する

1. 下端の <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. **Metals** の **SS400** をクリックし、物性の入力を始めます。
3. **Name** を `Elastic steel · 210 GPa` に置き換えます。
4. **Young's Modulus (GPa)** に `210` を入力します。密度 **7,850 kg/m³** とポアソン比 **0.30** はそのままです。

[![SS400のプリセットをもとに部品のヤング率を210 GPaへ変更](../assets/tutorials/kirsch-plate/material.jpg)](../assets/tutorials/kirsch-plate/material.jpg)

5. **OK** をクリックします。ツリーの材料名の横に **Modified** が付きます。変更はこの部品だけに保存されます。

## 8. 部品を保存する

1. **File** をクリックします。
2. **Save** をクリックします。
3. 保存先に作業用フォルダを選びます。
4. ファイル名を `KirschPlate.watPart` にします。拡張子が付いている場合は名前の部分だけを変更します。
5. 保存ダイアログの **Save** をクリックします。タブから未保存の `*` が消えます。

**完成チェック**　原点を通る穴が 1 個あります。体積は (200 × 100 − π × 5²) × 1 ≈ **19,921.460 mm³** です。 [計測](../manual/measure.md)でも確認できます。

タブを開いたまま [S02 全板に引張荷重を加える](analysis-kirsch.md#解析を始める) に進みます。完成例を見たい場合は **Help** → **Samples** の **Parts** で **Kirsch Plate** を選びます。

## うまくいかないとき

| 状態 | 確認すること |
|---|---|
| **Pad** を使えない | `PartBody` に下線があるかを確認します。`ShapeSet.1` が作図先なら、`PartBody` を右クリックして **Define In Work Object** を選びます。 |
| 穴が板の隅にある | `Pad.1` の下の `Sketch.1` で、矩形の最初の角が (−100, −50) か確認します。`Sketch.2` の円の中心は (0, 0) です。 |
| **Pocket** のプレビューで削れない | `Sketch.2` が `Plane.1` 上なら、**Reverse Direction** をオンにします。板の上面に描いた場合は向きが逆になります。 |
| 板厚の中央が Z = 0 に来ない | `Plane.1` をダブルクリックして **Offset** の符号を見ます。`-0.5`、**Reverse direction** オフで下に置きます。 |

## 練習　端面の面積を求める

左右の端にそれぞれ 10 N/mm² の引張力を加えます。片方の端面だけで合計何 N になりますか。

<details>
<summary>答えと考え方</summary>

端面の面積は幅 100 mm × 厚さ 1 mm = 100 mm² です。よって片方の端面ごとに 10 × 100 = **1,000 N** です。穴は中央にあるため、端面には穴がかかりません。

</details>

[← P03 Cantilever Beam](part-cantilever-beam.md) · [次の部品 P05 Kirsch Plate Quarter →](part-kirsch-quarter.md) · [この板を解析する S02 →](analysis-kirsch.md#解析を始める)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
