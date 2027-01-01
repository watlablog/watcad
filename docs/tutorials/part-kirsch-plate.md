[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P04　中央に穴のある引張試験片を作る

**初級｜Part Design · Kirsch Plate**　白紙から長さ 200 mm、幅 100 mm、厚さ 1 mm の板を作り、中心に直径 10 mm の貫通穴を開けます。S02 で解析に使うファイル名は `KirschPlate.watPart` です。

[![完成した全板。中心に貫通穴と材料名](../assets/tutorials/kirsch-plate/complete.jpg)](../assets/tutorials/kirsch-plate/complete.jpg)

[1 寸法](#1-原点と板厚を図で確認する) · [2 基準平面](#2-白紙から底面の基準を作る) · [3 矩形](#3-原点を中心にして板を描く) · [4 押し出し](#4-1-mm-押し出す) · [5 円](#5-板の中央に円を描く) · [6 貫通穴](#6-下から上へ貫通させる) · [7 材料](#7-引張試験片の材料を設定する) · [8 保存](#8-部品を保存する)

## 1. 原点と板厚を図で確認する

原点を穴の中心に置きます。長さの半分は 100 mm、幅の半分は 50 mm です。左下の角を **X = −100、Y = −50 mm** に置くと、右上が X = 100、Y = 50 mm になります。

![全板の始点、幅200、高さ100、中心の直径10と、Z方向の断面寸法](../assets/tutorials/kirsch-plate/dimensions.svg)

解析では板厚の中央を Z = 0 として応力を読みます。そこで、底面を置く平面を **XY plane より 0.5 mm 下**に作り、そこから 1 mm 上へ押し出します。

## 2. 白紙から底面の基準を作る

1. **File → New Part** で部品を作り、ツリーの **XY plane** を選びます。
2. 右側の **Reference Geometry** から <img src="../assets/icons/plane.png" width="25" alt="Plane"> **Plane** を開きます。**Offset from plane** で **Offset** を `-0.5`、**Reverse direction** をオフにします。
3. **Preview** で下向きの矢印を確認して **OK** を押します。

[![XY plane より0.5 mm下に平面を作る](../assets/tutorials/kirsch-plate/plane.jpg)](../assets/tutorials/kirsch-plate/plane.jpg)

4. ツリーで `PartBody` に下線がなければ、右クリックして **Define In Work Object** を選びます。
5. `ShapeSet.1` を展開し、`Plane.1` を選びます。

[![PartBodyを作図先にし、ShapeSet.1内のPlane.1を選択](../assets/tutorials/kirsch-plate/support.jpg)](../assets/tutorials/kirsch-plate/support.jpg)

## 3. 原点を中心にして板を描く

1. **Sketch** を開き、**Rectangle** で原点の左下と右上を順にクリックします。原点を囲う横長の矩形にします。
2. 空白で選択を解除します。**Dimension** で左下の角を1つ選び、原点との水平距離が出るように下へ動かして空白に置きます。数字をダブルクリックし `-100` を入力します。
3. 同じ角をもう一度 **Dimension** で選び、今度は左側に垂直距離を置いて `-50` にします。角を原点の左・下に置くので、どちらも負の値です。
4. **Dimension** で下辺の途中を選び、下に寸法を置き、`200` に変更します。同様に右辺に `100` を入れます。辺の長さはどちらも正です。

![左下のHとVを−100、−50に決め、幅200、高さ100を与える](figures/full.svg)

この 4 つの寸法で、板の中央が原点にきます。幅を変えるときは、左下までの垂直距離も新しい幅の半分に合わせて変えます。たとえば幅 120 なら `-60` にします。

空白で選択を解除し、4 辺が緑色で下部に **Fully constrained** と出ることを確認します。白い線が残るときは[位置と大きさ](README.md#自由度を読む)のどちらが動くかを調べます。

## 4. 1 mm 押し出す

1. **Exit Sketcher** で立体表示へ戻り、`Sketch.1` を選んで <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** を開きます。
2. **First Limit → Type** を **Length**、長さを `1`、**Reverse Direction** をオフにします。**Preview** で Z = −0.5 から +0.5 まで厚さが付いたら **OK** を押します。

[![Plane.1 から上へ1 mm押し出す](../assets/tutorials/kirsch-plate/pad.jpg)](../assets/tutorials/kirsch-plate/pad.jpg)

## 5. 板の中央に円を描く

板の中央に穴を置きます。底面を作った平面を再利用するとスケッチ原点もそのまま使えます。

1. `ShapeSet.1` の **Plane.1** を選び **Sketch** を開きます。
2. <img src="../assets/icons/circle.png" width="25" alt="Circle"> **Circle** で H・V の根元に吸着して中心をクリックし、少し離れたところで円を描きます。
3. 空白で選択を外し、**Dimension** で円周を選びます。**Radius (R)** をオフにし、円の外に寸法を置いて数字をダブルクリックし、`10` に変更します。
4. **Ø 10**、緑の円、**Fully constrained** を確認します。中心がまだ動く場合は円の中心と原点に **Coincidence** を付けます。

![原点への一致と直径で円を完全拘束にする](figures/bore.svg)

## 6. 下から上へ貫通させる

1. **Exit Sketcher** で戻り、`Sketch.2` を選んで右側の <img src="../assets/icons/pocket.png" width="25" alt="Pocket"> **Pocket** を開きます。
2. **First Limit → Type** に **Through All** を選んで **Reverse Direction** をオンにします。底から +Z に向かって切ります。
3. **Preview** で板の中央だけに丸い穴ができたら **OK** で確定します。ツリーに `Pad.1` と `Pocket.1` が並びます。

## 7. 引張試験片の材料を設定する

1. 下端の <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. **Metals** の **SS400** をクリックし、物性の入力を始めます。
3. **Name** を `Elastic steel · 210 GPa` に置き換えます。
4. **Young's Modulus (GPa)** に `210` を入力します。密度 **7,850 kg/m³** とポアソン比 **0.30** はそのままです。

[![SS400のプリセットをもとに部品のヤング率を210 GPaへ変更](../assets/tutorials/kirsch-plate/material.jpg)](../assets/tutorials/kirsch-plate/material.jpg)

5. **OK** をクリックします。ツリーの材料名の横に **Modified** が付きます。変更はこの部品だけに保存されます。

## 8. 部品を保存する

**File → Save** で `KirschPlate.watPart` として作業フォルダに保存します。タブから未保存の `*` が消えます。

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

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
