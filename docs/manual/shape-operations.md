[← ShapeSet の整理](shapeset-management.md) · [操作マニュアル](../README.md) · [基準要素・3D 曲線・サーフェス](geometry.md)

# 断面を取り、曲線やサーフェスを加工する

4 穴プレートの断面から外周だけを押し出し、次に円筒面へ矩形を投影して窓を開けます。最後に、交差する 2 枚の面から L 字形の面を作ります。どの操作も通常の `Part Design` 画面で行い、結果は [ShapeSet](shapeset-management.md) に入ります。**ソリッドの形状や体積は変わりません。**

**完成例をすぐに試すには** [Cylinder Window.watPart](../assets/parts/Cylinder%20Window.watPart) を `File > Open…` で開きます。`ShapeSet.1` を展開し、`Split.1` をダブルクリックすると、窓の内側と外側を選び直せます。元の形状を確かめるときは `Cancel` で戻り、`Circle.1` の半径を 10 mm から 12 mm に変えます。窓の位置が円筒面に追従し、開口後の面積が約 1,195.699 mm² から約 1,447.321 mm² に変わります。

右端のアイコン左下にある三角を押してツールを選びます。入力を指定するときは、パネルで目的の欄をクリックしてからツリーか 3D 画面で選びます。

| 目的 | 右側のパレット | ツール |
|---|---|---|
| 立体の断面や 2 面の交線を作る | Derived Geometry | <img src="../assets/icons/intersection.png" alt="" width="26"> [Intersection](#4-穴プレートの断面から外周を押し出す) |
| 外周・穴の輪郭や曲線の端点を取り出す | Derived Geometry | <img src="../assets/icons/boundary.png" alt="" width="26"> [Boundary](#境界や個々の要素を取り出す) |
| 元の形状に追従する面・辺・点を取り出す | Derived Geometry | <img src="../assets/icons/extract.png" alt="" width="26"> [Extract](#境界や個々の要素を取り出す) |
| 曲線同士、または面同士をつなぐ | Shape Operations | <img src="../assets/icons/join.png" alt="" width="26"> [Join](#矩形の-4-辺をつなぐ) |
| 点や曲線を平面や曲面に写す | Derived Geometry | <img src="../assets/icons/projection.png" alt="" width="26"> [Projection](#円筒の片側にだけ投影する) |
| 一方を切断に使い、もう一方を分割する | Shape Operations | <img src="../assets/icons/split.png" alt="" width="26"> [Split](#投影した輪郭で窓を開ける) |
| 両方を切り詰めてつなぐ | Shape Operations | <img src="../assets/icons/trim3d.png" alt="" width="26"> [Trim](#交差する-2-枚の面を-l-字形に仕上げる) |

## 4 穴プレートの断面から外周を押し出す

1. `Help > Samples > Four-Hole Plate` を選びます。ツリーで `XY plane` を選び、[Plane](geometry.md) の `Offset from plane` で **5 mm** 離した平面を作ります。板厚 10 mm のちょうど中央です。
2. **Intersection** を起動し、`Element 1` にツリーの **PartBody**、`Element 2` に **Plane.1** を指定します。立体全体を切った断面を取るため、ここではツリーの Body 行を選びます。
3. `Preview` を押します。`Results` に 100 × 60 mm の外周と直径 6 mm の円 4 本、計 **5 本** が並びます。3D 画面で円をクリックするか、一覧のチェックを外すとその円を除外できます。
4. この作例では `Select All` で 5 本すべてを選び、`OK` で確定します。ツリーに **Intersection.1** が 1 行できます。

![4 穴プレートの中央を通る断面と 5 本の輪郭の選択](../assets/screenshots/shape-section.png)

5. ツリーで `Intersection.1` を選んで **Boundary** を起動します。`Boundary of` を確認し、`Propagation` を **Outer boundary** にします。`Preview` で外周だけが残ることを確認し、`OK` を押します。
6. `Boundary.1` を選び、**Surfaces > Extrude** を起動します。`Direction` を右クリックして `Z Axis` を選び、`Length` に **30 mm** を指定して確定します。
7. [Measure Item](measure.md) で `Boundary.1` の長さと押し出した面の面積を確認します。外周は **320 mm**、面積は 320 × 30 = **9,600 mm²** です。

**確定後に穴の円だけを使うには**、3D 画面で目的の円を選びます。⌘ または Control を押しながら別の円を選ぶと複数指定できます。ツリーの `Intersection.1` を選ぶと断面全体を使えます。

### 境界や個々の要素を取り出す

**Boundary** は入力と `Propagation` によって取り出す範囲が変わります。

| 入力 | Propagation | 結果 |
|---|---|---|
| 穴のある面 | All boundaries | 外周とすべての内周 |
| 面、または同一平面上の閉じた輪郭群 | Outer boundary / Inner boundaries | 外周だけ、または穴の輪郭だけ |
| 面の 1 辺 | Complete boundary | その辺を含む境界を 1 周 |
| 面の 1 辺 | Point continuity / Tangent continuity | 端点でつながる範囲、または接線が連続する範囲 |
| 面の 1 辺 | No propagation | 選んだ辺だけ |
| 開いた曲線 | All boundaries | 両端の点 |

**Extract** で 1 面を取り出すには `Single face` を選びます。複数の穴の円や点をまとめるときは `Multiple elements` で、辺だけ、点だけ、面だけというように種類をそろえます。面を選んで `Tangent continuity` にすると、接線が連続する隣接面も含められます。選んだ面だけを使うときは `No propagation` にします。

## 円筒面に窓を開ける

### 矩形の 4 辺をつなぐ

1. `File > New Part` で新しい部品を開きます。[Circle](geometry.md) の `Center and radius` で、中心 (0, 0, 0)、平面 `XY plane`、半径 **10 mm** の円を作ります。中心は `Center` を右クリックし `Enter XYZ…` で指定できます。
2. `Circle.1` を **Surfaces > Extrude** で `Z Axis` 方向に **20 mm** 押し出します。これが窓を開ける円筒面 `Extrude.1` です。
3. **Line** の `Point-Point` で、下表の 4 辺を 1 本ずつ描きます。`Points` の `XYZ…` で 2 点を順に入力し、`End` はオフのまま確定します。座標の単位は mm です。

| 直線 | 始点 (X, Y, Z) | 終点 (X, Y, Z) |
|---|---|---|
| Line.1 | (−3, −20, 5) | (3, −20, 5) |
| Line.2 | (3, −20, 5) | (3, −20, 15) |
| Line.3 | (3, −20, 15) | (−3, −20, 15) |
| Line.4 | (−3, −20, 15) | (−3, −20, 5) |

4. ツリーで `Line.1` を選び、⌘ または Control を押しながら残りの 3 本を追加します。**Join** を起動し、`Elements` に 4 本入っていることを確認します。矩形の角は直角なので `Check tangency` はオフにして `OK` を押します。

`Join.1` は幅 6 mm、高さ 10 mm の閉じた輪郭です。面同士を結合する場合も **Join** を使えます。3 枚以上の面が同じ 1 辺を共有する形状は作れません。

| Join の設定 | 確認すること |
|---|---|
| Merging distance | 接続とみなす距離。初期値は 0.001 mm。意図しない隙間があるときは、まず元の端点や面の位置を確認します |
| Check connectivity | すべてがひと続きかを確認。離れた要素も 1 つの履歴にまとめる場合はオフにします |
| Check manifold | 1 点から 3 本以上の線が分岐するなど、接続に問題がないかを確認 |
| Check tangency | つなぎ目で折れ曲がっていないかを確認 |

### 円筒の片側にだけ投影する

1. **Projection** を起動し、`Type` を **Along a direction** にします。`Projected` に `Join.1`、`Support` に `Extrude.1` を指定します。
2. `Direction` を右クリックし **Y Axis** を選び、`Preview` を押します。円筒の手前と奥の両方に矩形が写り、2 つの候補ができます。

![Y 軸方向へ投影すると円筒の手前と奥に 2 つの候補ができる](../assets/screenshots/shape-projection.png)

3. **Nearest solution** をオンにします。元の矩形に近い側 (Y が負の側) の輪郭だけになったら `OK` で確定します。

投影方向を指定せずに面の法線方向へ写すには `Normal` を選びます。複数の点や離れた輪郭を選ぶと、それぞれの入力に最も近い解を残せます。曲面への法線投影には 1 面を指定します。投影が面の境界を越える場合は、方向を指定して投影します。候補が等距離にあるときは `Nearest solution` をオフにし、3D 画面か一覧で残す輪郭を指定します。

### 投影した輪郭で窓を開ける

1. **Split** の `Target` に **Extrude.1**、`Cutting element` に **Projection.1** を指定し、`Preview` を押します。
2. **赤い半透明の部分が取り除かれます。** `Elements to keep` で大きい方の **1,195.7 mm²** にチェックが入っていることを確認します。反対側が選ばれていたら `Other side` で切り替えます。3D 画面で窓の内側をクリックしても残す側を入れ替えられます。
3. `OK` で確定します。切断に使った `Projection.1` は表示されたままです。窓の縁を見やすくするには、ツリーで `Projection.1` を右クリックして `Hide` を選びます。

![円筒面に投影した輪郭の内側を Split で取り除くプレビュー](../assets/screenshots/shape-split.png)

切り取った面積は約 **60.939 mm²**、残る円筒面は約 **1,195.699 mm²** です。投影前の矩形は 60 mm² ですが、円筒上では幅 6 mm の直線が約 6.094 mm の円弧になるため、切り取る面積が少し増えます。

**両側を残して境界だけを作る**ときは `Keep both sides` をオンにします。切断に平面や別のサーフェスも使えます。曲線で面を分ける場合は、面上で閉じた輪郭を作るか、面の端から端まで線を通します。面から離れた曲線は、先に **Projection** で面上に写します。

曲線の **Split** では、曲線の途中にある点や、交差する曲線・平面・面を切断に使えます。円など閉じた曲線を 2 つに分けるには 2 か所の切断点が必要です。

## 交差する 2 枚の面を L 字形に仕上げる

1. `File > New Part` で **Line > Point-Point** を使い、(−5, 0, 0) から (5, 0, 0) までの直線と、(0, −4, 0) から (0, 4, 0) までの直線を作ります。
2. 直線を 1 本ずつ **Surfaces > Extrude** で `Z Axis` 方向に **20 mm** 押し出します。真上から見ると十字に交わる 2 枚の面ができます。
3. **Trim** を起動し、`Target` に `Extrude.1`、`Cutting element` に `Extrude.2` を指定します。`Preview` で 4 領域に分かれ、各面の片側ずつが赤い半透明になっていることを確認します。
4. 1 枚目の残す側は `Other side`、2 枚目は `Other side of second element` で入れ替えます。目的の向きの L 字になったら `OK` を押します。

![交差した 2 枚の面を Trim で切り詰めて L 字にするプレビュー](../assets/screenshots/shape-trim.png)

`Trim.1` は幅 5 mm と 4 mm、高さ 20 mm の 2 面が 1 辺を共有します。面積は (5 + 4) × 20 = **180 mm²** です。交差する曲線同士にも **Trim** を使えます。面の端まで交線が届かず領域が分かれないときは、元の押し出し長さなどを調整してから切り直します。

### 領域を一覧で選ぶとき

**Split** と **Trim** では、`Elements to keep` にするとチェックした部分を残し、`Elements to remove` にするとチェックした部分を取り除きます。表示を切り替えるとチェックが反転し、残る形は維持されます。各入力が 2 領域に分かれた場合は、一方を選ぶと反対側が自動で切り替わります。選び直すには `Reset` を押します。

### 元の形状の表示と再編集

確定すると **Join** と **Trim** は加工した入力を、**Split** は `Target` だけを自動で隠します。元の形も表示して比較するには、確定前に `Keep inputs visible` をオンにします。ソリッドや切断に使った平面の表示状態は維持されます。輪郭の一部や複数面のうち 1 面だけを使う場合には、元の要素全体が消えないように表示を保ちます。

非表示の要素もツリーに残ります。ダブルクリックで元の寸法を変えると、参照する結果も再計算されます。形状変更によって選んだ輪郭の対応が曖昧になった場合は、該当する操作を開き直し、`Preview` で残す輪郭を選び直してください。参照そのものを入れ替えるには [Replace Reference...](geometry.md#参照元を変更するとき) を使います。

[← ShapeSet の整理](shapeset-management.md) · [操作マニュアル](../README.md) · [計測](measure.md) · [保存と再読込](files.md) · [部品を組み立てる →](assembly.md)
