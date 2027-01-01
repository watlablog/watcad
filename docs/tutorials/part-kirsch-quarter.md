[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P05　円孔板の 1/4 対称モデルを作る

**初級｜Part Design · Kirsch Plate Quarter**　白紙から全板の右上 1/4 を作ります。左下の角から半径 5 mm の円弧を切り欠き、左と下に対称条件を与える面を残します。全板のファイルは使いません。S03 で解析に使うファイル名は `KirschPlateQuarter.watPart` です。

[![完成した1/4 板。左下に円弧の切り欠きと材料名](../assets/tutorials/kirsch-quarter/complete.jpg)](../assets/tutorials/kirsch-quarter/complete.jpg)

[1 寸法](#1-原点と板厚を図で確認する) · [2 基準平面](#2-白紙から底面の基準を作る) · [3 矩形](#3-原点を左下にして板を描く) · [4 押し出し](#4-1-mm-押し出す) · [5 円](#5-左下の角を中心に円を描く) · [6 切り欠き](#6-下から上へ貫通させる) · [7 材料](#7-引張試験片の材料を設定する) · [8 保存](#8-部品を保存する)

## 1. 原点と板厚を図で確認する

[P04 の全板](part-kirsch-plate.md) を穴の中心で十字に切ったところを想像してください。右上の区画は X = 0 ～ 100、Y = 0 ～ 50 mm です。穴の中心は左下の角と重なります。幅と長さは半分になりますが、**板厚と穴の半径は変えません**。

![1/4 板の下辺100、左辺50、隅のR5と、Z方向の断面寸法](../assets/tutorials/kirsch-quarter/dimensions.svg)

解析では板厚の中央を Z = 0 として応力を読みます。そこで、底面を置く平面を **XY plane より 0.5 mm 下**に作り、そこから 1 mm 上へ押し出します。

## 2. 白紙から底面の基準を作る

1. **File → New Part** で部品を作り、ツリーの **XY plane** を選びます。
2. 右側の **Reference Geometry** から <img src="../assets/icons/plane.png" width="25" alt="Plane"> **Plane** を開きます。**Offset from plane** で **Offset** を `-0.5`、**Reverse direction** をオフにします。
3. **Preview** で下向きの矢印を確認して **OK** を押します。

[![XY plane より0.5 mm下に平面を作る](../assets/tutorials/kirsch-quarter/plane.jpg)](../assets/tutorials/kirsch-quarter/plane.jpg)

4. ツリーで `PartBody` に下線がなければ、右クリックして **Define In Work Object** を選びます。
5. `ShapeSet.1` を展開し、`Plane.1` を選びます。

[![PartBodyを作図先にし、ShapeSet.1内のPlane.1を選択](../assets/tutorials/kirsch-quarter/support.jpg)](../assets/tutorials/kirsch-quarter/support.jpg)

## 3. 原点を左下にして板を描く

1. **Sketch** を開き、**Rectangle** で H・V の根元に吸着して原点をクリックします。右上をクリックして横長の矩形を描きます。
2. 空白で選択を解除します。**Dimension** で下辺を選び、下に出した寸法線をクリックして配置します。数字をダブルクリックし、`100` にします。
3. 右辺にも同じ方法で `50` を入れます。S03 ではこの 50 を 30 または 75 に変更します。

![原点と左下を一致させ、2本の辺の寸法を指定](figures/quarter.svg)

空白で選択を解除し、4 辺が緑色で下部に **Fully constrained** と出ることを確認します。白い線が残るときは[位置と大きさ](README.md#自由度を読む)のどちらが動くかを調べます。

## 4. 1 mm 押し出す

1. **Exit Sketcher** で立体表示へ戻り、`Sketch.1` を選んで <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** を開きます。
2. **First Limit → Type** を **Length**、長さを `1`、**Reverse Direction** をオフにします。**Preview** で Z = −0.5 から +0.5 まで厚さが付いたら **OK** を押します。

[![Plane.1 から上へ1 mm押し出す](../assets/tutorials/kirsch-quarter/pad.jpg)](../assets/tutorials/kirsch-quarter/pad.jpg)

## 5. 左下の角を中心に円を描く

円の中心は板の左下です。完全な円を描いてから、板に重なる 1/4 だけを **Pocket** で削ります。

1. `ShapeSet.1` の **Plane.1** を選び **Sketch** を開きます。
2. <img src="../assets/icons/circle.png" width="25" alt="Circle"> **Circle** で H・V の根元に吸着して中心をクリックし、少し離れたところで円を描きます。
3. 空白で選択を外し、**Dimension** で円周を選びます。**Radius (R)** をオフにし、円の外に寸法を置いて数字をダブルクリックし、`10` に変更します。
4. **Ø 10**、緑の円、**Fully constrained** を確認します。中心がまだ動く場合は円の中心と原点に **Coincidence** を付けます。

![原点への一致と直径で円を完全拘束にする](figures/bore.svg)

## 6. 下から上へ貫通させる

1. **Exit Sketcher** で戻り、`Sketch.2` を選んで右側の <img src="../assets/icons/pocket.png" width="25" alt="Pocket"> **Pocket** を開きます。
2. **First Limit → Type** に **Through All** を選んで **Reverse Direction** をオンにします。底から +Z に向かって切ります。
3. **Preview** で左下の角だけに 1/4 円の切り欠きができたら **OK** で確定します。ツリーに `Pad.1` と `Pocket.1` が並びます。

## 7. 引張試験片の材料を設定する

1. 下端の <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. **Metals** の **SS400** をクリックし、物性の入力を始めます。
3. **Name** を `Elastic steel · 210 GPa` に置き換えます。
4. **Young's Modulus (GPa)** に `210` を入力します。密度 **7,850 kg/m³** とポアソン比 **0.30** はそのままです。

[![SS400のプリセットをもとに部品のヤング率を210 GPaへ変更](../assets/tutorials/kirsch-quarter/material.jpg)](../assets/tutorials/kirsch-quarter/material.jpg)

5. **OK** をクリックします。ツリーの材料名の横に **Modified** が付きます。変更はこの部品だけに保存されます。

## 8. 部品を保存する

**File → Save** で `KirschPlateQuarter.watPart` として作業フォルダに保存します。タブから未保存の `*` が消えます。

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

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
