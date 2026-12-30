[← WATCADの考え方](introduction.md) · [操作マニュアル](../README.md) · [視点操作 →](navigation.md)

# 画面の見方とツールの使い方

起動直後の白い画面は、文書をまだ開いていない状態です。**Help > Samples > Four-Hole Plate** で操作を試せる部品を開きます。自分で形状を描くときは **File > New Part**、複数の部品を組み立てるときは **File > New Product** を選びます。

![Plate R1を開いたPart Designの画面。上部に色・透明度とタブ、左に履歴、右に加工ツール、下に表示と選択の操作が並ぶ](../assets/screenshots/plate.png)

図は標準サンプルに丸みを付けた [Plate R1.watPart](../m24/Plate%20R1.watPart) です。標準サンプルの最後の加工は `Pocket.1` です。

部品設計には **Part Design**、組立には [Assembly Design](assembly.md)、部品の静解析には [Simulation](simulation-workbench.md) を使います。`Start` メニューまたは右上のアイコンから切り替えられます。組立で部品を 1 つ選び `Part Design` に切り替えると、その部品を開いて加工できます。`Simulation` には部品のタブから視点を保ったまま移れます。

### 同じタブで部品と解析を切り替える

タブ、子ウィンドウ、**Window** メニューには、現在の作業対象のファイル名が表示されます。たとえば同じタブでも **Part Design** では `Beam.watPart`、**Simulation** では `Bending.watSim` になります。タブの名前に付く `*` はその文書の未保存変更、オレンジの丸は関連文書の未保存変更です。タブにポインターを置くと、保存先と参照関係、各文書の状態を確認できます。

[Python Script](python-scripts.md) も 1 本ごとに本体のタブで開きます。**Editor** で編集し、**Output** で図と計算結果を確認します。**Return to Document** で元の部品・組立・解析に戻れます。

**Simulation** から **Part Design** に戻り、視点だけを動かしてから再び **Simulation** に切り替えると、現在の視点で直前の **Setup**、**Mesh**、**Results** を表示します。新たに PartBody の面を選んでから切り替えた場合は **Setup** にその選択を引き継ぎます。形状を変更した後はツリーの状態を確認してください。古い結果の表示中は **Last successful run** と表示されます。

**Save** はペアをまとめて保存します。個別の保存には [Save Management](files.md) を使います。開いている文書をもう一度 **Open** で指定すると、同じタブ内で指定した拡張子に対応する作業画面になります。

## 作業場所を見つける

