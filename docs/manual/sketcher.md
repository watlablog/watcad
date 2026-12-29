[← 要素の選択](selection.md) · [操作マニュアル](../README.md) · [寸法 →](dimensions.md)

# <img src="../assets/icons/sketch.png" alt="Sketch" width="28"> Sketcher で輪郭を描く

押し出す板なら外形、穴を開けるなら穴の輪郭を平面上に描きます。ここで作ったスケッチはツリーから開き直して編集できます。[4穴プレートの作例](tutorial.md)では、板の外形と4つの円を別々のスケッチに分けます。

## 作図する平面を選ぶ

1. ツリーで作図先の [Body](bodies.md) を確認します。新規部品では `PartBody` が作図先です。
2. `XY plane`、`YZ plane`、`ZX plane` またはソリッドの平面状の面を1つ選び、右側の **Sketch** を押します。先に **Sketch** を押してから平面を選ぶこともできます。
3. 黄色い矢印 **H** と **V** が現れます。根元がスケッチ原点です。数値入力の X は H 方向、Y は V 方向で、長さの単位は mm です。

作図中も[回転・パン・ズーム](navigation.md)ができます。傾けても作図する平面は同じです。平面を真横から見ているときは、下の <img src="../assets/icons/normal-view.png" alt="Normal View" width="24"> **Normal View** で正面に戻します。

## 作図ツールの選び方

右側の作図ボタンは初めに **Line** を表示します。本体を押すとそのツールが始まり、左下の三角を押すと **Geometry** の一覧が左へ開きます。左端は直前に使ったツールで、その右には7種類が毎回同じ順で並びます。下図では **Circle** を選んだため、左端と固定位置の両方に円のアイコンがあります。

![4穴プレートに重ねて開いたSketcherの右上にGeometryの一覧が展開され、Circleがオレンジになった状態](../assets/screenshots/sk-palette-circle-expanded.png)

| ツール | クリックする順番 | 使い方 |
|---|---|---|
| <img src="../assets/icons/line.png" alt="Line" width="28"> **Line** | 始点 → 終点 | 線分を1本描きます。 |
| <img src="../assets/icons/profile.png" alt="Profile" width="28"> **Profile** | 始点 → 各頂点 → 始点 | 連続した折れ線を描きます。開いたまま終了するには Enter を押します。 |
| <img src="../assets/icons/rectangle.png" alt="Rectangle" width="28"> **Rectangle** | 1つ目の角 → 対角 | 水平・垂直の4辺と角の一致拘束が付きます。最初の角から対角までドラッグしても描けます。 |
| <img src="../assets/icons/circle.png" alt="Circle" width="28"> **Circle** | 中心 → 円周上の点 | 中心から2点目までが半径です。数値で大きさを指定するときは直径を入力します。 |
| <img src="../assets/icons/arc.png" alt="Arc" width="28"> **Arc** | 中心 → 始点 → 終点 | 正面から見て反時計回りです。始点で半径が決まり、終点で角度が決まります。 |
| <img src="../assets/icons/point.png" alt="Point" width="28"> **Point** | 位置 | 寸法や拘束の基準になる単独点を置きます。 |
| <img src="../assets/icons/axis.png" alt="Construction Axis" width="28"> **Construction Axis** | 軸上の2点 | 一点鎖線の補助軸を描きます。[Shaft / Groove](shaft-groove.md) の回転軸にも使えます。 |

1回クリックで単発、ダブルクリックで連続作図です。連続作図中は下部に `Repeat` と表示されます。選んだアイコンはアプリを終了するまで別のスケッチにも引き継がれます。

**同じアイコンをもう一度押すと、単発・連続ともに Select / Edit に戻ります。** 例えば **Rectangle** で矩形を2個描き、3個目の始点を置いたところで **Rectangle** を押すと、最初の2個が残ります。**Dimension**、**Constraints**、**Quick Trim** も同じ操作で終了します。`Esc` も引き続き使えます。

現在はスプラインと、数式による寸法指定には対応していません。

## 折れ線を閉じる

