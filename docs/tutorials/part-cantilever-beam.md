[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P03　片持ち梁を作る

**入門｜Part Design · Cantilever Beam**　白紙から長さ 200 mm の梁を作り、材料に SS400 を指定して `Cantilever Beam.watPart` に保存します。続きの [S01 曲げ解析](analysis-cantilever.md#解析を始める) で片側を固定し、反対側に荷重を加えます。

[![保存した梁と左上のツリーにある Pad.1 と Material SS400](../assets/tutorials/cantilever-beam/complete.jpg)](../assets/tutorials/cantilever-beam/complete.jpg)

[1 寸法](#1-描く面と寸法を決める) · [2 矩形](#2-最初の角と大きさを入力する) · [3 押し出し](#3-厚さを付ける) · [4 材料](#4-ss400-を割り当てる) · [5 保存](#5-保存して次へ進む)

## 1. 描く面と寸法を決める

梁を上から見た **200 × 20 mm** の長方形を描き、手前へ **10 mm** 押し出します。20 と 10 が入れ替わっても体積は同じですが、曲がりやすさが変わります。図の右端面の高さが 10 mm になるように作ります。

![上から見た幅200、奥行き20の矩形と、右端から見た幅20、高さ10の断面](../assets/tutorials/cantilever-beam/dimensions.svg)

1. WATCAD の白紙画面でメニューバーの **File** をクリックします。
2. **New Part** をクリックします。青い画面の左上に `PartBody` が現れます。
3. ツリーの **XY plane** をクリックします。中央の枠がオレンジになります。

[![XY plane を選んだ新規の Part](../assets/tutorials/cantilever-beam/support.jpg)](../assets/tutorials/cantilever-beam/support.jpg)

4. 右端の <img src="../assets/icons/sketch.png" width="25" alt="Sketch"> **Sketch** をクリックします。黄色の H が右、V が上を向きます。
5. 右端で **Select** の下にある作図アイコンの**左下の三角**をクリックします。初回は <img src="../assets/icons/line.png" width="25" alt="Line"> **Line** の絵です。
6. 横に並んだアイコンから <img src="../assets/icons/rectangle.png" width="25" alt="Rectangle"> **Rectangle** を **1 回**クリックします。

[![作図パレットを展開した例。初期状態で左から4つ目がRectangle](../assets/tutorials/04-geometry.jpg)](../assets/tutorials/04-geometry.jpg)

## 2. 最初の角と大きさを入力する

1. 画面の中央にポインターを置き、図の上はクリックせずに **N** キーを押します。右の <img src="../assets/icons/numeric.png" width="25" alt="Numeric Input"> **Numeric Input** でも開けます。
2. **X (mm)** 欄の内容を `0` に置き換えます。
3. **Tab** キーで **Y (mm)** に移り、`0` と入力します。
4. **Apply** をクリックします。左下の角が原点に決まります。
5. ポインターを原点の**右上**へ動かし、仮の長方形が右上に伸びたところで、クリックせずに **N** キーを押します。
6. **Width (mm)** に `200` を入力します。
7. **Tab** キーで **Height (mm)** に移り、`20` を入力します。
8. **Apply** をクリックします。長い辺が画面をはみ出していても構いません。

| 最初の N で角の位置を入力 | 2 回目の N で辺の長さを入力 |
|---|---|
| [![X 0、Y 0](../assets/tutorials/cantilever-beam/origin.jpg)](../assets/tutorials/cantilever-beam/origin.jpg) | [![Width 200、Height 20](../assets/tutorials/cantilever-beam/size.jpg)](../assets/tutorials/cantilever-beam/size.jpg) |

9. 下端左の <img src="../assets/icons/fit-all.png" width="25" alt="Fit All"> **Fit All** をクリックします。長い辺に `200`、右の短い辺に `20` が付き、左下が原点になれば成功です。

[![原点から右上に作られた200×20 mmのスケッチ](../assets/tutorials/cantilever-beam/profile.jpg)](../assets/tutorials/cantilever-beam/profile.jpg)

## 3. 厚さを付ける

1. 右下の <img src="../assets/icons/exit.png" width="25" alt="Exit Sketcher"> **Exit Sketcher** をクリックします。`Sketch.1` を選んだ状態で立体表示に戻ります。
2. 右端の **Sketch** の下にある加工アイコンの左下の三角をクリックします。
3. <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** をクリックします。**Selection** が `Sketch.1`、**Target body** が `PartBody` になっていることを確認します。
4. **Length** に `10` を入力します。**Reverse Direction** はオフのままです。
5. **Preview** をクリックします。長方形が +Z 側に厚みを持ちます。

[![Length 10 mm を指定して梁をプレビューした状態](../assets/tutorials/cantilever-beam/pad.jpg)](../assets/tutorials/cantilever-beam/pad.jpg)

6. **OK** をクリックします。ツリーの `PartBody` の下に `Pad.1` ができます。
7. 下端の **Fit All** をクリックして全体を表示します。

## 4. SS400 を割り当てる

1. 画面下部の板を重ねた <img src="../assets/icons/apply-material.png" width="25" alt="Apply Material"> **Apply Material** をクリックします。
2. 左側の **Metals** で **SS400** をクリックします。右に密度 7,850 kg/m³、ヤング率 205 GPa、ポアソン比 0.30 が表示されます。

[![SS400 のプリセットを適用する前に材料物性を確認](../assets/tutorials/cantilever-beam/material.jpg)](../assets/tutorials/cantilever-beam/material.jpg)

3. **OK** をクリックします。ツリーに **Material** と **SS400** が表示されます。ここでは固定や荷重はまだ加えません。

## 5. 保存して次へ進む

1. **File** をクリックします。
2. **Save** をクリックします。
3. 保存先に作業用フォルダを選びます。
4. ファイル名を `Cantilever Beam.watPart` にします。拡張子が付いている場合は名前の部分だけを変更します。
5. 保存ダイアログの **Save** をクリックします。

**完成チェック**　タブの名前が `Cantilever Beam.watPart` に変わり、未保存を示す `*` が消えます。梁は X = 0 ～ 200、Y = 0 ～ 20、Z = 0 ～ 10 mm にあり、体積は 40,000 mm³、質量は 0.314 kg です。[計測](../manual/measure.md)でも確認できます。

**続けて解析する場合**はタブを開いたまま [S01 片持ち梁の曲げを解析する](analysis-cantilever.md#解析を始める) に進みます。完成例を見たいときは **Help** → **Samples** の **Parts** で **Cantilever Beam** を選びます。

## うまくいかないとき

| 状態 | 戻る場所 |
|---|---|
| 2 回目も X と Y の欄が出る | 1 回目の **Apply** の後で図をクリックすると長方形が確定します。**Edit** → **Undo** で戻り、次の角はクリックせず **N** を押します。 |
| 平板のまま Pad を選べない | **Exit Sketcher** で戻り、ツリーで `Sketch.1` を選んでから **Pad** を起動します。 |
| 解析で想定と違うたわみになる | `Pad.1` の **Length** が 10、`Sketch.1` の **Height** が 20 かを確認します。**Material** をダブルクリックし、ヤング率が 205 GPa かも確認します。 |

## 練習　長さだけを変える

長さを 250 mm にしたいとき、どの寸法を編集しますか。元の例で解析を続ける場合は、試した後に **Edit** → **Undo** で戻します。

<details>
<summary>答えと操作</summary>

1. ツリーの `Pad.1` 左の三角をクリックします。
2. `Sketch.1` をダブルクリックします。
3. 長い辺の寸法 `200` をダブルクリックします。
4. `250` を入力して Enter を押します。
5. **Exit Sketcher** をクリックします。

**Pad** の長さを変えると厚さが変わります。スケッチの長い辺を変えたときの体積は 250 × 20 × 10 = 50,000 mm³ です。

</details>

[← P02 Simple Bolt](part-simple-bolt.md) · [次の部品 P04 Kirsch Plate →](part-kirsch-plate.md) · [この梁を解析する S01 →](analysis-cantilever.md#解析を始める)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
