[← 押し出しとポケット](pad-pocket.md) · [操作マニュアル](../README.md) · [フィレットと面取り →](fillet-chamfer.md)

# Shaft / Groove で段付き軸と溝を作る

**回転軸から輪郭までの距離が半径**です。右側の上から2番目の三角を開き、段付き軸の <img src="../assets/icons/shaft.png" alt="Shaft" width="28"> **Shaft** で材料を足し、青い溝の <img src="../assets/icons/groove.png" alt="Groove" width="28"> **Groove** で材料を削ります。

| 軸の両端は直径16 mm、中央は直径24 mm | 中央に幅4 mm、深さ2 mmの溝を追加 |
|---|---|
| ![Shaftで作った段付き軸](../assets/screenshots/solid-shaft.jpg) | ![Grooveで溝を切った段付き軸](../assets/screenshots/solid-groove.jpg) |

## 断面を2枚のスケッチに分ける

![XY平面の作図寸法。長さ60、段の両端X=22と38、溝の両端X=28と32](../assets/diagrams/solid-shaft.svg)

青い断面が最初のスケッチです。オレンジの矩形は軸が完成してから同じ平面に描きます。どちらも部品原点を通る `X Axis` で回します。

### 1　軸の片側を描く

1. `File > New Part` で部品を作り、`XY plane` に `Sketch` を開始します。
2. <img src="../assets/icons/profile.png" alt="Profile" width="24"> `Profile` を選びます。次の各点で **N** を押し、`X (mm)`、`Y (mm)` を入力して Enter で進みます。座標はすべてスケッチ原点からの値です。

   | 点 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
   |---|---:|---:|---:|---:|---:|---:|---:|---:|
   | X | 0 | 60 | 60 | 38 | 38 | 22 | 22 | 0 |
   | Y | 0 | 0 | 8 | 8 | 12 | 12 | 8 | 8 |

3. 最後に始点 (0, 0) をクリックして閉じます。寸法が混み合うときは下部の `Show Dimensions` で隠せます。
4. `Exit Sketcher` で3Dに戻ります。外周が一続きになり、X軸上の長い辺が輪郭の一部になっていることを確認します。

![Sketch.1が選択され、閉じた断面がオレンジで表示された状態](../assets/screenshots/solid-profile.jpg)

### 2　Shaft で一周させる

1. `Sketch.1` が選ばれた状態で `Shaft` を押します。`Profile` の `Selection` に `Sketch.1` が入ります。
2. **下側の** `Axis` にある `Selection` を右クリックして `X Axis` を選びます。3Dに現れた部品原点のX軸をクリックしても指定できます。
3. 試しに `Angle` を **240°** と入力します。回転範囲を表す点線と矢印が現れます。`Reverse Direction` または矢印の先端で回転方向を切り替えられます。
4. 今回は **360°** に戻して `Preview` を押し、中央が太い形状を確認して `OK` を押します。ツリーに `Shaft.1` ができます。

| 240°で回転範囲を確認 | 360°で全周をプレビュー |
|---|---|
| ![240度の回転矢印とガイド](../assets/screenshots/solid-shaft-240.jpg) | ![段付き軸のプレビュー](../assets/screenshots/solid-shaft-preview.jpg) |

### 3　Groove で外周を削る

1. ツリーで再び **XY plane** を選び、`Sketch` を開始します。軸の表面にある円筒面は選びません。
2. <img src="../assets/icons/rectangle.png" alt="Rectangle" width="24"> `Rectangle` で左下 **(28, 10)**、右上 **(32, 14)** の矩形を描きます。始点を N で入力したら右上へカーソルを動かし、もう一度 N で幅、高さとも **4 mm** を指定します。
3. `Exit Sketcher` → `Groove` の順に押します。`Profile` には `Sketch.2`、`Axis` には `X Axis`、`Angle` には **360°** を指定します。
4. `Preview` で中央の溝だけがオレンジになることを確認し、`OK` で確定します。

| 削る位置と軸を確認 | 溝の底と側面を確認 |
|---|---|
| ![Sketch.2を軸の周囲に回すガイド](../assets/screenshots/solid-groove-guide.jpg) | ![Grooveのプレビュー](../assets/screenshots/solid-groove-preview.jpg) |

矩形の上端は材料の外側です。半径12 mmの部分を半径10 mmまで削るので、溝の深さは **2 mm** です。`Edit > Properties` で体積が約 **16,084.955 mm³** から **15,532.034 mm³** に減ります。溝幅を変えるには `Groove.1` を展開し、`Sketch.2` をダブルクリックして矩形の幅を変更します。

## どの軸を使うか

| 回転中心を決めるもの | Axis の Selection で選ぶもの |
|---|---|
| 部品原点を通る軸 | `X Axis`、`Y Axis`、`Z Axis` |
| 輪郭のスケッチ原点を通る軸 | `H Direction`、`V Direction` |
| 自分で描いた軸 | <img src="../assets/icons/axis.png" alt="Construction Axis" width="24"> `Construction Axis`。輪郭のスケッチにこの軸が1本だけあれば新規作成時に自動選択 |
| 既存の直線 | `Sketch Lines` から作成済みの直線・補助線を選ぶか、3Dで直線エッジをクリック |

**回転できないとき**は、軸と断面の位置を確認します。軸がスケッチ面内にあるとき、輪郭は軸に接しても構いませんが、軸を横切れません。面外の軸ならスケッチ面への投影線と輪郭の間にすき間が必要です。スケッチ面に垂直な軸は使えません。

`Clear Selection` で軸を外し、欄の左クリックか `Select in 3D` で選び直せます。軸の選択中は Esc で選択待ちを終了します。輪郭は[作図先のBody](bodies.md)から選び、軸には他のBodyの直線も使えます。

[← 押し出しとポケット](pad-pocket.md) · [操作マニュアル](../README.md) · [フィレットと面取り →](fillet-chamfer.md)
