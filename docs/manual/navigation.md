[← 画面の見方](interface.md) · [操作マニュアル](../README.md) · [4穴プレート入門 →](tutorial.md)

# マウスとトラックパッドで視点を変える

まず `Help > Samples > Four-Hole Plate` を開きましょう。**左ドラッグで回転、中ドラッグでパン、ホイールでズーム**できます。部品を見失ったら画面左下の <img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> **Fit All** で、今の向きのまま全体を表示します。

## 3ボタンマウス

![オレンジが押すボタン。中を保持して移動するとパン、中と右を同時に押して移動すると回転、中を保持して右を一度クリックし離してから上下に移動するとズーム](../assets/diagrams/ui-mouse.svg)

中ボタンはホイールを押し込む操作です。回転とズームは、**左右どちらかのボタンを離すタイミング**で使い分けられます。

| 目的 | 操作 | 画面の合図 |
|---|---|---|
| 平行移動 · Pan | 中を押したままドラッグ | 中央に3次元の軸クロス |
| 回転 · Rotate | 左ドラッグ、または中を保持して左か右も押したままドラッグ | 点線の円と中央の小さな軸 |
| 拡大・縮小 · Zoom | ホイールを回す。ドラッグなら中を保持し、右か左を1回クリックして離し、中だけを押したまま上下に動かす | 中央に照準。上へ動かすと拡大、下へ動かすと縮小 |
| もう一つのズーム操作 | `Control` ＋中ドラッグ。Macでは物理的な `Control` キーを使う | ドラッグ中は虫眼鏡のカーソル |
| 回転中心の変更 | 注目したい位置で中を1回クリック | その位置が画面中央へ移り、短く照準を表示 |

![視点を回転中の4穴プレート。点線の円と中央の小さな軸、右上のXYZ方向表示](../assets/screenshots/ui-rotate.png)

| パン中の軸クロス | ズーム中の照準 |
|---|---|
| ![パンの中心を表す3本の交差した軸](../assets/screenshots/ui-pan.png) | ![穴の縁近くに合わせた画面中央の照準](../assets/screenshots/ui-zoom.png) |

### 穴の周りを詳しく見る

1. 穴のすぐ脇の上面を中クリックします。選んだ位置が中央に移り、倍率と向きはそのままです。背景を中クリックした場合は、現在の中心と同じ奥行きの点を使います。
2. ホイールで拡大し、左ドラッグで板の裏側まで回り込みます。右上の X・Y・Z 軸で部品の向きを確認できます。
3. パンすると、移動後の画面中央が新しい回転中心になります。全体に戻すには `Fit All` を押します。

視点操作の途中に `Esc` を押すとガイドが消え、使用中の加工や作図のコマンドは残ります。

## Macのトラックパッド

![パンは2本指スクロール、拡大は指を広げ、縮小は指を閉じ、回転は押したままドラッグ](../assets/diagrams/ui-trackpad.svg)

2本の指をそろえて動かすとパン、指の間隔を変えるとズームです。回転は通常のクリックを押したままドラッグします。Sketcherで図形を描いている途中なら `Option` を押しながらドラッグします。

## 標準視点に戻す

画面下部の <img src="../assets/icons/isometric.png" alt="Isometric" width="26"> **Standard Views** の左上の三角を押すか、`View > Standard Views` を開きます。選んだ方向から、現在の部品だけを全体表示します。

| 視点 | 見る位置 | 4穴プレートで確認しやすいこと |
|---|---|---|
| <img src="../assets/icons/isometric.png" alt="Isometric" width="24"> Isometric | 斜め上 | 板の厚みと穴の分布 |
| <img src="../assets/icons/front.png" alt="Front" width="24"> Front ／ <img src="../assets/icons/back.png" alt="Back" width="24"> Back | −Y 側 ／ ＋Y 側 | 長辺と厚み |
| <img src="../assets/icons/left.png" alt="Left" width="24"> Left ／ <img src="../assets/icons/right.png" alt="Right" width="24"> Right | −X 側 ／ ＋X 側 | 短辺と厚み |
| <img src="../assets/icons/top.png" alt="Top" width="24"> Top ／ <img src="../assets/icons/bottom.png" alt="Bottom" width="24"> Bottom | ＋Z 側 ／ −Z 側 | 上面・下面の穴の位置 |

たとえば `Top` を選ぶと、そのアイコンが本体に残ります。自由回転で正対から外れるとオレンジの強調が消え、本体を押すと再び上面から見られます。隣の [View Mode](appearance.md) では、同じ向きのまま線や面の見せ方を切り替えられます。

## Sketcherで視点を変える

スケッチを開始すると平面に正対します。回転しても図形・寸法・グリッドはスケッチ平面上にあり、黄色の **H・V** 矢印がその平面の横・縦方向を示します。軸を拘束に使うには矢印か文字を選びます。

| 傾けたまま寸法と面を確認 | Normal Viewで正対 |
|---|---|
| ![Sketch.2を斜めから見て、板の上面と穴の円を確認](../assets/screenshots/ui-sketch-tilted.png) | ![同じSketch.2を正対させて穴の間隔を確認](../assets/screenshots/ui-sketch-normal.png) |

- **Select / Edit** では、空白からの左ドラッグで[枠内の要素をまとめて選択](sketcher.md#枠でまとめて選ぶ)します。図形や寸法の上からドラッグすると、その要素を編集できます。
- **Sketcher で回転**するには、`Option`（Alt）＋左ドラッグ、または中を押してから左か右を加えてドラッグします。作図中も入力済みの点を保ったまま回転・パン・ズームできます。
- **正面に戻す**には、左下の <img src="../assets/icons/normal-view.png" alt="Normal View" width="24"> **Normal View** を押します。倍率を保ちます。平面をほぼ真横から見る角度（約3°以内）では位置を正確に取れないため、正対させるか回転して作図・選択を再開します。
- **中心を移す**には平面上で中クリックします。全体が入らないときは `Fit All` を使います。
- **終了・取消時**には、Sketcherに入る直前の3D視点に戻ります。完成したスケッチが画面外に出る場合は、その向きで全体が収まるように調整します。

[← 画面の見方](interface.md) · [操作マニュアル](../README.md) · [4穴プレート入門 →](tutorial.md)
