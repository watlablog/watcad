[← ファイル操作](files.md) · [操作マニュアル](../README.md) · [困ったときは →](troubleshooting.md)

# 部品を切り替える・並べて比べる

**Window** メニューで部品を選ぶか、表示方法を切り替えます。部品の追加は `File > Open…` またはFinderからのドロップで行います。ファイルを1件ずつでも、複数まとめてでも開けます。

## タブで切り替える · Tabbed Mode

起動時の表示方法です。上部の色・透明度ツールバーのすぐ下で、見たい部品のタブをクリックします。操作中のタブにはオレンジの上線が付きます。

![10件のタブを開いた状態。右端の左右の矢印でタブをスクロールできる](../m25/tab-overflow.png)

- タブが収まらない場合は、タブ列右端の左右の矢印でスクロールします。`Window` メニュー下部の一覧からも直接切り替えられます。
- 同名ファイルには親フォルダ名が併記されます。タブにポインターを置くとフルパスが分かります。
- 再度同じファイルを開くと、すでに開いている画面が前面に出ます。タブ横の × は、その部品を[閉じる操作](files.md)です。

## 複数の画面を並べる · Windowed Mode

`Window > Windowed Mode` で、WATCADの中に部品ごとの子ウィンドウが現れます。**青いタイトルバーの部品が操作対象**です。

### 例　穴の位置と板の厚さを並べて見る

1. `Help > Samples > Four-Hole Plate` を選び、画面下部の `Standard Views` から <img src="../assets/icons/top.png" alt="Top" width="24"> **Top** を選びます。
2. もう一度 `Help > Samples > Four-Hole Plate` を選びます。別の部品が等角表示で開きます。
3. `Window > Windowed Mode`、続けて <img src="../assets/icons/horizontal.png" alt="Horizontal" width="24"> **Window > Horizontal** を選びます。
4. 全体が入らない側のタイトルバーをクリックし、<img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> **Fit All** を押します。並べ直しても倍率は維持されるため、必要な部品ごとに調整できます。

![左はTop、右はIsometric。青いタイトルバーの右の部品を操作中](../m25/horizontal.png)

### 自由に配置する

- タイトルバーをドラッグして移動、枠や角をドラッグしてサイズ変更します。タイトルバーのボタンで最小化・最大化・復元・終了ができます。タイトルバーのダブルクリックでも最大化と復元を切り替えられます。
- 別の部品の3D画面を直接クリックすると、最初の操作から選択や回転ができます。選択を変えずに切り替えるならタイトルバーか `Window` の部品一覧を使います。
- 最小化した部品は `Window` の一覧から復元できます。配置をやり直すには次の整列を使います。整列時には最小化・最大化した部品も通常の大きさに戻ります。

### Windowメニューで整列する

| 配置 | 向いている場面 |
|---|---|
| <img src="../assets/icons/tile.png" alt="Tile" width="24"> **Tile** | 格子状に並べ、3件以上の部品を一覧する |
| <img src="../assets/icons/horizontal.png" alt="Horizontal" width="24"> **Horizontal** | 横一列に並べ、左右で2つの形状を比べる |
| <img src="../assets/icons/vertical.png" alt="Vertical" width="24"> **Vertical** | 縦一列に並べ、横長の形状を上下で比べる |

| Tile · 4件 | Vertical · 2件 |
|---|---|
| ![4つの部品を等角、上、前、右から表示](../assets/screenshots/ui-tile.png) | ![2つの部品を上下に並べた画面](../assets/screenshots/ui-vertical.png) |

図では `F3` でツリーを隠しています。各ウィンドウは独立した部品です。1個の部品を編集すると、その部品だけに変更が反映されます。モードを切り替えて戻ると、開いたままの部品の視点と子ウィンドウの配置が保たれます。アプリ終了時に配置は保存されません。

## 共通設定と部品ごとの設定

| 共通で使うもの | 部品ごとに保持するもの |
|---|---|
| `View Mode` の表示スタイル、通常の3D選択フィルター、`F3` によるツリー表示、パレットの直近の選択、Sketcherのグリッド・拘束表示など | 視点・倍率・回転中心、実際に選んだ要素、作図先Body、Bodyやスケッチの表示、色・透明度、加工履歴、Undo／Redo |

例として、片方で `View Mode > Wireframe` にすると両方ともワイヤーフレームになります。続いて `Standard Views > Front` を押すと、操作中の部品だけが正面から見えます。

**表示スタイルの初期値**は起動後最初に開いた部品から読み取ります。最初に新規部品または標準サンプルを開くと `Shading with Edges` です。その後は全ファイルを閉じても設定を保ちます。保存時にそのときの共通スタイルを各ファイルに記録します。

## タブが切り替わらないとき

`Finish or cancel the current command before switching documents.` が表示されたら、いまの部品でコマンドが続いています。Sketcherでは `Exit Sketcher` または `Cancel Sketch`、加工パネルでは `OK` または `Cancel` を選んでから切り替えます。計算・保存・読込中は完了を待ちます。

最後の部品を閉じると、白い作業領域の中央に立方体と「WATCAD」の文字が薄く表示され、作図・表示ツールがグレーになります。[新規作成・ファイルを開く操作](files.md)とドロップはそのまま使えます。子ウィンドウをすべて最小化した場合は部品が開いているため、ロゴは表示されません。

[← ファイル操作](files.md) · [操作マニュアル](../README.md) · [困ったときは →](troubleshooting.md)
