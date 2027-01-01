[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# P02　簡易ボルトを作る ｜ Simple Bolt

**入門 · Part Design**　使うコマンドは **Sketch**、**Circle**、**Pad** です。

[4穴プレート](../manual/tutorial.md) の直径 6 mm の穴に入るボルトを、2枚の円のスケッチから作ります。頭を下に置いて作図し、[組立](product-bolted-plate.md) で上下を返して穴に差し込みます。ねじ山や工具穴を省いた、軸と座面の合わせ方を学ぶための形状です。

[![保存した Bolt.watPart を開き直した画面。下が太い頭、上が細い軸](../assets/tutorials/simple-bolt/complete.jpg)](../assets/tutorials/simple-bolt/complete.jpg)

[![左は作図時の寸法、右は組立後の断面。全長20 mmで頭と軸を作る](../assets/tutorials/simple-bolt/dimensions.svg)](../assets/tutorials/simple-bolt/dimensions.svg)

| 作る部分 | スケッチの位置 | 中心 X, Y | 直径 | +Z への押し出し |
|---|---|---|---|---|
| 軸のもとになる円柱 | XY plane | 0, 0 | 5.7 mm | 20 mm |
| 頭 | 同じ XY plane | 0, 0 | 10 mm | 4 mm |

**全長は 20 mm** です。2本目の円柱が1本目の根元を包むため、頭の上に出る細い部分は 16 mm になります。以下は白紙の画面から始めます。画像をクリックすると拡大できます。

[軸](#軸を作る) · [頭](#同じ平面から頭を作る) · [寸法と保存](#寸法を確認して保存する) · [困ったとき](#困ったとき)

## 軸を作る

1. **File → New Part** を選び、ツリーの **XY plane** をクリックして **Sketch** を開きます。
2. 右端の作図アイコンの三角から <img src="../assets/icons/circle.png" width="25" alt="Circle"> **Circle** を選びます。

[![作図アイコンを展開した状態。矩形のすぐ右の丸いアイコンが Circle](../assets/tutorials/simple-bolt/circle.jpg)](../assets/tutorials/simple-bolt/circle.jpg)

3. 黄色の H・V の根元で原点への吸着を確認して中心をクリックし、少し離れたところをクリックして円を描きます。
4. 空白をクリックして選択を解除し、<img src="../assets/icons/dimension.png" width="25" alt="Dimension"> **Dimension** で円周を選びます。**Radius (R)** をオフにし、直径寸法を円の外へ置きます。
5. 数字をダブルクリックして `5.7` に変更します。**Ø 5.7** と表示され、選択を外すと円が緑になることを確認します。白いままなら中心と原点に **Coincidence** を付けます。

![同じ原点を使う軸の Ø5.7 と頭の Ø10 の寸法線と押し出す長さ](figures/bolt.svg)

6. **Exit Sketcher** を押し、`Sketch.1` を選んで <img src="../assets/icons/pad.png" width="25" alt="Pad"> **Pad** を開きます。**First Limit → Type** は **Length**、長さは `20`、**Reverse Direction** はオフです。
7. **Preview** で +Z 側の円柱を確認し、**OK** で確定します。

[![長さ20 mmの円柱をプレビュー](../assets/tutorials/simple-bolt/shaft.jpg)](../assets/tutorials/simple-bolt/shaft.jpg)

## 同じ平面から頭を作る

1. ツリーで再び **XY plane** を選んで **Sketch** を開きます。軸の先端より 20 mm 下の平面です。
2. **Circle** で原点に吸着し、軸より大きな円を描きます。
3. 円周に **Dimension** で直径を置き、数字をダブルクリックして `10` にします。原点への一致と直径で、中心と大きさが両方決まります。
4. **Exit Sketcher** から **Pad** を開き、**Length** を `4` にします。**Preview** で根元が +Z 側に太くなったら **OK** を押します。
5. 空白を左ドラッグして頭を裏から見ます。軸を囲む輪状の平面が、組立で使う**座面**です。

[![下から見た Pad.2 のプレビュー。根元の4 mmだけが太くなる](../assets/tutorials/simple-bolt/head.jpg)](../assets/tutorials/simple-bolt/head.jpg)

## 寸法を確認して保存する

1. ツリーで **PartBody** を選んで **Edit → Properties** を開きます。**Bounds** は `(−5, −5, 0)` から `(5, 5, 20)` mm、**Volume** は約 722.441 mm³、**Centroid** は約 `(0, 0, 7.651)` mm です。
2. プロパティを閉じて **File → Save As…** を選び、[P01](../manual/tutorial.md) の `Plate.watPart` と同じ作業フォルダに `Bolt.watPart` として保存します。
3. **File → Close** で閉じ、**File → Open…** で保存した部品を開きます。**Pad.2** をダブルクリックして **Length** が `4` なら **Cancel** で戻ります。

板とボルトのタブを開いている方は [A01 の組立手順](product-bolted-plate.md#組立を始める) に沿って両方をコピーして使えます。すでにタブを閉じた方は [保存済みファイルから挿入](product-bolted-plate.md#保存済みファイルから挿入する) できます。見本は **Help → Samples → Parts → Simple Bolt** で開けます。

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| 軸の直径が 2.85 mm になった | **Pad.1** を展開し、**Sketch.1** をダブルクリックします。直径寸法をダブルクリックして `5.7` に直し、**Exit Sketcher** で戻ります。 |
| 頭の位置が端からずれた | 頭の中心は XY 平面の原点です。**Sketch.2** を開き、円の中心が黄色い矢印の根元と一致するか確認します。 |
| 全長が 24 mm になった | **Pad.2** の向きと **Sketch.2** の支持面を確認します。支持面が先端なら **Edit → Undo** で2回目の Pad とスケッチを戻し、ツリーの **XY plane** から描き直します。 |

## 練習問題

プレートの穴とボルトを同軸にするとき、半径方向に何 mm の隙間がありますか。頭の厚さを 5 mm に変更したら、座面から先端までの長さはどうなりますか。

<details>
<summary>答えと確認方法</summary>

隙間は `(6 − 5.7) ÷ 2 = 0.15 mm`、座面から先端までは `20 − 5 = 15 mm` です。

1. ツリーの **Pad.2** をダブルクリックして **Length** を `5` に変更します。
2. **Preview** で頭が厚くなる向きを確認し、**Cancel** で組立に使う 4 mm に戻します。

</details>

[← P01 4穴プレート](../manual/tutorial.md) · [A01 ボルトを取り付ける](product-bolted-plate.md) · [P03 片持ち梁 →](part-cantilever-beam.md)

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
