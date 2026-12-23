[← 視点の操作](navigation.md) · [操作マニュアル](../README.md) · [要素の選択 →](selection.md)

# はじめての部品作成 ── 4穴プレート

100 × 60 mm の矩形を 10 mm 押し出し、上面に描いた直径 6 mm の円をまとめて貫通させます。
最後にファイルを開き直し、板厚を変えても穴が貫通することを確認します。

![上面図と穴の断面図。穴は板の各端から10 mm、板厚10 mm、直径6 mm](../assets/diagrams/plate.svg)

**[板を作る](#板を作る)** · **[穴を開ける](#穴を開ける)** · **[寸法を確かめる](#寸法を確かめる)** · **[保存して再編集する](#保存して再編集する)**

完成形だけを先に見たいときは `Help > Samples > Four-Hole Plate` で同じ形状を開けます。
以下は [WATCAD を起動](../../README.md#初回ビルド)した直後の白紙から始めます。数値の単位はすべて mm です。

## 板を作る

### 1. 空の部品を作る

`File > New Part`（⌘N）を選びます。青いモデル空間が開き、左上の **PartBody** に下線が付きます。
ここに板と穴の加工が入ります。別の部品を開いていると `Part2` などの名前になります。

![新規部品のタブと仕様ツリー。PartBodyが下線付きで表示される](../assets/tutorials/01-part.jpg)

### 2. 板の底を置く平面を選ぶ

左上のツリーで **XY plane** をクリックします。中央の四角い枠がオレンジになれば選択できています。

![ツリーでXY planeを選んだ状態](../assets/tutorials/02-xy.jpg)

### 3. スケッチを始める

右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="26"> **Sketch** を押します。
平面に正対し、黄色の矢印が現れます。根元が原点で、右が **H**（X の正方向）、上が **V**（Y の正方向）です。

![Sketcherに切り替わり、黄色いH軸とV軸が見えている](../assets/tutorials/03-sketch.jpg)

### 4. 矩形を選ぶ

右側の上から2番目、初期状態では <img src="../assets/icons/line.png" alt="Line" width="24"> **Line** の**左下の三角**を押します。
開いた列から <img src="../assets/icons/rectangle.png" alt="Rectangle" width="26"> **Rectangle** を1回クリックします。
左端には直近のツールが重複して表示されるので、形とホバー時の名前で探します。

![右側から開いたGeometry。初期状態では左からLine、Line、Profile、Rectangleの順](../assets/tutorials/04-geometry.jpg)

### 5. 始点と寸法を数値で指定する

1. まだ図形をクリックせず、**N** または右の <img src="../assets/icons/numeric.png" alt="Numeric Input" width="24"> **Numeric Input** を押します。
   **X (mm)** と **Y (mm)** にそれぞれ `0` を入れ、**Apply** または Enter で最初の角を決めます。
2. 原点から見て**右上へポインターを移動**します。仮の矩形が右上に伸びたら、クリックせずにもう一度 **N** を押します。
3. **Width (mm)** に `100`、**Height (mm)** に `60` を入れ、**Apply** で確定します。項目間は Tab で移れます。

| 最初の N で位置を決める | 2回目の N で大きさを決める |
|---|---|
| ![矩形の始点にXとYが0の入力欄](../assets/tutorials/05-origin.jpg) | ![右上に向かう仮の矩形とWidth 100、Height 60の入力欄](../assets/tutorials/05-size.jpg) |

下の <img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> **Fit All** で矩形全体を表示します。
原点が左下、横寸法が 100、縦寸法が 60 なら成功です。図形が反対側に伸びたら、⌘Z で矩形を戻して手順4からやり直します。

![矩形の左下が原点と重なり、横100、縦60の寸法が付いた状態](../assets/tutorials/05-rectangle.jpg)

### 6. 3D に戻る

右下の <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="26"> **Exit Sketcher** を押します。
ツリーに `Sketch.1` が現れ、オレンジの輪郭が選択されたままになります。
赤い × の **Cancel Sketch** を押すと今回の作図を破棄するので注意してください。

![3Dに戻りSketch.1の輪郭がオレンジで選択された状態](../assets/tutorials/06-exit.jpg)

### 7. 板厚を付ける

1. `Sketch.1` を選択したまま、右側の <img src="../assets/icons/pad.png" alt="Pad" width="26"> **Pad** を押します。
   別のアイコンが出ていたら左下の三角から **Pad** を選びます。
2. **Profile** の **Selection** が `Sketch.1`、**Target body** が `PartBody` になっていることを確認します。
3. **Length** を `10` にして **Preview** を押します。板ができたら **OK** で確定し、必要に応じて **Fit All** を押します。

![Padのプレビュー。Lengthは10 mm、入力はSketch.1、作図先はPartBody](../assets/tutorials/07-pad.jpg)

ここでの体積は **60,000 mm³** です。`Sketch.1` は `Pad.1` の下に収まり、通常は非表示になります。

## 穴を開ける

### 8. 板の上面で新しいスケッチを始める

板の広い**上面の内側**をクリックします。下図のように上面だけがオレンジになったら <img src="../assets/icons/sketch.png" alt="Sketch" width="24"> **Sketch** を押します。
辺や基準平面を拾うときは下部の **Selection** を **Face** に絞ります。作図面が見切れたら **Fit All** を使います。

![上面だけがオレンジになった板。細い側面は選ばれていない](../assets/tutorials/08-face.jpg)

> この上面を支持面にすることで、板厚を変えたときに穴のスケッチも上面と一緒に移動します。

### 9. 1枚のスケッチに円を4個描く

右の作図アイコンの三角から <img src="../assets/icons/circle.png" alt="Circle" width="26"> **Circle** を1回選びます。
先ほどと同様に、**N で中心、もう一度 N で直径**を指定します。

| 円 | X (mm) | Y (mm) | Diameter (mm) |
|---|---:|---:|---:|
| ① 左下 | 10 | 10 | 6 |
| ② 左上 | 10 | 50 | 6 |
| ③ 右下 | 90 | 10 | 6 |
| ④ 右上 | 90 | 50 | 6 |

1. **N** → **X (mm)** に `10`、**Y (mm)** に `10` → **Apply**。
2. **N** → **Diameter (mm)** に `6` → **Apply**。ここは直径なので、半径の 3 を入力すると穴が小さくなります。
3. 次は右側に残った **Circle** 本体を押し、②〜④の値で繰り返します。途中で Sketcher を抜けず、4個を同じスケッチに入れます。

| ① 中心の位置 | ① 円の直径 |
|---|---|
| ![XとYにそれぞれ10 mmを入力](../assets/tutorials/09-center.jpg) | ![Diameterに6 mmを入力](../assets/tutorials/09-diameter.jpg) |

4個の円が各端から 10 mm 内側に並びます。寸法が読みづらければ、下の **Show Dimensions** で一時的に隠して輪郭を数えます。

![4個の直径6 mmの円が1つのスケッチ内で板の四隅に並ぶ](../assets/tutorials/09-circles.jpg)

### 10. 円をまとめて貫通させる

1. <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="24"> **Exit Sketcher** で戻ります。
   `Sketch.2` の円が4個ともオレンジになっていることを確認します。
2. 右側の **Pad** の左下の三角を押し、<img src="../assets/icons/pocket.png" alt="Pocket" width="26"> **Pocket** を選びます。
3. **Selection** が `Sketch.2` であることを確認し、**Through All** にチェックを入れます。**Length** がグレーになります。
4. **Preview** で4つの開口を確認し、**OK** を押します。

| Sketch-Based Features から Pocket を選ぶ | Through All で板を貫く |
|---|---|
| ![Sketch.2を選んで開いた加工アイコンの列](../assets/tutorials/10-features.jpg) | ![Through Allにチェックが入ったPocketプレビュー](../assets/tutorials/10-pocket.jpg) |

**Through All** は板を厚くしても最後まで削ります。深さを 10 mm に固定した場合との違いは、最後の再編集で確かめられます。

## 寸法を確かめる

### 11. 加工履歴と体積を確認する

ツリーで `Pad.1` と `Pocket.1` の三角を開きます。矩形の `Sketch.1` と4円の `Sketch.2` がそれぞれの下にあります。
下部の **Standard Views** から **Bottom** に切り替えると、裏面にも開口が4つ見えます。**Isometric** で戻します。

![完成した4穴プレートとPad.1、Pocket.1の下にある入力スケッチ](../assets/tutorials/11-plate.jpg)

**Edit > Properties**（または **Tools > Properties**）で `PartBody` を確認します。
表示される ID はファイルごとに異なります。

<img src="../assets/tutorials/11-properties.jpg" alt="Part Propertiesの体積58,869.026645、重心50、30、5とValid connected solid" width="370">

| 確認項目 | 期待値 |
|---|---|
| Volume | 約 **58,869.027 mm³**。板から半径 3 mm、深さ 10 mm の円柱4本分を引いた値 |
| Centroid | **(50, 30, 5) mm**。穴を対称に配置したため板の中央に残る |
| Bounds | **(0, 0, 0)** から **(100, 60, 10) mm** |
| Validation | `Valid connected solid` |

体積が違うときは円の個数・直径と **Through All**、重心がずれるときは中心座標を見直します。
[スケッチをダブルクリックして修正](history.md)できます。

プロパティを閉じたら、下部の <img src="../assets/icons/measure-between.png" alt="Measure Between" width="24"> [Measure Between](measure.md) でも確認できます。上面で短辺側に並ぶ2穴の縁を選ぶと中心間が **40 mm**、両方を `Edge only` に切り替えると縁の間が **34 mm** です。`Esc` で計測を終えます。

## 保存して再編集する

### 12. 名前を付けて保存する

パネルを閉じ、`File > Save As…`（⇧⌘S）で新しい保存先を選び、`Plate.watPart` として保存します。
タブがファイル名に変わり、ツリーの先頭は `Plate` になります。未保存を表す `*` が消えます。

![保存後のPlate.watPartタブとツリーのPlate](../assets/tutorials/12-saved.jpg)

### 13. いったん閉じ、保存ファイルから開き直す

`File > Close`（⌘W）で閉じてから、`File > Open…`（⌘O）で `Plate.watPart` を選びます。
先に閉じるのは、開いているファイルを再指定した場合はそのタブに切り替わるためです。

| 最後の部品を閉じた画面 | 開き直した画面 |
|---|---|
| ![最後の部品を閉じ、中央に淡いグレーの立方体とWATCADの文字が表示された状態](../assets/tutorials/13-blank.jpg) | ![Plate.watPartが開き、2つの加工がツリーに復元された状態](../assets/tutorials/13-reopened.jpg) |

### 14. 板厚を変え、穴の追従を確かめる

1. ツリーの **Pad.1** をダブルクリックし、**Length** を `12` にします。
2. **Preview** で厚くなった板を確認し、**OK** を押します。
3. 裏面からも穴を確認します。**Properties** の体積は約 **70,642.832 mm³**、重心は **(50, 30, 6) mm** になります。

| 12 mm で再計算したプレビュー | 確定後の部品 |
|---|---|
| ![Pad.1のLengthを12 mmに変更してプレビュー](../assets/tutorials/14-edit.jpg) | ![板厚12 mmでも4穴が貫通した状態。タブには変更を示す星印が付く](../assets/tutorials/14-thicker.jpg) |

**Edit > Undo**（⌘Z）で保存時の 10 mm に戻せます。12 mm のまま残すには `File > Save`（⌘S）で上書きします。
両方を残したいときは、12 mm の状態で `File > Save As…` を選び、`Plate-12.watPart` を作ります。

次は [エッジを丸める](fillet-chamfer.md)か、[板厚違いの2部品を並べる](windows.md)操作に進めます。

[← 視点の操作](navigation.md) · [操作マニュアル](../README.md) · [要素の選択 →](selection.md)
