[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](../tutorials/README.md) · [操作マニュアル](../README.md)

# はじめての部品作成 ── 4穴プレート

**P01 ｜ 入門 ｜ Part Design**　使うコマンドは **Sketch**、**Rectangle**、**Circle**、**Pad**、**Pocket** です。

100 × 60 mm の矩形を 10 mm 押し出し、上面に描いた直径 6 mm の円をまとめて貫通させます。
最後にファイルを開き直し、板厚を変えても穴が貫通することを確認します。

[![同梱の Four-Hole Plate と同じ寸法で仕上げた板。上面に4か所の開口が見える](../assets/tutorials/four-hole-plate/complete.jpg)](../assets/tutorials/four-hole-plate/complete.jpg)

[![上面図と穴の断面図。穴は板の各端から10 mm、板厚10 mm、直径6 mm](../assets/diagrams/plate.svg)](../assets/diagrams/plate.svg)

**[板を作る](#板を作る)** · **[穴を開ける](#穴を開ける)** · **[寸法を確かめる](#寸法を確かめる)** · **[保存して再編集する](#保存して再編集する)**

<details>
<summary>同梱の完成例を先に見る場合</summary>

1. 画面上部の **Help** をクリックします。
2. **Samples** を選びます。
3. **Parts** の **Four-Hole Plate** をクリックします。
4. 自作を始めるときは、上部の **File** をクリックします。
5. **Close** を選んで完成例を閉じます。

</details>

以下は [WATCAD を起動](../../README.md#初回ビルド)した直後の白紙から始めます。長さの単位は mm です。画像はクリックして拡大できます。一部の手順では以前の画面を使っています。アイコンの数や並びが違う場合は、ポインターを置いて名前を確認してください。

組立まで進む方は、作業用のフォルダを1つ用意します。ここで保存する `Plate.watPart` と [P02 のボルト](../tutorials/part-simple-bolt.md) を使って [A01 で組み立てます](../tutorials/product-bolted-plate.md)。

## 板を作る

### 1. 空の部品を作る

1. 画面上部のメニューバーで **File** をクリックします。
2. **New Part**（⌘N）をクリックします。青いモデル空間が開き、左上の **PartBody** に下線が付きます。
ここに板と穴の加工が入ります。別の部品を開いていると `Part2` などの名前になります。

[![新規部品のタブと仕様ツリー。PartBodyが下線付きで表示される](../assets/tutorials/01-part.jpg)](../assets/tutorials/01-part.jpg)

### 2. 板の底を置く平面を選ぶ

1. 左上のツリーで **XY plane** をクリックします。中央の四角い枠がオレンジになれば選択できています。

[![ツリーでXY planeを選んだ状態](../assets/tutorials/02-xy.jpg)](../assets/tutorials/02-xy.jpg)

### 3. スケッチを始める

1. 右上の <img src="../assets/icons/sketch.png" alt="Sketch" width="26"> **Sketch** を押します。
平面に正対し、黄色の矢印が現れます。根元が原点で、右が **H**（X の正方向）、上が **V**（Y の正方向）です。

[![Sketcherに切り替わり、黄色いH軸とV軸が見えている](../assets/tutorials/03-sketch.jpg)](../assets/tutorials/03-sketch.jpg)

### 4. 矩形を選ぶ

1. 右側の上から2番目、初期状態では <img src="../assets/icons/line.png" alt="Line" width="24"> **Line** の**左下の三角**を押します。
2. 開いた列から <img src="../assets/icons/rectangle.png" alt="Rectangle" width="26"> **Rectangle** を1回クリックします。
左端には直近のツールが重複して表示されるので、形とホバー時の名前で探します。

[![右側から開いたGeometry。初期状態では左からLine、Line、Profile、Rectangleの順](../assets/tutorials/04-geometry.jpg)](../assets/tutorials/04-geometry.jpg)

### 5. 始点と寸法を数値で指定する

1. まだ図形をクリックせず、**N** または右の <img src="../assets/icons/numeric.png" alt="Numeric Input" width="24"> **Numeric Input** を押します。
2. **X (mm)** の数値欄をクリックします。
3. ⌘A で今の値を選択します。
4. `0` と入力します。
5. Tab キーで **Y (mm)** に移ります。
6. ⌘A で今の値を選択します。
7. `0` と入力します。
8. **Apply** で最初の角を決めます。
9. 原点から見て**右上へポインターを移動**します。
10. 仮の矩形が右上に伸びたら、クリックせずに **N** を押します。
11. **Width (mm)** の数値欄をクリックします。
12. ⌘A で今の値を選択します。
13. `100` と入力します。
14. Tab キーで **Height (mm)** に移ります。
15. ⌘A で今の値を選択します。
16. `60` と入力します。
17. **Apply** で確定します。

| 最初の N で位置を決める | 2回目の N で大きさを決める |
|---|---|
| [![矩形の始点にXとYが0の入力欄](../assets/tutorials/05-origin.jpg)](../assets/tutorials/05-origin.jpg) | [![右上に向かう仮の矩形とWidth 100、Height 60の入力欄](../assets/tutorials/05-size.jpg)](../assets/tutorials/05-size.jpg) |

18. 左下の <img src="../assets/icons/fit-all.png" alt="" width="24"> **Fit All** で矩形全体を表示します。
原点が左下、横寸法が 100、縦寸法が 60 なら成功です。図形が反対側に伸びたら、⌘Z で矩形を戻して手順4からやり直します。

[![矩形の左下が原点と重なり、横100、縦60の寸法が付いた状態](../assets/tutorials/05-rectangle.jpg)](../assets/tutorials/05-rectangle.jpg)

### 6. 3D に戻る

1. 右下の <img src="../assets/icons/exit.png" alt="" width="24"> **Exit Sketcher** を押します。
ツリーに `Sketch.1` が現れ、オレンジの輪郭が選択されたままになります。
赤い × の **Cancel Sketch** を押すと今回の作図を破棄するので注意してください。

[![3Dに戻りSketch.1の輪郭がオレンジで選択された状態](../assets/tutorials/06-exit.jpg)](../assets/tutorials/06-exit.jpg)

### 7. 板厚を付ける

1. **Sketch.1** が未選択ならツリーでその行をクリックします。
2. 右の **Sketch** の下にある加工アイコンの左下の三角を押します。
3. 開いた列から <img src="../assets/icons/pad.png" alt="" width="24"> **Pad** をクリックします。
4. **Profile** の **Selection** が `Sketch.1`、**Target body** が `PartBody` であることを確認します。
5. **Length** の数値欄をクリックします。
6. ⌘A で今の値を選択します。
7. `10` と入力します。
8. **Preview** を押します。
9. 板の厚さを確認して **OK** を押します。
10. 左下の **Fit All** を押します。

[![Padのプレビュー。Lengthは10 mm、入力はSketch.1、作図先はPartBody](../assets/tutorials/07-pad.jpg)](../assets/tutorials/07-pad.jpg)

ここでの体積は **60,000 mm³** です。`Sketch.1` は `Pad.1` の下に収まり、通常は非表示になります。

## 穴を開ける

### 8. 板の上面で新しいスケッチを始める

1. 下部の **Selection** をクリックします。
2. **Face** を選びます。辺や基準平面の誤選択を防げます。
3. 板の広い**上面の内側**をクリックします。
4. 下図のように上面だけがオレンジになったら右の <img src="../assets/icons/sketch.png" alt="" width="24"> **Sketch** を押します。
5. 作図面が見切れたら **Fit All** を押します。

[![上面だけがオレンジになった板。細い側面は選ばれていない](../assets/tutorials/08-face.jpg)](../assets/tutorials/08-face.jpg)

> この上面を支持面にすることで、板厚を変えたときに穴のスケッチも上面と一緒に移動します。

### 9. 1枚のスケッチに円を4個描く

**N で中心、もう一度 N で直径**を指定します。次の表の①から④まで、同じスケッチの中に描きます。

| 円 | X (mm) | Y (mm) | Diameter (mm) |
|---|---:|---:|---:|
| ① 左下 | 10 | 10 | 6 |
| ② 左上 | 10 | 50 | 6 |
| ③ 右下 | 90 | 10 | 6 |
| ④ 右上 | 90 | 50 | 6 |

1. 右の作図アイコンの左下の三角をクリックします。
2. 開いた列から <img src="../assets/icons/circle.png" alt="" width="24"> **Circle** を1回選びます。
3. **N** または右の <img src="../assets/icons/numeric.png" alt="" width="24"> **Numeric Input** を押します。
4. **X (mm)** の数値欄をクリックします。
5. ⌘A で今の値を選択します。
6. `10` と入力します。
7. Tab で **Y (mm)** に移ります。
8. ⌘A で今の値を選択します。
9. `10` と入力します。
10. **Apply** を押して中心を決めます。
11. ポインターを中心から少し右へ動かします。画面はクリックしません。
12. もう一度 **N** を押します。
13. **Diameter (mm)** の数値欄をクリックします。
14. ⌘A で今の値を選択します。
15. `6` と入力します。
16. **Apply** をクリックして円を確定します。

**Diameter** は直径です。半径の 3 を入力すると穴が小さくなります。

| ① 中心の位置 | ① 円の直径 |
|---|---|
| [![XとYにそれぞれ10 mmを入力](../assets/tutorials/09-center.jpg)](../assets/tutorials/09-center.jpg) | [![Diameterに6 mmを入力](../assets/tutorials/09-diameter.jpg)](../assets/tutorials/09-diameter.jpg) |

17. 右側の **Circle** 本体をクリックします。
18. ②は X = 10、Y = 50、直径 = 6 で手順3〜16を繰り返します。左上に円ができます。
19. 右側の **Circle** 本体をクリックします。
20. ③は X = 90、Y = 10、直径 = 6 で手順3〜16を繰り返します。右下に円ができます。
21. 右側の **Circle** 本体をクリックします。
22. ④は X = 90、Y = 50、直径 = 6 で手順3〜16を繰り返します。右上に円ができます。
23. 4個とも各端から 10 mm 内側にあることを確認します。寸法が重なった場合は下の **Show Dimensions** で一時的に隠せます。

[![4個の直径6 mmの円が1つのスケッチ内で板の四隅に並ぶ](../assets/tutorials/09-circles.jpg)](../assets/tutorials/09-circles.jpg)

### 10. 円をまとめて貫通させる

1. <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="24"> **Exit Sketcher** で戻ります。
   `Sketch.2` の円が4個ともオレンジになっていることを確認します。
2. 右側の **Pad** の左下の三角を押します。
3. 開いた列から <img src="../assets/icons/pocket.png" alt="" width="24"> **Pocket** を選びます。
4. **Selection** が `Sketch.2` であることを確認します。
5. **Through All** にチェックを入れます。**Length** がグレーになります。
6. **Preview** を押して4つの開口を確認します。
7. **OK** を押します。

| Sketch-Based Features から Pocket を選ぶ | Through All で板を貫く |
|---|---|
| [![Sketch.2を選んで開いた加工アイコンの列](../assets/tutorials/10-features.jpg)](../assets/tutorials/10-features.jpg) | [![Through Allにチェックが入ったPocketプレビュー](../assets/tutorials/10-pocket.jpg)](../assets/tutorials/10-pocket.jpg) |

**Through All** は板を厚くしても最後まで削ります。深さを 10 mm に固定した場合との違いは、最後の再編集で確かめられます。

## 寸法を確かめる

### 11. 加工履歴と体積を確認する

1. ツリーで `Pad.1` の左の三角をクリックします。矩形の `Sketch.1` が見えます。
2. `Pocket.1` の左の三角をクリックします。4円の `Sketch.2` が見えます。
3. 画面左下、**Fit All** の隣の立方体の**左上の三角**をクリックします。
4. 上に開く **Standard Views** から <img src="../assets/icons/bottom.png" alt="" width="24"> **Bottom** をクリックします。裏面にも開口が4つ見えます。
5. 同じ三角を押します。
6. <img src="../assets/icons/isometric.png" alt="" width="24"> **Isometric** で斜めから見る向きに戻します。

[![Bottom で裏面の4穴を確認。右下には基準平面の枠が重なる](../assets/tutorials/four-hole-plate/bottom.jpg)](../assets/tutorials/four-hole-plate/bottom.jpg)

[![完成した4穴プレートとPad.1、Pocket.1の下にある入力スケッチ](../assets/tutorials/11-plate.jpg)](../assets/tutorials/11-plate.jpg)

7. 左上のツリーの **PartBody** をクリックします。
8. メニューバーの **Edit** をクリックします。
9. **Properties** を選びます。

表示される ID はファイルごとに異なります。

[<img src="../assets/tutorials/11-properties.jpg" alt="Part Propertiesの体積58,869.026645、重心50、30、5とValid connected solid" width="370">](../assets/tutorials/11-properties.jpg)

| 確認項目 | 期待値 |
|---|---|
| Volume | 約 **58,869.027 mm³**。板から半径 3 mm、深さ 10 mm の円柱4本分を引いた値 |
| Centroid | **(50, 30, 5) mm**。穴を対称に配置したため板の中央に残る |
| Bounds | **(0, 0, 0)** から **(100, 60, 10) mm** |
| Validation | `Valid connected solid` |

体積が違うときは円の個数・直径と **Through All**、重心がずれるときは中心座標を見直します。
[スケッチをダブルクリックして修正](history.md)できます。

**穴の間隔を測る**

1. プロパティを閉じます。
2. 3D画面の空白をクリックして選択を解除します。
3. 下部の **Selection** をクリックします。
4. **All** を選びます。
5. 画面下の黄色い定規 <img src="../assets/icons/measure-between.png" alt="" width="24"> [Measure Between](measure.md) をクリックします。**Selection 1** と **Selection 2** は **Any geometry** のままにします。
6. 上面の左下にある穴の縁をクリックします。
7. 左上の穴の縁をクリックします。短辺に沿う2穴の中心間の距離は **40 mm** です。
8. **Selection 1** を開きます。
9. **Edge only** を選びます。
10. **Selection 2** を開きます。
11. **Edge only** を選びます。円周の間隔は **34 mm** です。
12. Esc で計測を終えます。

## 保存して再編集する

### 12. 名前を付けて保存する

1. 画面上部の **File** をクリックします。
2. **Save As…** を選びます。
3. 保存先に作業フォルダを選びます。
4. ファイル名の欄をクリックします。
5. ⌘A で元の名前を選択します。
6. `Plate.watPart` と入力します。
7. **Save** をクリックします。

タブがファイル名に変わり、ツリーの先頭は `Plate` になります。未保存を表す `*` が消えます。

[![保存後のPlate.watPartタブとツリーのPlate](../assets/tutorials/12-saved.jpg)](../assets/tutorials/12-saved.jpg)

### 13. いったん閉じ、保存ファイルから開き直す

1. **File** をクリックします。
2. **Close** を選びます。
3. **File** をクリックします。
4. **Open…** を選びます。
5. 保存した `Plate.watPart` をクリックします。
6. **Open** を押します。

先に閉じるのは、開いているファイルを再指定した場合はそのタブに切り替わるためです。

| 最後の部品を閉じた画面 | 開き直した画面 |
|---|---|
| [![最後の部品を閉じ、中央に淡いグレーの立方体とWATCADの文字が表示された状態](../assets/tutorials/13-blank.jpg)](../assets/tutorials/13-blank.jpg) | [![Plate.watPartが開き、2つの加工がツリーに復元された状態](../assets/tutorials/13-reopened.jpg)](../assets/tutorials/13-reopened.jpg) |

### 14. 板厚を変え、穴の追従を確かめる

1. ツリーの **Pad.1** をダブルクリックします。
2. **Length** の数値欄をクリックします。
3. ⌘A で今の値を選択します。
4. `12` と入力します。
5. **Preview** で厚くなった板を確認します。
6. **OK** を押します。
7. 画面左下の立方体アイコンの**左上の三角**をクリックします。
8. 上に開く一覧で **Bottom** をクリックします。
9. 4つの穴が貫通していることを確認します。
10. 左上のツリーの **PartBody** をクリックします。
11. メニューバーの **Edit** をクリックします。
12. **Properties** を選びます。
13. 体積が約 **70,642.832 mm³**、重心が **(50, 30, 6) mm** になっていることを確認します。
14. プロパティを閉じます。

| 12 mm で再計算したプレビュー | 確定後の部品 |
|---|---|
| [![Pad.1のLengthを12 mmに変更してプレビュー](../assets/tutorials/14-edit.jpg)](../assets/tutorials/14-edit.jpg) | [![板厚12 mmでも4穴が貫通した状態。タブには変更を示す星印が付く](../assets/tutorials/14-thicker.jpg)](../assets/tutorials/14-thicker.jpg) |

**組立に進む場合は、板厚を元に戻します。**

15. **Edit** をクリックします。
16. **Undo**（⌘Z）で保存時の 10 mm に戻します。
17. 画面左下の立方体アイコンの**左上の三角**をクリックします。
18. 上に開く一覧で **Isometric** をクリックします。

<details>
<summary>板厚 12 mm の部品も保存する場合</summary>

手順14でプロパティを閉じた直後に、次の操作を行います。元の `Plate.watPart` は板厚 10 mm のままです。

1. 画面上部の **File** をクリックします。
2. **Save As…** を選びます。
3. 保存先に作業フォルダを選びます。
4. ファイル名の欄をクリックします。
5. ⌘A で元の名前を選択します。
6. `Plate-12.watPart` と入力します。
7. **Save** をクリックします。

</details>

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| Rectangle や Circle を押したはずが、前回の図形が始まる | Esc で作図を止め、右側の作図アイコン左下の三角から目的の名前を選びます。 |
| 2回目の **N** でも座標入力が出る | 1回目の入力で **Apply** を押します。矩形なら右上へ、円なら中心から少し外へマウスを移動し、クリックせず **N** を押します。 |
| 穴が途中で止まった | ツリーの **Pocket.1** をダブルクリックし、**Through All** にチェックを入れて **Preview** → **OK**。裏面から確認します。 |
| 板の裏面を見たまま戻れない | 左下の立方体の左上の三角 → **Isometric** → **Fit All** を押します。 |

## 練習問題

板厚を 10 mm から 12 mm に変更したとき、穴が最後まで貫通していると体積は何倍になりますか。**Edit → Properties** の値からも確かめてください。

<details>
<summary>答えと考え方</summary>

**1.2 倍**です。4つの穴を除いた断面積は `100 × 60 − 4 × π × 3²` mm² で一定です。これに板厚を掛けると、10 mm で約 58,869.027 mm³、12 mm で約 70,642.832 mm³ です。**Through All** のため、穴の深さも板厚に合わせて伸びます。

</details>

次は [エッジを丸める](fillet-chamfer.md)か、[板厚違いの2部品を並べる](windows.md)操作に進めます。

[← 視点の操作](navigation.md) · [操作マニュアル](../README.md) · [要素の選択 →](selection.md)

[← チュートリアル一覧](../tutorials/README.md) · [P02 簡易ボルトへ →](../tutorials/part-simple-bolt.md)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](../tutorials/README.md) · [操作マニュアル](../README.md)
