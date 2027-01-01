[WATCAD の導入](../../README.md#インストール) · [チュートリアル一覧](../tutorials/README.md) · [操作マニュアル](../README.md)

# P01　はじめての部品作成 ── 4穴プレート

**入門 ｜ Part Design**　白紙から 100 × 60 × 10 mm の板を作り、直径 6 mm の貫通穴を 4 個開けます。まずマウスでおおよその形を描き、**寸法線で大きさと位置を決める**手順を練習します。最後に保存して開き直し、板厚を変えても穴が貫通することを確かめます。

[![Four-Hole Plate と同じ寸法の完成例](../assets/tutorials/four-hole-plate/complete.jpg)](../assets/tutorials/four-hole-plate/complete.jpg)

[板を作る](#板を作る) · [穴を開ける](#穴を開ける) · [寸法を確かめる](#寸法を確かめる) · [保存して再編集する](#保存して再編集する) · [困ったとき](#困ったとき)

![上面図と断面図。各穴の中心は隣の縁から10 mm、直径6 mm](../assets/diagrams/plate.svg)

完成例は **Help → Samples → Parts → Four-Hole Plate** で開けます。自作した `Plate.watPart` も [A01 のボルト組立](../tutorials/product-bolted-plate.md#保存済みファイルから挿入する) に使えます。数値の単位は mm です。

## 板を作る

### 1. 原点から長方形を描く

1. **File → New Part** を選びます。ツリーの **PartBody** の下線が、これから加工を入れる場所を示します。
2. ツリーの **XY plane** をクリックし、右側の <img src="../assets/icons/sketch.png" alt="" width="25"> **Sketch** を押します。黄色い **H** が右向き、**V** が上向きです。2 本の矢印の根元が原点です。

| XY plane を選ぶ | Sketcher に入る |
|---|---|
| ![選択した XY plane がオレンジ色になる](../assets/tutorials/02-xy.jpg) | ![作図面に正対したときの H 軸と V 軸](../assets/tutorials/03-sketch.jpg) |

3. 右の作図アイコンの左下の三角を押し、<img src="../assets/icons/rectangle.png" alt="" width="25"> **Rectangle** を選びます。前回使ったアイコンが表に出ている場合は、そのまま押せます。

![Geometry の中から Rectangle を選ぶ](../assets/tutorials/04-geometry.jpg)

4. ポインターを原点に近づけ、吸着マークが出たらクリックします。右上に動かすと矩形が伸びます。横長になったところでもう一度クリックします。
5. 空白をクリックして選択を解除します。下図のように角が閉じ、辺に水平・垂直の記号が付きます。左下が原点に一致していれば、動かせるのは幅と高さの 2 つです。

<img src="../assets/tutorials/four-hole-plate/rectangle-free.png" alt="矩形の左下が原点に一致し、白い辺が動かせる状態。水平の H、垂直の V と一致の丸印" width="610">

> [!TIP]
> **作図中に直接数値を指定したいとき**は **N** キーまたは <img src="../assets/icons/numeric.png" alt="" width="22"> **Numeric Input** を使えます。以下では、描いた図形に寸法を付けて編集します。

### 2. 寸法線で幅と高さを決める

1. <img src="../assets/icons/dimension.png" alt="" width="25"> **Dimension** を押し、矩形の下辺の途中をクリックします。端点から離れた位置を選ぶのがコツです。
2. ポインターを下辺の下に移し、水平な寸法線が見えたら空白をクリックして配置します。
3. 寸法の**数字**をダブルクリックし、**Edit Dimension** で **Value (mm)** を `100` にして Enter で確定します。原点が動かず、右辺が移動します。
4. もう一度 **Dimension** を押し、左辺の途中をクリックします。寸法線を左側に置き、同じ方法で `60` にします。

| 幅を 100 にしたところ | 高さを 60 にしたところ |
|---|---|
| ![原点と幅が決まり、高さには自由度が1つ残る](../assets/tutorials/four-hole-plate/rectangle-width.png) | ![幅100、高さ60を指定し、4辺すべてが緑色になった矩形](../assets/tutorials/four-hole-plate/rectangle-fixed.png) |
| **Under-constrained: 1 DOF**　上辺はまだ動きます。 | **Fully constrained**　位置と大きさが決まりました。 |

> [!IMPORTANT]
> **完全拘束を確認してから次へ進みます。** 空白をクリックしてポインターを外すと、自由度が残る通常線は白、完全拘束された線は緑になります。オレンジは選択中、水色の補助線や白い端点は別の表示です。スケッチ全体は画面下の **Fully constrained** で確認します。
>
> 幅と高さを指定しても、左下が原点に一致していなければ矩形全体が移動できます。そのまま寸法を変更すると、固定したかった側の辺まで動くことがあります。**Under-constrained** が残るときは、どの位置や大きさがまだ自由かを確認します。[拘束を付ける](constraints.md) · [寸法の選び方](dimensions.md)

### 3. Pad で板厚を付ける

1. <img src="../assets/icons/exit.png" alt="" width="24"> **Exit Sketcher** を押します。3D に戻り、ツリーの `Sketch.1` が選択されます。
2. 右の <img src="../assets/icons/pad.png" alt="" width="25"> **Pad** を押します。別の加工が表に出ていたら左下の三角から選びます。
3. **Profile** が `Sketch.1`、**First Limit → Type** が **Length** であることを確認し、**Length** に `10` を指定します。**Preview** で板が手前にできたら **OK** を押します。

| 押し出す輪郭 | Pad Definition |
|---|---|
| ![Sketch.1 の輪郭が選択された状態](../assets/tutorials/06-exit.jpg) | <img src="../assets/tutorials/four-hole-plate/pad-length.png" alt="First Limit の Length は10 mm、Profile は Sketch.1" width="300"> |

`Pad.1` の下に `Sketch.1` が入り、作図線が自動で隠れます。板の体積は 100 × 60 × 10 = **60,000 mm³** です。

## 穴を開ける

### 4. 板の上面に最初の円を描く

1. 板の広い**上面の内側**をクリックします。下図のように上面だけがオレンジになったら **Sketch** を押します。板厚を変えたとき、スケッチもこの面に付いて移動します。

![側面や縁から離れた場所をクリックし、上面だけを選ぶ](../assets/tutorials/08-face.jpg)

> [!TIP]
> **Selection** は通常 **All** で進められます。狙った面の手前で辺を拾うときだけ **Face** に絞ると選びやすくなります。選び終えたら **All** に戻します。[選択のコツ](selection.md)

2. 作図アイコンの左下の三角から <img src="../assets/icons/circle.png" alt="" width="25"> **Circle** を選びます。
3. 左下の角から右に約 10、上に約 10 の**板の内側**でクリックし、中心を置きます。板の角や辺に吸着させないようにします。中心から少し離してもう一度クリックすると円ができます。

### 5. 円の直径と位置を決める

円には、直径・中心の横位置・中心の縦位置という 3 つの自由度があります。1 つずつ寸法を付けましょう。描いた直後の円は自動で選択されるので、まず空白をクリックして選択を解除します。

1. **Dimension** で**円周**を選びます。上部の **Radius (R)** がオフで、寸法に **Ø** が付いていることを確認します。斜め右上の空白に置き、数字をダブルクリックして `6` にします。
2. **Dimension** で**中心の白い点だけ**を選びます。原点からの距離が候補になります。ポインターを原点より下へ移し、水平な寸法線を置いて `10` にします。
3. もう一度 **Dimension** で同じ中心を選びます。今度は原点より左へ移し、垂直な寸法線を置いて `10` にします。円が緑になり、下部に **Fully constrained** と表示されます。

| 直径 Ø6 | 横位置 10 | 縦位置 10 |
|---|---|---|
| ![白い円に直径6を指定](../assets/tutorials/four-hole-plate/diameter.png) | ![中心を選んで原点の下に水平方向の寸法を置く](../assets/tutorials/four-hole-plate/center-x.png) | ![原点の左に垂直方向の寸法を置くと円が緑になる](../assets/tutorials/four-hole-plate/center-xy.png) |

寸法線が斜めに出たら、まだクリックせずに、上下または左右へさらにポインターを動かします。寸法の文字は後からドラッグして読みやすい位置へ動かせます。

### 6. 残りの円を描いて貫通させる

1. 同じ `Sketch.2` に、左上・右下・右上の順で円を追加します。円を 1 つ描くたびに、手順 5 と同じ方法で **直径、横、縦** の 3 寸法を付けます。すべての位置を共通の原点から測ります。

| 位置 | 直径 Ø | 横 H | 縦 V |
|---|---:|---:|---:|
| 左下（作成済み） | 6 | 10 | 10 |
| 左上 | 6 | 10 | 50 |
| 右下 | 6 | 90 | 10 |
| 右上 | 6 | 90 | 50 |

2. 選択を外し、**4 円とも緑色で、寸法は計 12 個**あることを確認します。左右に同じ値があっても、各円は独立して編集できます。

[![4つの円の直径と中心を原点から個別に寸法拘束したスケッチ](../assets/tutorials/four-hole-plate/holes-fixed.png)](../assets/tutorials/four-hole-plate/holes-fixed.png)

ここでの設計意図は「原点からの位置を保つ」です。たとえば板幅を 110 に増やしても、右の穴の中心は横 90 のままです。右端までの距離は 20 に変わります。端からの距離を保ちたいときは、[端の形状を参照する方法](dimensions.md#3dの角や辺を基準にする)を使います。

3. **Exit Sketcher** で戻ります。`Sketch.2` が選択された状態で **Pad** の左下の三角を開き、<img src="../assets/icons/pocket.png" alt="" width="25"> **Pocket** を選びます。
4. **First Limit → Type** で **Through All** を選びます。**Preview** で板に 4 つの穴が開いたら **OK** を押します。

| 加工を選ぶ | Pocket Definition |
|---|---|
| ![Sketch.2 を選んで開いた加工アイコンの列](../assets/tutorials/10-features.jpg) | <img src="../assets/tutorials/four-hole-plate/pocket-through.png" alt="Type で Through All を選んだ Pocket Definition" width="300"> |

## 寸法を確かめる

1. ツリーの `Pad.1` と `Pocket.1` を展開し、矩形の `Sketch.1` と 4 円の `Sketch.2` がそれぞれの下にあることを確認します。
2. 画面下の立方体の左上の三角から **Bottom** を選び、裏面にも開口が 4 つあるかを確認します。同じ一覧の **Isometric** で斜めの視点に戻れます。

| 裏面 | 加工履歴 |
|---|---|
| ![裏面にも開口が4つある](../assets/tutorials/four-hole-plate/bottom.jpg) | ![Pad と Pocket の下に各スケッチがある](../assets/tutorials/11-plate.jpg) |

3. ツリーの **PartBody** を選び、**Edit → Properties** を開きます。

<img src="../assets/tutorials/11-properties.jpg" alt="体積と重心を表示する Part Properties" width="365">

| 項目 | 期待値 |
|---|---|
| Volume | 約 **58,869.027 mm³** |
| Centroid | **(50, 30, 5) mm** |
| Bounds | **(0, 0, 0)** から **(100, 60, 10) mm** |
| Validation | `Valid connected solid` |

4. プロパティを閉じて空白をクリックし、画面下の定規 <img src="../assets/icons/measure-between.png" alt="" width="24"> [Measure Between](measure.md) を押します。上面の左下の穴の縁、左上の穴の縁を順に選ぶと、**Any geometry** で中心間距離 **40 mm** が出ます。
5. 両方の計測対象を **Edge only** にすると、円周間の隙間 **34 mm** を測れます。Esc で計測を終えます。

## 保存して再編集する

1. **File → Save As…** で作業フォルダに `Plate.watPart` として保存します。ツリーの先頭が `Plate` になり、タブの `*` が消えます。
2. **File → Close** で閉じ、**File → Open…** から今保存したファイルを開きます。

| 保存直後 | 開き直した部品 |
|---|---|
| ![ファイル名とツリー名が変わった状態](../assets/tutorials/12-saved.jpg) | ![保存した板と加工履歴](../assets/tutorials/13-reopened.jpg) |

3. ツリーの `Pad.1` をダブルクリックし、**Length** を `12` に変えます。**Preview → OK** で確定します。
4. **Bottom** で裏面を確認します。**Through All** のため、板が厚くなっても穴が貫通しています。

![板厚12 mmに変更した4穴プレート](../assets/tutorials/14-thicker.jpg)

**練習問題**　板厚を 10 から 12 mm にすると、体積は何倍になるでしょうか。**Edit → Properties** で確かめましょう。

<details>
<summary>答えと考え方</summary>

**1.2 倍**です。4 つの穴を除いた断面積は `100 × 60 − 4 × π × 3²` mm² で一定なので、約 58,869.027 mm³ から約 70,642.832 mm³ になります。

</details>

5. プロパティを閉じます。組立に進む場合は **Edit → Undo** で 10 mm に戻します。厚さ 12 mm の部品も残す場合は、戻す前に **File → Save As…** で `Plate-12.watPart` として保存し、組立には元の `Plate.watPart` を使います。

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| 幅と高さを指定しても矩形が白い | 左下と原点の一致を確認します。離れていれば左下の端点と原点を Ctrl／⌘ で複数選択し、**Constraints → Coincidence** を指定します。 |
| 寸法が赤い括弧付きで編集できない | 既存の拘束で値が決まった参考寸法です。元の寸法を編集します。 |
| 余分な円を描いた | **Select / Edit** で空白から左ドラッグし、余分な円全体を囲んで Delete を押します。円に依存する寸法も消えます。[範囲選択と削除](trim.md) |
| 穴の位置や体積が違う | `Sketch.2` をダブルクリックし、中心位置と直径を確認します。止まり穴になったときは `Pocket.1` の **Type** を **Through All** にします。 |

[← 視点の操作](navigation.md) · [操作マニュアル](../README.md) · [要素の選択 →](selection.md) · [P02 簡易ボルトへ →](../tutorials/part-simple-bolt.md)

[WATCAD の導入](../../README.md#インストール) · [チュートリアル一覧](../tutorials/README.md)
