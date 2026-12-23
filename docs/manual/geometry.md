[← Python Console](python.md) · [操作マニュアル](../README.md) · [アイコン一覧](icons.md)

# 基準要素・3D 曲線・サーフェス

**平面を 5 mm 離してスケッチを描く**場合も、**空間内の点をつないで曲面を作る**場合も、通常の `Part Design` 画面から始めます。右端のアイコン左下にある三角を押すと、同じグループのツールを選べます。

| 右端のグループ | ツール |
|---|---|
| Reference Geometry | <img src="../assets/icons/plane.png" alt="Plane" width="26"> Plane　<img src="../assets/icons/point.png" alt="Point" width="26"> Point　<img src="../assets/icons/line.png" alt="Line" width="26"> Line |
| 3D Curves | <img src="../assets/icons/circle.png" alt="Circle" width="26"> Circle　<img src="../assets/icons/arc.png" alt="Arc" width="26"> Arc　<img src="../assets/icons/spline.png" alt="Spline" width="26"> Spline |
| Surfaces | <img src="../assets/icons/extrude.png" alt="Extrude" width="26"> Extrude　<img src="../assets/icons/revolve.png" alt="Revolve" width="26"> Revolve　<img src="../assets/icons/fill.png" alt="Fill" width="26"> Fill |
| Derived Geometry | <img src="../assets/icons/projection.png" alt="Projection" width="26"> Projection　<img src="../assets/icons/intersection.png" alt="Intersection" width="26"> Intersection　<img src="../assets/icons/boundary.png" alt="Boundary" width="26"> Boundary　<img src="../assets/icons/extract.png" alt="Extract" width="26"> Extract |
| Shape Operations | <img src="../assets/icons/join.png" alt="Join" width="26"> Join　<img src="../assets/icons/split.png" alt="Split" width="26"> Split　<img src="../assets/icons/trim3d.png" alt="Trim" width="26"> Trim |

[4 穴プレートの断面や円筒面への投影を試す](shape-operations.md)ときは、`Derived Geometry` と `Shape Operations` を使います。

![4穴プレートの上に5点を通る曲面を作り、面積を表示した画面](../assets/screenshots/geometry-canopy.png)

