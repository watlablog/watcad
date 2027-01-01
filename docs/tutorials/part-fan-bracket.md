[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P06　L字ブラケットを作る

**応用 ｜ Part Design ｜ Fan Bracket**　主なツールは Plane・Profile・Edge Fillet・Pocket です。

← [部品一覧](README.md)　／　次へ → [P07 ファンフレーム](part-fan-frame.md)

板厚 3 mm の L 字材から、中央の通風口と取付穴、足の長穴を切り、左右に補強リブを加えます。冷却ファンの組立で最初に固定する部品です。保存名は **`Fan Bracket.watPart`** です。

[![完成したL字ブラケット。取付面に通風口と4穴、足に長穴2つ、両端に三角リブ](../assets/tutorials/fan-bracket/complete.jpg)](../assets/tutorials/fan-bracket/complete.jpg)

完成見本は **Help → Samples → Parts → Fan Bracket** で開けます。以下は白紙から自分で作る手順です。画像をクリックすると拡大できます。

[1 L字断面](#1-l-字の断面を幅-88-mm-まで押し出す) · [2 四隅](#2-板の外側の4隅を丸める) · [3 通風口と取付穴](#3-通風口と4つの取付穴を開ける) · [4 長穴](#4-足に幅-6-mm-の長穴を2つ開ける) · [5 リブ](#5-左右に三角形の補強リブを加える) · [体積](#形と体積を確認する) · [保存](#色を付けて保存する)

## 寸法図

[![ブラケットの正面、側面と足の平面図。幅88、高さ90、奥行47、取付穴ピッチ70、通風口Ø74、長穴16×6](../assets/tutorials/fan-bracket/drawing.svg)](../assets/tutorials/fan-bracket/drawing.svg)

## 白紙から始める

1. **File → New Part** を選び、ツリーの `PartBody` の下線を確認します。組立で使う部品は同じ作業フォルダに保存します。
2. スケッチは平面を選んで <img src="../assets/icons/sketch.png" alt="Sketch" width="23"> **Sketch** を開きます。必要な作図ツールは、右端の作図アイコンの三角から選べます。
3. マウスで概形を描き、選択を解除して <img src="../assets/icons/dimension.png" alt="Dimension" width="23"> **Dimension** で寸法線を置きます。数字をダブルクリックして表の値に合わせます。単位は長さが mm、角度が ° です。

[寸法の入れ方](README.md#概形を描いて寸法を入れる)　｜　表の **H、V** はスケッチ原点からの横・縦の寸法です。点を選んで上下に水平寸法、左右に垂直寸法を置きます。原点上は吸着、軸上は点と軸の **Coincidence** で合わせます。すでに決まった寸法は赤い括弧になるので、重ねて入れる必要はありません。

## 1. L 字の断面を幅 88 mm まで押し出す

1. ツリーで **YZ plane** を選び、右の **Reference Geometry** にある <img src="../assets/icons/plane.png" alt="Plane" width="23"> **Plane** を開きます。**Offset from plane** で **Offset** を `-44` にし、**Reverse direction** はオフにします。
2. **Preview** で X = −44 を確認して **OK** で確定します。作図先が `ShapeSet.1` になったら、`PartBody` を右クリックして **Define In Work Object** を選びます。以後も平面を作った後は作図先を確認します。

[![YZ plane を基準に Offset を -44 mm にした Plane の設定](../assets/tutorials/fan-bracket/plane.jpg)](../assets/tutorials/fan-bracket/plane.jpg)

3. `Plane.1` にスケッチを開きます。H は Y 方向、V は Z 方向です。<img src="../assets/icons/profile.png" width="23" alt="Profile"> **Profile** で足先の下から順に 6 点をクリックし、始点に吸着させて閉じます。細い部分は拡大しながら描きます。

| 点 | H | V | 次の点への向き |
|---|---:|---:|---|
| 1 | −44 | 0 | 足の下面を右へ |
| 2 | 3 | 0 | 背面を上へ |
| 3 | 3 | 90 | 上端を左へ |
| 4 | 0 | 90 | 内側を下へ |
| 5 | 0 | 3 | 足の上を左へ |
| 6 | −44 | 3 | 足先を閉じる |

4. **Constraints** で水平・垂直が付かなかった辺に **Horizontal**・**Vertical** を付けます。点1を H 軸上、点5を V 軸上に **Coincidence** で置きます。
5. **Dimension** で下面を `47`、背面を `90` に、上端と足先の短い辺をそれぞれ `3` にします。これで縦板と足の厚さが同じになります。

[![Sketch.1 の L 字輪郭。右の縦板と下の足はどちらも 3 mm](../assets/tutorials/fan-bracket/profile.jpg)](../assets/tutorials/fan-bracket/profile.jpg)

6. **Exit Sketcher** で戻り、`Sketch.1` に <img src="../assets/icons/pad.png" width="23" alt="Pad"> **Pad** を使います。**First Limit → Type** は **Length**、長さは `88`。**Preview** で X = −44 から +44 に伸びることを確認して **OK** を押します。

## 2. 板の外側の4隅を丸める

1. 空白で選択を外し、右の **Dress-Up Features** から <img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="23"> **Edge Fillet** を開きます。
2. 上端の左と右、足先の左と右にある**長さ 3 mm の短辺**を順にクリックします。見えにくい辺はモデルを回して手前に向けます。
3. **Radius** を `5`、**Propagation** を **Tangency** にします。**Objects to fillet** が `4 edges` になり、**Preview** で外側の4隅だけ丸くなれば **OK** を押します。

[![左上、右上、左手前、右手前にある短辺を選んだ Edge Fillet。4 edges と表示される](../assets/tutorials/fan-bracket/edges.jpg)](../assets/tutorials/fan-bracket/edges.jpg)

## 3. 通風口と4つの取付穴を開ける

1. **ZX plane** に `Sketch.2` を開きます。この平面では **H が高さ Z、V が左右位置 X** です。
2. **Circle** で大きな通風口を描き、中心を H 軸上に一致させます。**Dimension** で中心に水平寸法 `46`、円周に直径 `74` を付けます。
3. 同じスケッチで小さな円を4つ描きます。円の中心に H と V の寸法、円周に直径を入れ、次の表に合わせます。

| 位置 | H | V | Ø |
|---|---:|---:|---:|
| 左上 | 81 | −35 | 4.2 |
| 右上 | 81 | 35 | 4.2 |
| 右下 | 11 | 35 | 4.2 |
| 左下 | 11 | −35 | 4.2 |

4. **Exit Sketcher** で戻り、<img src="../assets/icons/pocket.png" width="23" alt="Pocket"> **Pocket** を開きます。**First Limit → Type** に **Through All** を選び、**Reverse Direction** をオンにします。
5. **Preview** で +Y 方向に縦板だけが抜け、足が残ることを確認して **OK** を押します。

## 4. 足に幅 6 mm の長穴を2つ開ける

1. **XY plane** に `Sketch.3` を開き、足の左側を拡大します。<img src="../assets/icons/arc.png" width="23" alt="Arc"> **Arc** を使い、下表の **中心 → 始点 → 終点** の順にクリックします。弧は反時計回りです。
2. **Dimension** で弧の中心に H・V、弧の途中に半径 `3` を付けます。端点は表の向きに描きます。

| 長穴 | 中心 (H, V) | 始点 | 終点 |
|---|---|---|---|
| 左の左端 | (−31, −34) | 真上 | 真下 |
| 左の右端 | (−21, −34) | 真下 | 真上 |
| 右の左端 | (21, −34) | 真上 | 真下 |
| 右の右端 | (31, −34) | 真下 | 真上 |

![長穴の中心間10と両端の半径3。弧を描く向きと線をつなぐ位置](figures/slot.svg)

3. **Line** で左の2つの弧の上端同士、下端同士を吸着させて結びます。左右で同じように繰り返し、2 個の閉じた輪郭を作ります。
4. 接続部で直線と弧を Ctrl／⌘ で選び、**Constraints → Tangency** を付けます。各端が滑らかにつながり、長さ 16、幅 6 になっているか確認します。中心間は 10 です。

[![足に並ぶ2つの長穴。左右とも半円2本と横線2本の輪郭](../assets/tutorials/fan-bracket/slots.jpg)](../assets/tutorials/fan-bracket/slots.jpg)

5. **Exit Sketcher** で戻り、**Pocket** の **Type** を **Length**、長さを `5`、**Reverse Direction** をオンにします。**Preview** で +Z 側の足を貫通したら **OK** を押します。

## 5. 左右に三角形の補強リブを加える

1. **YZ plane** を選び、最初と同じ **Plane** で **Offset** を `-43.5` にします。`Plane.2` にスケッチを開きます。
2. **Profile** で内角 (0, 3) → 足の先寄り (−29, 3) → 縦板の上寄り (0, 28) → 内角の順にクリックして閉じます。
3. 底辺に **Horizontal**、縦辺に **Vertical** を付けます。内角を V 軸上に一致させ、原点からの垂直寸法を `3` にします。底辺の長さを `29`、縦辺を `25` にします。
4. **Exit Sketcher** から **Pad** の **Length** を `3` にします。X = −43.5 から −40.5 まで伸びたら確定します。
5. 今度は **YZ plane** から **Offset** を `40.5` にして `Plane.3` を作ります。同じ寸法の三角形を描き、**Pad** で +X 側へ `3` 伸ばします。

[![Pad.3 の Preview。左右の三角リブが足と縦板を結ぶ](../assets/tutorials/fan-bracket/web.jpg)](../assets/tutorials/fan-bracket/web.jpg)

**自由度の確認**　白い線が残ったら、特に長穴の接続部と三角形の内角を点検します。穴の中心間距離やリブの長さだけを決めても、弧の端の角度やリブの位置が動くことがあります。取付穴の中心ピッチは縦横とも 70 です。

## 形と体積を確認する

1. 3D の空白をクリックし、下部の分銅 <img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="23"> **Measure Inertia** を開きます。
2. **Volume** が約 **23,888.20 mm³** に近いか確認し、**Cancel** で閉じます。 同梱部品の値が目安です。差が大きいときは、スケッチで白いままの線の位置や加工の向きを見直します。

> **ここで確認**　幅 88、高さ 90、足先から背面まで 47 mm。`PartBody` の加工順は `Pad.1 → EdgeFillet.1 → Pocket.1 → Pocket.2 → Pad.2 → Pad.3` です。

## 色を付けて保存する

組立で見分けやすいように部品全体の色をそろえます。カラー選択画面の表示は OS によって異なります。

1. 上部の対象欄を **PartBody** にして **Color → Custom...** を開きます。
2. 色コード欄に `#c7d4de` を入力します。RGB 形式なら赤・緑・青の順に `(199, 212, 222)` です。
3. **OK** で色を決定し、**File → Save As…** で作業フォルダに `Fan Bracket.watPart` として保存します。

ツリーの一番上が `Fan Bracket` に変わります。次の部品も同じフォルダーに保存します。

## うまくいかないとき

|症状|見直すところ|
|---|---|
|R5 で全体が丸くなる|パネルで **Clear** を押し、板の厚さ方向に向いた短辺4本だけを選びます。|
|通風口が横にずれる|`Sketch.2` で中心が `(46, 0)` か確認します。ZX 平面の H は高さです。|
|長穴が抜けない|`Pocket.2` は XY 平面から +Z に削ります。**Reverse Direction** をオンにし、両端の半円の向きを確認します。|

**作図中の修正**　**Select / Edit** で空白から左ドラッグすると、枠に完全に入った図形、寸法の数字、拘束記号を選べます。まとめて Delete し、必要なら **Edit → Undo** で戻せます。線や円と一緒に関連する拘束や寸法も消える点に注意してください。

作図中の寸法が重なったら、Sketcher 下部の <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="23"> **Show Dimensions** で表示を切り替えます。平面を隠すには、ツリーの対象を選んで **Space** を押します。もう一度押すと表示に戻ります。

## 自主練習

足の板厚に対して `Pocket.2` の長さを 2 mm にしたら、貫通するでしょうか。　組立に使うファイルを変更しないよう、確認の後は **Cancel** で閉じてください。

<details>
<summary>操作と答えを見る</summary>

1. ツリーの `Pocket.2` をダブルクリックします。
2. **Length** を `2` にします。
3. **Preview** をクリックします。
4. 中ボタンと右ボタンでドラッグし、足を上から見ます。上側に 1 mm の材料が残ります。
5. **Cancel** をクリックします。

</details>

次へ → [P07 ファンフレーム](part-fan-frame.md)

4部品がそろったら [A02 冷却ファンを組み立てる](product-cooling-fan.md#組立を始める) へ進めます。

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