1. **Profile** で左下、右下、右上と順にクリックします。
2. 左上へ移動し、水色の **H** と水平のガイドが出たらクリックします。下部に `Horizontal` と表示され、水平拘束が付きます。
3. 左下の始点に戻ります。水色の二重丸と `Click to close the profile.` が出たら始点をクリックします。最後の線と最初の線がつながります。

| 2. 水平にそろえる | 3. 始点に戻って閉じる |
|---|---|
| ![上辺の候補に水平ガイドとHの印が現れたところ](../assets/screenshots/sk-inference.png) | ![左下の始点が水色の二重丸になったところ](../assets/screenshots/sk-closure.png) |

端点、中心、中点、原点、交点などに近づくと、手元に水色の印、下部に候補名が表示されます。水平・垂直のほか、平行・直交・接線も候補になります。**Shift を押している間は候補への吸着とグリッド吸着の両方を解除**できます。

## <img src="../assets/icons/numeric.png" alt="Numeric Input" width="28"> 座標と大きさを指定する

クリックで位置を決める前に **N**、数字、または **Numeric Input** を使います。Tab で項目を移動し、Enter または **Apply** で確定します。**Numeric Input** をもう一度押すか Esc で入力欄だけを閉じ、そのままマウスで作図を続けられます。

| 例 | 手順 |
|---|---|
| 幅40、高さ20の矩形 | **Rectangle** で最初の角をクリックし、右上へ動かして N。**Width (mm)** に `40`、**Height (mm)** に `20` を入力します。矩形は入力直前のプレビューの向きに伸びます。 |
| 中心 (10, 10)、直径6の円 | **Circle** で N を押し、**X (mm)** と **Y (mm)** にそれぞれ `10` を入力して Enter。もう一度 N を押し、**Diameter (mm)** に `6` を入力します。 |
| 半径10の四分円 | **Arc** で中心 (0, 0)、始点 (10, 0)、終点 (0, 10) を順に指定します。終点を数値で入力する場合、中心からの距離を始点とそろえます。 |

座標入力は原点からの水平・垂直寸法を追加します。線分の長さだけを決めたい場合は大まかに描き、後から [Dimension](dimensions.md) で長さを入れます。

## <img src="../assets/icons/select.png" alt="Select / Edit" width="28"> ドラッグで修正する

**Select / Edit** に戻り、図形や端点をドラッグします。移動中はグリッドに吸着しません。点を移動するときは端点や中心などへの吸着が引き続き使えます。

![円のドラッグの違い。元の円は破線。中心からドラッグすると半径が保たれ、円周からドラッグすると中心が保たれる](../assets/diagrams/sk-circle-drag.svg)

- **円の中心**をドラッグすると同じ大きさで移動し、**円周**をドラッグすると中心を保って大きさが変わります。円周にポインターを合わせると下部に半径と直径が出ます。
- 白い線にはまだ動かせる自由度があり、緑の線は完全拘束です。選択中はオレンジ、補助図形は水色です。下部に残りの自由度が `Under-constrained: 2 DOF` などと表示されます。
- 既存の[寸法](dimensions.md)や[幾何拘束](constraints.md)が移動を制限します。たとえば直径を指定した円は、中心が自由なら位置だけを変えられます。

## 枠でまとめて選ぶ

**Select / Edit** で何もない場所から左ドラッグします。水色の枠に**全体が収まる要素だけ**がオレンジで示され、下部の `selected` に件数が出ます。左右どちらから囲んでも、傾けたスケッチでも、画面に見える形で判定します。

![左は枠内に収まる線と単独点が選択され、中心だけが入る円は残る。右は寸法の文字と拘束記号だけが選択される](../assets/diagrams/sk-window.svg)