[このカバーを作るコードと再編集の手順](#カバーの高さを変えて面積を確認する)も掲載しています。

## 5 mm 離した平面にスケッチを描く

1. `File > New Part` を選びます。ツリーで `XY plane` を選択し、**Plane** を起動します。
2. `Type` が `Offset from plane`、`Plane` が `XY plane` になっていることを確認し、`Offset` に **5** を入力します。
3. `Preview` で確認します。反対側に作るときは `Reverse direction` を使います。**OK** を押すと `ShapeSet.1` に `Plane.1` が入ります。
4. `Plane.1` を選択し、[Sketch](sketcher.md) を起動します。矩形を描き、`Exit Sketcher` で確定してから [Pad](pad-pocket.md) で厚さを付けます。
5. ツリーで `Plane.1` を再編集し、`Offset` を **15** に変えます。スケッチと押し出した立体も 10 mm 移動します。

![XY 平面を 5 mm オフセットする Plane の設定](../assets/screenshots/geometry-plane.png)

**等間隔で複数作るには**、手順 3 で `Repeat` をオンにします。5 mm で 3 instances を指定すると、元の平面から 5、10、15 mm の位置に計 3 枚できます。傾斜角にも同じ操作が使えます。

## ShapeSet で整理する

点・曲線・面を複数まとめて移動する手順や、依存順に並べ直す方法は [ShapeSet の中身を整理する](shapeset-management.md) を参照してください。

<img src="../assets/icons/shapeset.png" alt="ShapeSet" width="28"> **ShapeSet** は点・直線・平面・曲線・サーフェスをまとめる場所です。まだ ShapeSet がない部品では、最初の要素を確定すると `ShapeSet.1` ができます。

ツリーで下線が付く作図先は常に 1 つです。**ソリッド編集に戻るには、親の `PartBody` または加工したい [Body](bodies.md) を右クリックし、`Define In Work Object` を選びます。** 下線と画面下部の `Work object` がその Body に切り替わり、スケッチや Pad を追加できます。次に点や曲線を作ると、直前に使った ShapeSet に入ります。

| 目的 | 操作 |
|---|---|
| 部品全体で使う ShapeSet を作る | `Insert > ShapeSet` で部品の直下に作成 |
| Body の下に作る | `PartBody` または追加した `Body.2` などを右クリックし、`New ShapeSet` |
| さらに階層を作る | 親の ShapeSet を右クリックし、`New ShapeSet` |
| 新しい点や平面の作図先を変える | ShapeSet を右クリックし、`Define In Work Object` |
| 名前を変える | 1 行選んで `F2` または右クリックの `Rename...`。同じ部品内でほかの ShapeSet と重複しない名前を入力。日本語も使用可能 |
| ShapeSet を Body や別の ShapeSet に入れる | 移動先の行の中央にドラッグし、行が強調されたら離す。右クリックの `Move to...` でも移動可能 |
| ShapeSet を Body の外に出す | 部品名の行かツリーの最終行より下の余白にドロップし、部品直下の末尾に移す |
| Body と Body の間に入れる | 部品直下の行の上端か下端にドラッグし、挿入位置に横線が出たら離す |
| 点や曲線などを別の ShapeSet に移す | 要素を右クリックし、`Move to ShapeSet` で移動先を選択 |
| まとめて隠す、再表示する | ShapeSet を右クリックし、`Hide` / `Show`。個別に隠した要素はそのまま |

### 例　穴の中心と取付面をまとめる

1. `PartBody` を右クリックし、`New ShapeSet` を使って 2 つ作ります。`Rename...` でそれぞれ「穴の中心」「取付面」と名付けます。
2. [⌘ または Control を押しながら 2 行を選択](selection.md)し、選択した行を右クリックして `Group into New ShapeSet` を選びます。
3. 新しい親の ShapeSet に「取付基準」と名前を付けると、`PartBody` の下に次のように並びます。

<img src="../assets/screenshots/shapeset-tree.png" alt="PartBody の下にある取付基準に、穴の中心と取付面が入ったツリー" width="290">

異なる階層からまとめる場合、最初に選んだ ShapeSet と同じ場所に新しい親が作られます。親と子を一緒に選んだ場合は、その親子関係を保ちます。移動やグループ化は 1 回の `Undo` で戻せます。

例えば「取付基準」を `PartBody` から出して `Body.2` の手前に移すには、`Body.2` の上端に横線が出たところで離します。配下の「穴の中心」と「取付面」も一緒に移ります。[ツリーの並び順](bodies.md#ツリーの並び順)を変えても形状の参照関係や計算順序は変わりません。

### 参照元を変更するとき

ツリーで要素を右クリックし、`Replace Reference...` を選びます。参照が複数ある場合は、変更する欄をクリックします。点や輪郭の一覧では対象行を選んで `Replace` を押し、置換先を指定します。間違えたら `Cancel` で元の形状に戻せます。

削除前に影響を調べるには `Parents/Children...` を使います。参照先がなくなる場合、`Isolate` が選択できれば、最後に計算できた形を保って参照を切り離せます。例えば、押し出し面の元の円を削除した後も、押し出し長さを編集できます。`Extract` で取り出した面は元の面に依存します。元の面を削除する前に参照先を変更してください。

## 参照を選択する

- ツールの起動前に選んだ要素が入力に使えます。作成方式が意図と違う場合は `Type` で変更します。
- 起動後に選ぶときは、入力欄をクリックしてからツリーまたは 3D 画面で選択します。選択中の欄は青く表示されます。
- 参照が足りない場合は、欄を右クリックし `Create Point`、`Create Line`、`Create Plane` などを選びます。例えば 3 点平面を作成中に点を追加できます。子の定義を確定すると元の画面に戻ります。最後に親を `Cancel` すると途中で作った要素も破棄されます。
- 方向は入力欄のメニューから `X Axis`、`Y Axis`、`Z Axis` を選択できます。点を数値で指定する場合は `Enter XYZ…` または点の一覧の `XYZ…` を使います。
- 平面のオフセットと傾斜、面の押し出しと回転では、プレビューに方向と寸法が表示されます。矢印の先端をクリックすると `Reverse direction` が切り替わります。
- 必要な要素を選択すると `Preview` と `OK` が有効になります。形状を作れない場合は表示されたエラーに沿って参照や数値を変更します。

### Plane の 12 方式

| Type | 必要な入力と使い方 |
|---|---|
| Offset from plane | 平面と距離。平らなソリッド面も選べます |
| Parallel through point | 平面と点。指定した点を通る平行な面を作成 |
| Angle / Normal to plane | 平面、それに平行な回転軸、角度。90° で垂直。`Project axis onto plane` で軸を基準面に投影 |
| Through three points | 一直線に並ばない 3 点。1 点目が原点、1 点目から 2 点目が H 方向 |
| Through two lines | 交差する 2 直線、または異なる平行な 2 直線 |
| Through point and line | 直線とその上にない点 |
| Through planar curve | 1 平面に収まる円、円弧、スプライン |
| Normal to curve | 曲線と位置。`Ratio` の 0.5 は弧長の中点。`Distance` または通過点でも指定可能 |
| Tangent to surface | 面と、その面上の点。曲面に接する平面を作成 |
| Equation | 係数 A、B、C、D から `Ax + By + Cz = D` を満たす平面を作成 |
| Mean through points | 3 点以上から近似平面を作成 |
| Between | 2 平面と比率。0.5 で中間面。交差する平面の場合は角を分割 |

### Point と Line で穴中心に軸を立てる

1. `Help > Samples > Four-Hole Plate` を選択します。上面の穴の円周を選び、**Point** の `Circle / Sphere center` を確定します。
2. **Line** の `Point-Direction` で `Point.1` を指定します。`Direction` のメニューで `Z Axis` を選び、`End` を **20 mm** にして確定します。
3. 穴のスケッチを編集すると、作成した点と軸が穴中心に追従します。直線を [Shaft / Groove](shaft-groove.md) の回転軸にも使えます。

| ツール | Type の選び方 |
|---|---|
| Point | `Coordinates` で XYZ を入力。`Relative to` に基準点を指定すると相対座標。`On curve` は長さか比率、`On plane` は平面内の H・V 座標、`On surface` は面上の位置か U・V の比率。`Circle / Sphere center` は円・円弧・球面の中心、`Tangent on curve` は指定方向に接する位置、`Between` は 2 点間の指定比率 |
| Line | `Point-Point` は 2 点、`Point-Direction` は点と方向、`Angle / Normal to curve` は支持平面・曲線・点・角度、`Tangent to curve` は曲線上の接線、`Normal to surface` は面上の法線、`Bisecting` は交差する 2 直線の角の二等分線 |

平面上や曲面上をクリックして点を作成すると、確定時に平面内の H・V 座標や曲面の U・V の比率を記録します。例えば高さ 20 mm の円筒面の中間に置いた点は、円筒面の高さを 40 mm に変えると 20 mm の位置に移動します。

画面で選んだ位置から数値指定に戻すには `Use picked position` をオフにします。直線の長さは `Start` と `End`、対称に伸ばすときは `Symmetric`、平面や直線上の点まで伸ばすときは `Up to` を使います。

## 空間内の円・円弧とスプライン

**Circle / Arc** では中心と半径、中心と通過点、2 点と半径、3 点、中心と軸の 5 方式を選べます。`Radius` は `Diameter` に切り替えられます。複数の解がある場合は `Solution` を変えます。3 点の円弧は 1 点目から 2 点目を通り、3 点目で終わります。

**Spline** では、空間内の 3 点以上を順に通る曲線を作ります。次の例は `XYZ…` で 4 点を追加した設定です。

![4 点を通る Spline の作成画面](../assets/screenshots/geometry-spline.png)

- `Insert` で選択行の前に追加し、`Replace` で点を入れ替えます。`Remove` はその行を外し、`↑` と `↓` は並び順を変えます。XYZ で直接入力した点は行をダブルクリックして修正できます。参照した点を移動する場合は参照元を編集します。
- `Closed` で閉じた曲線を作れます。開いた曲線の両端には `Start tangent` と `End tangent` で方向を、`Start strength` と `End strength` で接線の強さを指定できます。

## 直径 20 mm、高さ 30 mm の円筒面を作る

1. 新しい部品で **Circle** を起動し、`Center and radius` を選びます。`Center` を右クリックし、`Enter XYZ…` で (0, 0, 0) を入力します。
2. `Plane` で `XY plane` を選び、`Radius` を **10 mm** にして確定します。
3. `Circle.1` を選択して **Surfaces > Extrude** を起動します。`Direction` に `Z Axis`、`Length` に **30 mm** を指定します。
4. `Preview` で確認して `OK` を押します。[Measure Item](measure.md) で円筒面を選ぶと、面積は **600π ≈ 1,884.956 mm²** です。

![Circle.1 を Z 方向に 30 mm 押し出す Extrude の設定](../assets/screenshots/geometry-extrude.png)

| 操作 | 生成する面 |
|---|---|
| Extrude | 曲線やスケッチを指定方向へ押し出した側面 |
| Revolve | 曲線やスケッチを指定した軸のまわりに回した面。360° で 1 周 |
| Fill | 同じ平面上の閉じた輪郭に張る平面。内周を加えると穴が開く |
| [Extract](shape-operations.md) | 面、辺、点を取り出す。接線が連続する隣の面も指定可能 |
| [Join](shape-operations.md) | 複数の曲線や面をつなぐ |
| [Split](shape-operations.md) | 曲線やサーフェスを分割し、残す部分を選ぶ |
| [Trim](shape-operations.md) | 交差する 2 本の曲線や 2 枚の面を互いに切り詰めてつなぐ |

**サーフェスに厚さはありません。** Extrude で円を押し出すと両端が開いた状態になります。面積は計測できますが、質量や体積には加算されません。中身の詰まった円柱を作るときは、スケッチに円を描き [Pad](pad-pocket.md) で押し出します。

同じ円筒面を [Python Console](python.md) で作るには、`Target` を `New Part` にして以下を実行します。最後の行で計測結果をツリーに残します。

```python
rim = circle3d(center=(0, 0, 0), radius=10)
sheet = extrude_surface(rim, direction="Z", length=30)
measure_item(sheet, keep=True)
```

作成した平面や平らな面はスケッチの支持面として利用できます。曲面を利用する場合は、面上に点を作って `Tangent to surface` で接平面を作成してからスケッチを開始します。

## カバーの高さを変えて面積を確認する

1. `Tools > Python Console` で `New Part` を選び、次のコードを入力します。長さの単位は mm です。
2. `Run` を押します。プレビューが出た場合は形を確認して `Apply` を押します。
3. ツリーの `Canopy profile` にある `Point.3` をダブルクリックし、Z を 36 から 48 に変えて `OK` を押します。
4. 中央の点に合わせてスプラインとカバーが変形し、`MeasureItem.1` の面積が約 6,414.90 mm² から約 6,862.20 mm² に変わります。板と穴の寸法はそのままです。

```python
plate(100,60,6)
corner_holes(d=6,offset=10)
guides = new_group("Canopy profile")
left = point3d(4,4,6)
rise = point3d(16,4,28)
crown = point3d(50,4,36)
fall = point3d(84,4,28)
right = point3d(96,4,6)
arc_path = spline3d(points=[left,rise,crown,fall,right])
cover = new_group("Canopy surface",parent=guides)
skin = extrude_surface(arc_path,direction="Y",length=52)
appearance(skin,color="20B7C3",transparency=26)
appearance(arc_path,color="FFE381")
measure_item(skin,keep=True)
```

[← Python Console](python.md) · [操作マニュアル](../README.md) · [アイコン一覧](icons.md)