| 場所 | 表示と操作 |
|---|---|
| 上部 | **Graphic Properties** で対象・色・透明度を指定します。その下の[タブ](windows.md)で作業する部品を選びます。 |
| 左上 | **Specification Tree** は部品の履歴です。三角で枝を開き、加工やスケッチをダブルクリックして[再編集](history.md)します。モデルと重なったら `F3` で隠せます。 |
| 中央 | 3Dモデルや基準平面を[選択](selection.md)します。右上の X・Y・Z 軸が視点の回転に合わせて動きます。 |
| 右端 | **Part Design** ではスケッチ・立体加工・[3D 曲線とサーフェス](geometry.md)、**Sketcher** では作図・寸法・拘束のツールが並びます。アイコンにポインターを置くと英語名が出ます。 |
| 下部のツールバー | 視点、表示スタイル、選択フィルターを切り替えます。`Part Design` では定規・ノギス・分銅の[計測ツール](measure.md)も使えます。[Python Script](python-scripts.md#複数の図を見比べる) では、**Output** に図があるときだけ **Fit All** が使えます。 |
| 最下部 | 左に次の操作、右に作図先の `Work object`、選択内容、単位と投影方法が出ます。`mm \| Parallel` はミリメートル・平行投影です。 |

**左上と右下を見比べてください。** ツリーで下線の付いた行と下部の `Work object` は、現在の作図先を示します。スケッチやソリッド加工には [Body](bodies.md)、点や平面、曲線、サーフェスには [ShapeSet](geometry.md#shapeset-で整理する) を使います。作図先を切り替えるには、目的の行を右クリックして `Define In Work Object` を選びます。

## アイコンの本体と三角を使い分ける

右端では、本体を押すと現在の機能がすぐ始まります。別の機能を選ぶときは**左下の三角**を押して、左側に一覧を開きます。下部の `Standard Views` と `View Mode` は**左上の三角**で上に開きます。

**実行中のツールを解除するには、同じアイコンの本体をもう一度クリックします。** パレットを開いた場合は、一覧にある同じアイコンでも解除できます。途中の入力やプレビューは取り消され、確定済みの作図や加工は残ります。

[組立拘束](assembly.md#拘束を選ぶ)や [Sketcher の Constraints](constraints.md) はアイコンをダブルクリックすると、確定後も次の組を選べます。下部の `Repeat` が連続入力の目印です。

- **Part Design** で支持面を選ぶ前なら **Sketch** を、加工の編集中なら **Pad** などの実行中のアイコンを押します。ShapeSet で別の要素を作成中なら、ひとつ前の設定に戻ります。
- **Sketcher** で同じ作図ツールを押すと **Select / Edit** に戻ります。スケッチ全体の終了は **Exit Sketcher** です。
- **Assembly Design** では拘束や仮移動、**Simulation** では条件の設定や Probe / Path の編集を取り消せます。計算開始後の停止には **Stop** を使います。

| モードとグループ | 一覧の固定順 |
|---|---|
| Part Design · Sketch-Based Features | <img src="../assets/icons/pad.png" alt="Pad" width="26"> [Pad](pad-pocket.md)　<img src="../assets/icons/pocket.png" alt="Pocket" width="26"> [Pocket](pad-pocket.md)　<img src="../assets/icons/shaft.png" alt="Shaft" width="26"> [Shaft](shaft-groove.md)　<img src="../assets/icons/groove.png" alt="Groove" width="26"> [Groove](shaft-groove.md) |
| Part Design · Dress-Up Features | <img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="26"> [Edge Fillet](fillet-chamfer.md)　<img src="../assets/icons/chamfer.png" alt="Chamfer" width="26"> [Chamfer](fillet-chamfer.md) |
| Part Design · Reference Geometry | <img src="../assets/icons/plane.png" alt="Plane" width="26"> [Plane、Point、Line](geometry.md) |
| Part Design · 3D Curves | <img src="../assets/icons/spline.png" alt="Spline" width="26"> [Circle、Arc、Spline](geometry.md) |
| Part Design · Derived Geometry | <img src="../assets/icons/projection.png" alt="Projection" width="26"> [Projection、Intersection、Boundary、Extract](shape-operations.md) |
| Part Design · Surfaces | <img src="../assets/icons/extrude.png" alt="Extrude" width="26"> [Extrude、Revolve、Fill](geometry.md) |
| Part Design · Shape Operations | <img src="../assets/icons/join.png" alt="Join" width="26"> [Join、Split、Trim](shape-operations.md) |
| Assembly Design · Fix | <img src="../assets/icons/assembly-fix.png" alt="Fix" width="26"> [Fix、Fix Together](assembly.md#拘束を選ぶ) |
| Sketcher · Geometry | <img src="../assets/icons/line.png" alt="Line" width="26"> [Line、Profile、Rectangle、Circle、Arc、Point、Construction Axis](sketcher.md) |

右側の <img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="24"> [Circular Pattern](circular-pattern.md) は、アイコンを押すと直接起動します。

たとえば加工の一覧で `Pocket` を選び、オレンジ色になった `Pocket` をもう一度押します。設定画面が閉じたら、左下の三角を押して一覧を開いてみましょう。

| 初めて開いたとき | Pocketの実行中 | 再び開いたとき |
|---|---|---|
| ![Padが左端とその右に並ぶ](../assets/screenshots/ui-feature-palette.png) | ![右端のPocketがオレンジになる](../assets/screenshots/ui-pocket-active.png) | ![先頭がPocketになり右の4個は従来どおり](../assets/screenshots/ui-pocket-palette.png) |
| 左端は初期値のPad | オレンジが使用中の機能 | 左端がPocketに変わる |

一覧の先頭は直近の選択です。残りの並びは固定なので、同じアイコンが2回現れます。選んだ機能はグループごとに記憶され、部品を切り替えても、アプリを終了するまで残ります。一覧を開いただけなら、`Esc` または一覧外のクリックで、選択を保ったまま閉じられます。

## スケッチから3Dに戻る

1. ツリーの `XY plane` または平らな面を選び、右端の <img src="../assets/icons/sketch.png" alt="Sketch" width="24"> **Sketch** を押します。先に `Sketch` を押すと、下部に `Select a plane or a planar face for the sketch.` と表示されます。そこで面を選んでも始められます。
2. 右端の `Geometry` から図形を選びます。1回クリックで単発、ダブルクリックで連続作図です。同じアイコンの再クリックまたは `Esc` で連続作図を終了します。寸法や拘束は専用ボタンから直接使えます。
3. 図形を残すときは <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="24"> **Exit Sketcher**、今回のスケッチ編集を破棄するときは <img src="../assets/icons/cancel.png" alt="Cancel Sketch" width="24"> **Cancel Sketch** を押します。
4. 閉じた輪郭を選び `Pad` などを開始します。`Preview` は仮表示、`OK` は確定、`Cancel` は取消です。

![スケッチで4つの円を編集する画面。右には作図ツール、下にはグリッドや寸法表示の設定が並ぶ](../assets/screenshots/ui-sketch-normal.png)

画面内で操作を確認するには `Help > Navigation` を使います。機能を絵から探すには[アイコン一覧](icons.md)、実際に形を作るには[4穴プレート入門](tutorial.md)へ進んでください。

[← WATCADの考え方](introduction.md) · [操作マニュアル](../README.md) · [視点操作 →](navigation.md)
