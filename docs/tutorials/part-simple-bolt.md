[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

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

<details>
<summary>同梱の完成例を先に見る場合</summary>

1. 画面上部の **Help** をクリックします。
2. **Samples** を選びます。
3. **Parts** の **Simple Bolt** をクリックします。
4. 自作を始めるときは、上部の **File** をクリックします。
5. **Close** を選んで完成例を閉じます。

</details>

[軸](#軸を作る) · [頭](#同じ平面から頭を作る) · [寸法と保存](#寸法を確認して保存する) · [困ったとき](#困ったとき)

## 軸を作る

1. 上部の **File** をクリックします。
2. **New Part** を選びます。左上のツリーで **PartBody** に下線が付きます。
3. ツリーの **XY plane** をクリックします。
4. 右側の <img src="../assets/icons/sketch.png" alt="" width="24"> **Sketch** を押します。黄色の H と V の矢印の根元が中心です。
5. 右の上から2番目にある作図アイコンの**左下の三角**をクリックします。
6. 開いた列で <img src="../assets/icons/circle.png" alt="" width="24"> **Circle** を1回クリックします。ポインターを置くと名前が出ます。

[![Sketcher の作図アイコンを展開した状態。矩形のすぐ右の丸いアイコンが Circle](../assets/tutorials/simple-bolt/circle.jpg)](../assets/tutorials/simple-bolt/circle.jpg)

7. **N** または右の <img src="../assets/icons/numeric.png" alt="" width="24"> **Numeric Input** を押します。
8. **X (mm)** の数値欄をクリックします。
9. ⌘A で今の値を選択します。
10. `0` と入力します。
11. Tab で **Y (mm)** に移ります。
12. ⌘A で今の値を選択します。
13. `0` と入力します。
14. **Apply** を押して中心を決めます。
15. ポインターを中心から少し右へ動かします。画面はクリックしません。
16. もう一度 **N** を押します。
17. **Diameter (mm)** の数値欄をクリックします。
18. ⌘A で今の値を選択します。
19. `5.7` と入力します。
20. **Apply** をクリックして円を確定します。

| 1回目の N で中心を決める | 2回目の N で直径を決める |
|---|---|
| [![X と Y に 0 を入力した中心位置](../assets/tutorials/simple-bolt/center.jpg)](../assets/tutorials/simple-bolt/center.jpg) | [![Diameter に 5.7 mm を指定](../assets/tutorials/simple-bolt/diameter.jpg)](../assets/tutorials/simple-bolt/diameter.jpg) |

21. 画面左下の <img src="../assets/icons/fit-all.png" alt="" width="24"> **Fit All** で円を画面に収めます。
22. 右側の下にある <img src="../assets/icons/exit.png" alt="" width="24"> **Exit Sketcher** で 3D に戻ります。
23. **Sketch.1** が未選択ならツリーでその行をクリックします。
24. 右の **Sketch** の下にある加工アイコンの左下の三角を押します。
25. 開いた列から <img src="../assets/icons/pad.png" alt="" width="24"> **Pad** をクリックします。
26. **Profile** の **Selection** が `Sketch.1`、**Target body** が `PartBody` であることを確認します。
27. **Length** の数値欄をクリックします。
28. ⌘A で今の値を選択します。
29. `20` と入力します。
30. **Preview** を押します。
31. 伸びる向きが −Z のときだけ **Reverse Direction** を押します。
32. 円柱が XY 平面から +Z 方向に伸びていれば **OK** を押します。
33. 左下の **Fit All** を押します。

[![Pad で長さ20 mmを入力し、1本目の円柱をプレビュー](../assets/tutorials/simple-bolt/shaft.jpg)](../assets/tutorials/simple-bolt/shaft.jpg)

## 同じ平面から頭を作る

1. 左上のツリーで、もう一度 **XY plane** をクリックします。画面の円柱の下端を通る平面です。円柱の上端を作図面にすると、頭が先端に付き、全長が 24 mm になります。
2. 右側の **Sketch** をクリックします。
3. 作図アイコンに残っている **Circle** 本体を1回クリックします。
4. **N** または右の <img src="../assets/icons/numeric.png" alt="" width="24"> **Numeric Input** を押します。
5. **X (mm)** の数値欄をクリックします。
6. ⌘A で今の値を選択します。
7. `0` と入力します。
8. Tab で **Y (mm)** に移ります。
9. ⌘A で今の値を選択します。
10. `0` と入力します。
11. **Apply** を押して中心を決めます。
12. ポインターを中心から少し右へ動かします。画面はクリックしません。
13. もう一度 **N** を押します。
14. **Diameter (mm)** の数値欄をクリックします。
15. ⌘A で今の値を選択します。
16. `10` と入力します。
17. **Apply** をクリックして円を確定します。
18. 左下の **Fit All** を押します。既存の軸の周りに、中心が同じ大きな円が見えます。

| 作図面はツリーから選ぶ | 頭の直径を指定した後 |
|---|---|
| [![Pad.1 の作成後に XY plane を選択した画面](../assets/tutorials/simple-bolt/second-plane.jpg)](../assets/tutorials/simple-bolt/second-plane.jpg) | [![直径5.7 mmの円柱を囲む直径10 mmのスケッチ](../assets/tutorials/simple-bolt/concentric.jpg)](../assets/tutorials/simple-bolt/concentric.jpg) |

19. 右下の **Exit Sketcher** を押します。
20. **Sketch.2** が未選択ならツリーでその行をクリックします。
21. 右の **Sketch** の下にある加工アイコンの左下の三角を押します。
22. 開いた列から <img src="../assets/icons/pad.png" alt="" width="24"> **Pad** をクリックします。
23. **Profile** の **Selection** が `Sketch.2`、**Target body** が `PartBody` であることを確認します。
24. **Length** の数値欄をクリックします。
25. ⌘A で今の値を選択します。
26. `4` と入力します。
27. **Preview** を押します。
28. 根元の 4 mm が +Z 方向に太くなったら **OK** を押します。
29. 左下の **Fit All** をクリックします。
30. モデルの外の空いた場所で左ドラッグします。頭の裏に軸を囲む輪状の平面が見えます。この面が組立で使う**座面**です。

[![下から見た Pad.2 のプレビュー。長さは4 mm、円柱の根元が太くなる](../assets/tutorials/simple-bolt/head.jpg)](../assets/tutorials/simple-bolt/head.jpg)

## 寸法を確認して保存する

1. 左上で **Pad.1** の左の三角をクリックします。**Sketch.1** が見えます。
2. **Pad.2** の左の三角をクリックします。**Sketch.2** が見えます。
3. 左上のツリーの **PartBody** をクリックします。
4. メニューバーの **Edit** をクリックします。
5. **Properties** を選びます。
6. 次の値と照らし合わせます。

   | 項目 | 期待値 |
   |---|---|
   | Bounds | `(−5, −5, 0)` から `(5, 5, 20)` mm |
   | Volume | 約 722.441 mm³ |
   | Centroid | 約 `(0, 0, 7.651)` mm |
   | Validation | `Valid connected solid` |

**作業フォルダは [P01](../manual/tutorial.md) の `Plate.watPart` と共通です。** 単独で始めた場合は任意の作業フォルダを使えます。

7. プロパティを閉じます。
8. 画面上部の **File** をクリックします。
9. **Save As…** を選びます。
10. 保存先に作業フォルダを選びます。
11. ファイル名の欄をクリックします。
12. ⌘A で元の名前を選択します。
13. `Bolt.watPart` と入力します。
14. **Save** をクリックします。
15. **File** をクリックします。
16. **Close** を選びます。
17. **File** をクリックします。
18. **Open…** を選びます。
19. 保存した `Bolt.watPart` をクリックします。
20. **Open** を押します。
21. **Pad.2** をダブルクリックします。
22. **Length** が `4` であることを確認します。
23. **Cancel** を押します。

部品が2つそろったら [A01 の組立を始める](product-bolted-plate.md#組立を始める) に進めます。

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

1. ツリーの **Pad.2** をダブルクリックします。
2. **Length** の数値欄をクリックします。
3. ⌘A で今の値を選択します。
4. `5` と入力します。
5. **Preview** で頭が厚くなる向きを確認します。
6. **Cancel** で 4 mm に戻します。これでそのまま組立に使えます。

</details>

[← P01 4穴プレート](../manual/tutorial.md) · [A01 ボルトを取り付ける](product-bolted-plate.md) · [P03 片持ち梁 →](part-cantilever-beam.md)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
