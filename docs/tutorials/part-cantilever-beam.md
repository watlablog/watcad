[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P03　片持ち梁を作る

**入門｜Part Design · Cantilever Beam**　白紙から長さ 200 mm の梁を作り、材料に SS400 を指定して `Cantilever Beam.watPart` に保存します。続きの [S01 曲げ解析](analysis-cantilever.md#解析を始める) で片側を固定し、反対側に荷重を加えます。

[![保存した梁と左上のツリーにある Pad.1 と Material SS400](../assets/tutorials/cantilever-beam/complete.jpg)](../assets/tutorials/cantilever-beam/complete.jpg)

[1 寸法](#1-描く面と寸法を決める) · [2 矩形](#2-原点に合わせて矩形を描く) · [3 押し出し](#3-厚さを付ける) · [4 材料](#4-ss400-を割り当てる) · [5 保存](#5-保存して次へ進む)

## 1. 描く面と寸法を決める

梁を上から見た **200 × 20 mm** の長方形を描き、手前へ **10 mm** 押し出します。20 と 10 が入れ替わっても体積は同じですが、曲がりやすさが変わります。図の右端面の高さが 10 mm になるように作ります。

![上から見た幅200、奥行き20の矩形と、右端から見た幅20、高さ10の断面](../assets/tutorials/cantilever-beam/dimensions.svg)

1. **File → New Part** で白紙の部品を作ります。ツリーの **XY plane** を選ぶと中央の枠がオレンジになります。

[![XY plane を選んだ新規の Part](../assets/tutorials/cantilever-beam/support.jpg)](../assets/tutorials/cantilever-beam/support.jpg)

2. 右端の <img src="../assets/icons/sketch.png" width="25" alt="Sketch"> **Sketch** を押し、作図アイコンの左下の三角から <img src="../assets/icons/rectangle.png" width="25" alt="Rectangle"> **Rectangle** を選びます。

[![作図パレットを展開した例。初期状態で左から4つ目がRectangle](../assets/tutorials/04-geometry.jpg)](../assets/tutorials/04-geometry.jpg)

## 2. 原点に合わせて矩形を描く

1. 黄色い H と V の根元で水色の吸着マークを確認してクリックします。
2. 右上に移動し、横長の長方形が見えたところでクリックします。空白をクリックして選択を解除します。左下の位置、水平・垂直は決まり、幅と高さが自由に動きます。
3. <img src="../assets/icons/dimension.png" width="25" alt="Dimension"> **Dimension** で下辺の途中を選び、寸法線を下へ出して空白をクリックします。数字をダブルクリックして **Edit Dimension** で `200` に変更します。
4. 右辺にも **Dimension** で寸法線を置き、`20` に変更します。数字が密集したときはドラッグして離せます。
5. 空白をクリックし、4 辺が緑で下部が **Fully constrained** なら完成です。

![原点に合わせた長方形に長さ200と幅20を置いて完全拘束にする](figures/beam.svg)

> [!IMPORTANT]
> 左下が自由なままだと長さを変えたときに固定端も動き、後で解析に使う座標と一致しなくなります。**Under-constrained** と出たら、左下の端点と原点を Ctrl／⌘ で選び、**Constraints → Coincidence** で一致させます。

## 3. 厚さを付ける

1. **Exit Sketcher** で戻り、`Sketch.1` を選んで右側の <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** を開きます。
2. **First Limit → Type** は **Length**、長さは `10` にします。**Reverse Direction** はオフのまま、**Preview** で +Z 側に厚さが付くことを確認して **OK** を押します。

[![Length 10 mm を指定して梁をプレビューした状態](../assets/tutorials/cantilever-beam/pad.jpg)](../assets/tutorials/cantilever-beam/pad.jpg)

## 4. SS400 を割り当てる

1. 画面下部の板を重ねた <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. 左側の **Metals** で **SS400** をクリックします。右に密度 7,850 kg/m³、ヤング率 205 GPa、ポアソン比 0.30 が表示されます。

[![SS400 のプリセットを適用する前に材料物性を確認](../assets/tutorials/cantilever-beam/material.jpg)](../assets/tutorials/cantilever-beam/material.jpg)

3. **OK** をクリックします。ツリーに **Material** と **SS400** が表示されます。ここでは固定や荷重はまだ加えません。

## 5. 保存して次へ進む

**File → Save** を選び、作業フォルダに `Cantilever Beam.watPart` として保存します。

**完成チェック**　タブの名前が `Cantilever Beam.watPart` に変わり、未保存を示す `*` が消えます。梁は X = 0 ～ 200、Y = 0 ～ 20、Z = 0 ～ 10 mm にあり、体積は 40,000 mm³、質量は 0.314 kg です。[計測](../manual/measure.md)でも確認できます。

**続けて解析する場合**はタブを開いたまま [S01 片持ち梁の曲げを解析する](analysis-cantilever.md#解析を始める) に進みます。完成例を見たいときは **Help** → **Samples** の **Parts** で **Cantilever Beam** を選びます。

## うまくいかないとき

| 状態 | 戻る場所 |
|---|---|
| 入れた数字が赤い括弧付き | すでに長さが決まっています。参考寸法は削除し、元の寸法を編集します。 |
| 平板のまま Pad を選べない | **Exit Sketcher** で戻り、ツリーで `Sketch.1` を選んでから **Pad** を起動します。 |
| 解析で想定と違うたわみになる | `Pad.1` の **Length** が 10、`Sketch.1` の短辺の寸法が 20 かを確認します。**Material** をダブルクリックし、ヤング率が 205 GPa かも確認します。 |

## 練習　長さだけを変える

長さを 250 mm にしたいとき、どの寸法を編集しますか。元の例で解析を続ける場合は、試した後に **Edit** → **Undo** で戻します。

<details>
<summary>答えと操作</summary>

1. `Pad.1` を展開し、`Sketch.1` をダブルクリックします。
2. 長い辺の寸法 `200` をダブルクリックして `250` に変更します。
3. 左下が原点にとどまり、幅が 20 のままであることを確認して **Exit Sketcher** を押します。

**Pad** の長さを変えると厚さが変わります。スケッチの長い辺を変えたときの体積は 250 × 20 × 10 = 50,000 mm³ です。

</details>

[← P02 Simple Bolt](part-simple-bolt.md) · [次の部品 P04 Kirsch Plate →](part-kirsch-plate.md) · [この梁を解析する S01 →](analysis-cantilever.md#解析を始める)

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