- 線分・円・円弧・補助線・単独の点が対象です。端点や円の中心だけを囲んでも、その図形は選択されません。原点、H・V 軸、投影した 3D 要素も枠の対象外です。
- 寸法は**数値全体**、拘束は**記号全体**を囲みます。寸法線が枠を横切るだけでは選択されません。表示をオフにしている数値や記号も枠の対象外です。
- ボタンを離して選択を確定します。ドラッグ中に **Esc** を押すと元の選択に戻ります。⌘、Ctrl、Shift のいずれかを押しながら囲むと、枠内の未選択要素を追加し、選択済みの要素を解除します。
- **Delete** または **Backspace** で[まとめて削除](trim.md)できます。図形に依存する寸法や拘束は枠外のものも消えます。**Undo** 1 回で一緒に戻せます。

スケッチを回転するには **Option（Alt）＋左ドラッグ**、または中ボタンを押したまま左か右ボタンを押してドラッグします。

## 拘束の状態を確認する

たとえば、矩形に幅と高さを入れても、位置が自由なら他の寸法を変えたときに矩形ごと動くことがあります。最初の角を原点に一致させるか、基準からの横・縦の距離を指定しましょう。円は直径に加えて中心の位置も決めます。

**Select / Edit** で空白をクリックし、ポインターを図形から離して色を確認します。通常の輪郭がすべて緑で、下部に `Fully constrained` と出ればスケッチ全体の自由度が 0 です。補助線や点が残っている場合は、その位置や長さも確認してください。赤い括弧付きの[参考寸法](dimensions.md)は形状に追従する表示で、自由度は減りません。

## 補助線と表示設定

右の <img src="../assets/icons/construction.png" alt="Standard / Construction" width="24"> **Standard / Construction** で通常の輪郭と補助図形を切り替えます。選択中の曲線と次に作る図形に適用されます。輪郭の内側に中心線を引くときは、空白をクリックして選択を解除してから補助図形に切り替えます。補助図形と単独点はソリッドの輪郭から除外されます。

画面下部の設定は青い背景がオンです。次のスケッチにも引き継がれます。

| ボタン | オンのとき |
|---|---|
| <img src="../assets/icons/grid.png" alt="Grid" width="24"> **Grid** | グリッドを表示し、新規作図時に格子に吸着します。初期間隔は1 mmです。 |
| <img src="../assets/icons/auto-constraints.png" alt="Auto Constraints" width="24"> **Auto Constraints** | 吸着候補を探し、成立する関係を自動で拘束します。 |
| <img src="../assets/icons/show-constraints.png" alt="Show Constraints" width="24"> **Show Constraints** | 拘束記号を表示します。オフでも拘束は残ります。 |
| <img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="24"> **Show Dimensions** | 寸法値と寸法線を表示します。オフでも寸法は残ります。 |

## スケッチを終了して3Dに戻る

<img src="../assets/icons/exit.png" alt="Exit Sketcher" width="24"> **Exit Sketcher** で確定し、入る前の視点に戻ります。開いた線も残せますが、[Pad / Pocket](pad-pocket.md) に使う通常の輪郭は閉じる必要があります。隙間や分岐は端点の一致や補助線への切り替えで、交差や重複は [Quick Trim や Delete](trim.md) で修正します。後続の加工を再計算できない場合は Sketcher に残って直せます。

<img src="../assets/icons/cancel.png" alt="Cancel Sketch" width="24"> **Cancel Sketch** で今回のスケッチ編集全体を取り消せます。直前の作図だけを戻すときは **Edit > Undo** を使います。

3Dに戻った直後の未使用スケッチは選択状態です。空白をクリックしても輪郭と単独点は表示され、ソリッドの奥にある部分も実線で見えます。加工に初めて使い **OK** で成功すると自動的に隠れます。プレビューや取消、計算失敗では表示は変わりません。

- ツリーでスケッチを選び Space を押すか、右クリックして **Hide** / **Show** で表示を切り替えます。
- **All** では表示中の輪郭をダブルクリックして再編集できます。重なる場合は手前が優先されます。奥のスケッチや非表示のスケッチはツリーから開きます。
- 補助線や回転軸は、Sketcher と3Dの方向・軸選択で確認できます。

[← 要素の選択](selection.md) · [操作マニュアル](../README.md) · [寸法 →](dimensions.md)
