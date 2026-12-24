# WATCAD Python API v3

[操作マニュアル](../../README.md) · [開発者向け資料](../README.md) · [関数定義](../../../src/watcad/cadscript_api.py)

**Tools → Python Console** から、WATCAD の作図・計測関数をローカルで使えます。ログインは不要です。チャットの **Model** も同じ関数で形状を提案します。入力欄の **API Reference** で引数を確認できます。

[Body と参照](#body-と参照) · [3D作図](#3d作図) · [部品と穴](#部品と穴) · [計測と外観](#計測と外観) · [スケッチと寸法](#スケッチと寸法) · [ソリッド加工](#ソリッド加工) · [ブーリアン演算](#ブーリアン演算) · [ツリー操作](#ツリー操作) · [画面操作](#画面操作)

## 最初の部品

1. **Target** で **New Part** を選びます。
2. **Insert example… → Four-hole plate** を選ぶか、次の2行を入力して **Run** を押します。

```python
plate(100,60,10)
corner_holes(d=6,offset=10)
```

3. この例では、形状の検証に成功すると部品が作成されます。未確認の項目がある場合や **Preview Rebuild** で寸法を変更するときは、プレビューで形状を確認して **Apply** で確定します。**Cancel** で破棄できます。

板は原点から +X に100、+Y に60、+Z に10 mm。穴の中心は (10,10)、(10,50)、(90,10)、(90,50) mm、直径はすべて6 mmです。体積は約58,869.03 mm³です。ツリーに **Pad** と **Pocket**、各加工の入力スケッチが残ります。1回の **Undo** で今回の作図全体を取り消せます。

外周の辺と穴の中心との距離を拘束し、4個の円に等半径拘束を付けています。板の幅を120 mmに変えると、右側2個の穴が X=110 mmに移ります。穴径の変更は、穴用のスケッチで直径寸法を1つ編集します。

## 対象と単位

- 1回の実行で変更する Part は1つです。作図先の Body は途中で切り替えられます。別の Part からのコピーではコピー元の部品は変更されません。
- 長さは mm、角度は度、座標は右手系です。スケッチ上の `x`、`y` はその面の H、V 軸に沿います。`'XY'` は X、Y、`'YZ'` は Y、Z、`'ZX'` は Z、X の順です。
- `'top'` は Body の最高点を含み +Z を向く平面です。一意に決まらなければ、目的の面を選んで `'s1'` を使います。
- `'s1'`、`'s2'` は選択順です。参照するスケッチは `'k1'`、加工は `'f2'`、Body は `'b0'`、保存した計測は `'m10'` のように内部IDを指定できます。`Pad.1` の「1」は内部IDを表しません。既存要素を手動で指定するときはツリーで選んで `'s1'` を使えます。

## Body と参照

| 関数 | 動作 |
|---|---|
| `new_body(alias=None)` | 空の Body を追加し、作図先にします。任意で、この実行中だけ使う名前を付けます。 |
| `use_body(body)` | 作図先を切り替えます。PartBody は `'b0'` です。 |
| `find_element(alias, kind, body=None, shape='any', position=None)` | `face`、`edge`、`point` を検索し、候補を名前で参照します。形状は `hole`、`plane`、`cylinder`、`line`、`circle`、`any`、位置は `top`、`bottom`、`left`、`right`、`front`、`back` から指定します。 |

複数の穴の中から特定の1つを使いたいときは、画面で先に選び、`'s1'` を使います。自動検索を使う場合は、次のように検索した面を後続の命令で共有できます。

```python
plate(80,40,10)
hole_pattern([(40,20)])
find_element('bore','face',shape='hole')
measure_hole('bore')
new_body('bolt')
simple_bolt('bore')
appearance('bolt',color='16bfb5')
```

## 3D作図

ツリー上の幾何要素は `'g2'`、[ShapeSet](../../manual/geometry.md#shapeset-で整理する) は `'t1'` のように内部 ID で参照します。選択順の `'s1'` も使えます。新しい ShapeSet や 3D 要素の作成結果は、次のように実行中だけ有効な参照名に割り当てられます。`alias='p1'` で命名する場合は、後続の引数では `'p1'` と引用符を付けます。

```python
group = new_group("Construction")
use_group(group)
p1 = point3d(0, 0, 0)
p2 = point3d(100, 0, 0)
p3 = point3d(0, 50, 30)
support = plane(method="three_points", points=[p1, p2, p3])
curve = spline3d(points=[p1, p2, p3])
surface = extrude_surface(profile=curve, direction="Z", length=30)
```

この例は **Insert example… → 3D spline and surface** でも試せます。3点を通る平面とスプラインを作成し、曲線から Z 方向に長さ30 mm の面を作成します。平面でスケッチを始めるには `sketch(support)`、面積を測るには `measure_item(surface)` を追加します。

| 関数 | 動作 |
|---|---|
| `new_group(name=None, parent=None, alias=None)` | ShapeSet を追加して幾何要素の作図先にします。`parent` 省略時は部品の直下、`'b0'` は PartBody の下、`'active'` は現在の作図先 Body の下です。別の Body や ShapeSet の ID または参照名も指定できます。 |
| `use_group(group)` | 幾何要素の作図先を指定した ShapeSet に切り替えます。スケッチや Pad の作図先は変わりません。 |
| `point3d(x=None, y=None, z=None, method='coordinates', origin=None, curve=None, ratio=None, distance=None, plane=None, h=None, v=None, surface=None, u=None, face=None, direction=None, solution=None, points=None, alias=None)` | 空間内の点を作成します。座標値の単位は mm、曲面の u、v は 0〜1 です。 |
| `plane(method='offset', plane=None, offset=None, reverse=None, point=None, axis=None, angle=None, project=None, points=None, lines=None, line=None, curve=None, ratio=None, distance=None, surface=None, face=None, a=None, b=None, c=None, d=None, planes=None, alias=None)` | 平面を作成します。angle の軸は X、Y、Z や作成済みの直線を使います。 |
| `plane3d(method='offset', plane=None, offset=None, reverse=None, point=None, axis=None, angle=None, project=None, points=None, lines=None, line=None, curve=None, ratio=None, distance=None, surface=None, face=None, a=None, b=None, c=None, d=None, planes=None, alias=None)` | `plane` と同じ平面作成コマンドです。 |
| `line3d(method='two_points', points=None, start=None, end=None, symmetric=None, reverse=None, upto=None, point=None, direction=None, curve=None, plane=None, angle=None, surface=None, face=None, lines=None, solution=None, alias=None)` | 空間内の直線を作成します。start、end は始点からの距離、upto は点または平面です。 |
| `circle3d(method='center_radius', center=None, plane=None, radius=None, point=None, points=None, solution=None, axis=None, alias=None)` | 空間内の円を作成します。支持面の既定は XY です。 |
| `arc3d(method='center_radius', center=None, plane=None, radius=None, start=None, end=None, point=None, points=None, solution=None, axis=None, alias=None)` | 円と同じ方式で円弧を作成します。角度の単位は度です。 |
| `spline3d(points=None, closed=None, start_tangent=None, start_strength=None, end_tangent=None, end_strength=None, alias=None)` | 3点以上の通過点を順に指定します。端点接線の方向と強さも設定できます。 |
| `extrude_surface(profile=None, direction=None, length=None, reverse=None, alias=None)` | 曲線を指定方向に正の長さで押し出します。端面は付きません。 |
| `revolve_surface(profile=None, axis=None, angle=None, reverse=None, alias=None)` | 直線軸のまわりに回転させます。既定は360度です。 |
| `fill_surface(profile=None, alias=None)` | 同じ平面上の閉じた輪郭を面にします。内周にも対応します。 |
| `extract_surface(surface=None, face=None, alias=None)` | 選択したソリッド面やサーフェスを抽出します。複数面から選ぶときは0から始まる面番号を指定します。 |
| `projection(projected, support, direction=None, nearest=None, selected=None, alias=None)` | 点や曲線を平面や曲面に投影します。方向を省略すると法線方向です。`nearest=True` で入力の点や輪郭ごとに最も近い解を残します。 |
| `intersection(first, second, selected=None, alias=None)` | 曲線、平面、サーフェスの交点や交線を作成します。Body と平面で断面線を作れます。 |
| `boundary(source, mode=None, selected=None, alias=None)` | 境界を取り出します。`mode` は `all`、`outer`、`inner`、`complete`、`point`、`tangent`、`none`。個別の辺には `none` を使います。 |
| `extract(elements, propagation=None, alias=None)` | 同じ種類の点、辺、面を単独または複数で抽出します。`propagation` は `none` または接線伝播の `tangent` です。 |
| `join(elements, tolerance=None, connectivity=None, manifold=None, tangency=None, keep_inputs=None, alias=None)` | 曲線同士または面同士を結合します。既定の結合許容差は 0.001 mm で、接続と多様体を検査します。接線連続も確認する場合は `tangency=True` とします。 |
| `split(target, cutter, other=None, both=None, keep=None, remove=None, keep_inputs=None, alias=None)` | 曲線や面を切断します。`other=True` で残す側を反転し、`both=True` で両側を保持します。Body の切断には使えません。 |
| `trim3d(target, cutter, other=None, other2=None, keep=None, remove=None, keep_inputs=None, alias=None)` | 2曲線または2面を相互にトリムします。`other` と `other2` でそれぞれ残す側を反転します。スケッチ内のトリムは `trim` です。 |
| `set_geometry(target, field, value)` | 既存要素の数値を変更します。例は `set_geometry('g2','offset',5)` です。 |

`profile` には曲線の参照、参照のリスト、スケッチの ID を指定します。スケッチ作図中に省略すると、そのスケッチを使用します。点には XYZ の組、方向には単位軸 `'X'`、`'Y'`、`'Z'` やベクトルも指定できます。

次の例では `PartBody` の下に「取付基準」を作り、子の「穴の中心」に点を置いてから、親へ作図先を戻して平面を追加します。

```python
base = new_group("取付基準", parent="b0")
centers = new_group("穴の中心", parent=base)
point3d(10, 10, 0)
use_group(base)
plane(plane="XY", offset=5)
```

各 `method` で使用する主な引数は次のとおりです。円と円弧の作成方式は共通です。

- **point3d**　`coordinates(x, y, z, origin)`、`on_curve(curve, ratio)`、`on_plane(plane, h, v)`、`on_surface(surface, u, v)`、`center(curve)`、`tangent(curve, direction, solution)`、`between(points, ratio)`
- **plane**　`offset(plane, offset, reverse)`、`parallel(plane, point)`、`angle(plane, axis, angle, project, reverse)`、`three_points(points)`、`two_lines(lines)`、`point_line(point, line)`、`planar_curve(curve)`、`normal(curve, ratio, point)`、`tangent(surface, point)`、`equation(a, b, c, d)`、`mean(points)`、`between(planes, ratio, reverse)`
- **line3d**　`two_points(points)`、`point_direction(point, direction)`、`angle(curve, plane, point, angle)`、`tangent(curve, point)`、`normal(surface, point)`、`bisector(lines, solution)`
- **circle3d**　`center_radius(center, plane, radius)`、`center_point(center, plane, point)`、`two_points_radius(points, plane, radius, solution)`、`three_points(points)`、`center_axis(center, axis, radius)`

たとえば、穴の位置を変更しても中心点と平面が追従するように作図できます。先に穴の円周を1つ選択します。

```python
center = point3d(method='center', curve='s1')
base = plane(method='parallel', plane='XY', point=center)
normal_axis = line3d(method='point_direction', point=center, direction='Z', end=30)
```

### 断面線から外周を取り出して面を分割する

空の部品で次のコードを実行します。4穴プレートの厚み中央を通る断面から、外周だけを30 mm押し出し、Z=20 mm で面を切ります。元の板と4つの穴はそのままです。標準サンプルを開いている場合は最初の2行を省きます。

```python
plate(100, 60, 10)
corner_holes(d=6, offset=10)
section_plane = plane3d(plane="XY", offset=5)
section = intersection("b0", section_plane)
rim = boundary(section, mode="outer")
wall = extrude_surface(rim, direction="Z", length=30)
limit = plane(plane="XY", offset=20)
piece = split(wall, limit, keep=(50, 0, 10))
```

`intersection`、`projection`、`boundary` は `selected` を省略すると全結果を1つの履歴にまとめます。1本を次の操作に使うには、画面上でその曲線だけを選択し、次のコードで `extrude_surface("s1", direction="Z", length=10)` のように参照します。個別の辺や端点、複数面から選んだ1面も `"s1"` で参照できます。結果キーが分かっている場合は、その文字列のリストを `selected` に指定できます。

`join`、`split`、`trim3d` は処理した ShapeSet の入力要素を自動で隠します。`split` の切断要素は表示状態を維持します。`keep_inputs=True` を指定すると入力の表示を変更しません。

曲線や面を切るときは、残したい領域内の点を `keep=[(x, y, z)]`、除きたい領域内の点を `remove=[(x, y, z)]` として指定できます。`keep`、`remove`、`both=True` のうち使えるのは1つだけです。次の例では2本の直線を交点で切り、X 正方向の 5 mm と Y 正方向の 4 mm を残します。

```python
a = line3d(points=[(-5, 0, 0), (5, 0, 0)])
b = line3d(points=[(0, -4, 0), (0, 4, 0)])
corner = trim3d(a, b, keep=[(3, 0, 0), (0, 2, 0)])
```

### 円筒面への投影と開口

[円筒面に窓を開ける作例](../../manual/shape-operations.md#円筒面に窓を開ける)の作図コードです。[完成例](../../assets/parts/Cylinder%20Window.watPart)では `Split.1` だけを表示しています。

```python
rim = circle3d(center=(0, 0, 0), radius=10)
cylinder = extrude_surface(rim, direction="Z", length=20)
a = line3d(points=[(-3, -20, 5), (3, -20, 5)])
b = line3d(points=[(3, -20, 5), (3, -20, 15)])
c = line3d(points=[(3, -20, 15), (-3, -20, 15)])
d = line3d(points=[(-3, -20, 15), (-3, -20, 5)])
frame = join([a, b, c, d])
window = projection(frame, cylinder, direction="Y", nearest=True)
shell = split(cylinder, window)
```

## 部品と穴

| 関数 | 動作 |
|---|---|
| `plate(width, height, thickness)` | 空の Body に矩形の板を作成。XY 平面の左下隅が原点です。 |
| `corner_holes(d=6, offset=10, support='top', body=None)` | 矩形の平面に等径の貫通穴4個を配置。`offset` は隣接する各辺から穴中心までの距離です。`body` を指定する場合は作図先と同じIDを使います。 |
| `hole_pattern(centers, d=6, support='top', depth=None)` | 支持面上の中心座標のリストに等径穴を配置。既定は貫通。止まり穴では正の深さを与え、底が材料内に残るようにします。 |
| `stepped_shaft(sections)` | 空の Body に +X 方向の段付きシャフトを作成。各組を **直径、軸方向長さ** の順に入力します。1〜12区間で、隣り合う同径の区間は入力時に1つにまとめてください。 |
| `bracket(width, height, depth, thickness)` | 空の Body に XY 平面の L 字断面を作り +Z に押し出します。X=0 と Y=0 側の脚は同じ板厚です。 |
| `simple_bolt(hole='s1', diameter=None, length=None, head_diameter=None, head_height=None, reverse=False)` | 別の空の Body に、穴の軸と座面に追従する、円筒形の頭を持つねじ山なしのボルトを作成。軸部と頭部はそれぞれスケッチと Pad で編集できます。 |

各コードブロックを別の **New Part** で試せます。

```python
plate(80,40,12)
hole_pattern([(20,20),(60,20)],d=8,depth=5)
```

```python
stepped_shaft(
    sections=[(20,30),(30,50),(20,30)]
)
```

```python
bracket(80,60,30,6)
```

4穴プレートの穴の円周、円の中心、または円筒の内面を1つ選び、次の例を**その部品**に対して実行します。直径6 mmの穴に直径5.7 mmの軸部が入り、直径差は0.3 mmです。

```python
new_body('bolt')
simple_bolt('s1',diameter=5.7,length=13,head_diameter=9,head_height=3)
```

円周を選ぶとその側が入口になります。貫通穴で `reverse=True` を指定すると反対側に頭が来ます。対象は両端に完全な円形境界を持つ、座面に垂直な円筒穴です。軸径は穴径より小さく、頭径は穴径より大きくします。止まり穴では軸長が深さを超えるとエラーになります。

省略時の仮寸法は穴径を D、深さを L として、軸径 0.95D、軸長 L + 0.5D（止まり穴は 0.9L）、頭径 1.5D、頭高さ 0.5D です。規格ねじの選定や周囲との干渉確認は別途行ってください。

## 計測と外観

| 関数 | 動作 |
|---|---|
| `measure_item(target='s1', exact=False, keep=False)` | 単一要素の長さ、半径、面積などを計測します。 |
| `measure_between(a='s1', b='s2', mode1='any', mode2='any', exact=False, supplement=False, keep=False)` | 2要素間の距離・角度を計測。各要素に `any`、`point`、`center`、`axis`、`edge`、`surface`、`infinite` を指定できます。`supplement=True` で補角を求めます。 |
| `measure_inertia(targets=('part',), density=None, keep=False)` | 部品全体または指定した Body 群の体積、面積、質量、重心、慣性を計測します。省略時は [Part の材料](../../manual/materials.md) の密度を使います。未設定時は 1,000 kg/m³ で試算します。 |
| `measure_hole(hole='s1')` | 円筒穴の直径、深さ、入口中心、内向きの軸方向、貫通かどうかを返します。 |
| `edit_measure(target, targets=None, mode1=None, mode2=None, exact=None, supplement=None, visible=None)` | 保存した計測（`mID`）の参照先、計測モード、表示状態などを変更します。固定した計測を再計算するときは対象をすべて指定し直します。 |
| `appearance(targets, color=None, transparency=None)` | Body、Sketch や個別要素に色と透明度を設定。色は `#` を除いた16進数6桁、透明度は0〜100の整数です。 |
| `reset_property(targets)` | 対象とその下位要素の外観を初期値に戻します。 |

`keep=True` ではツリーに計測を追加します。慣性の保存時は `density` を省略すると、後で Part の材料を変更したときも質量と慣性が追従します。別の密度で試すときは `measure_inertia(density=2700)` のように `keep=False` のまま使います。

次の例では、穴の円周を2つ選択して中心間距離を残し、その後に円周どうしの最短距離を調べます。

```python
measure_between(mode1='center',mode2='center',keep=True)
measure_between(mode1='edge',mode2='edge',exact=True)
```

## スケッチと寸法

| 関数 | 動作 |
|---|---|
| `sketch(support='XY')` | 基準平面、`'top'` または選択平面でスケッチを開始します。 |
| `edit_sketch(sketch)` | 既存のスケッチを指定し、編集を始めます。 |
| `end_sketch()` | 作図中のスケッチを解き、ソリッドを追加せずに終了します。 |
| `point(x, y)` | 補助点を置きます。 |
| `axis(x1, y1, x2, y2)` | 始点と終点を指定し、回転に使う補助軸を引きます。 |
| `profile(points, closed=True, construction=False)` | 座標の組を順に結んで折れ線を描きます。`closed=False` で開いた線、`construction=True` で補助線になります。 |
| `line(x1, y1, x2, y2, construction=False)` | 始点、終点を指定。`construction=True` で補助線にします。 |
| `rectangle(x, y, width, height)` | 左下隅を基準に、下・右・上・左の順に4本の線を作ります。水平・垂直と端点の一致を拘束します。 |
| `circle(x, y, d)` | 中心と直径を指定します。 |
| `arc(x, y, r, start, end)` | 中心と半径、始角と終角を指定。+H 方向から反時計回りに、0 度より大きく 360 度より小さい角度を描きます。 |
| `dimension(kind, refs, value)` | 寸法拘束を追加します。`length`、`distance`、`dx`、`dy`、`radius`、`diameter`、`angle` が使えます。 |
| `coincident(a, b)` | 点同士や点と線などを一致させます。 |
| `parallel(a, b)` | 2直線を平行にします。 |
| `equal(a, b)` | 2直線を等長、または2つの円・円弧を等半径にします。 |
| `symmetry(a, b, axis)` | 最後の直線を軸として、先の2要素を対称にします。 |
| `constraint(kind, refs)` | `horizontal`、`vertical`、`perpendicular`、`concentric`、`tangent`、`midpoint`、`fix` または上記の幾何拘束を付けます。 |
| `construction(refs, enabled=True)` | 指定した曲線を補助要素にし、`False` で通常の要素に戻します。 |
| `trim(target, x, y)` | スケッチ座標で指定した位置を含む区間をトリムします。 |
| `move(target, x, y)` | 点・中心や線分・円弧の中点を指定座標まで移動します。円周を指定すると、中心を保って半径が変わります。 |
| `remove_elements(refs)` | スケッチ要素と、その要素に依存する拘束を削除します。 |
| `remove_constraint(dimension)` | 指定した拘束または寸法を削除します。 |
| `change_dimension(dimension, value)` | 編集中のスケッチの駆動寸法を変更します。 |
| `reference_dimension(kind, refs)` | 形状に追従する読み取り専用の参考寸法を追加します。 |
| `label_dimension(dimension, x, y)` | 寸法の表示位置をスケッチ座標で指定します。 |

スケッチ内の図形は作成順に `'e1'`、`'e2'` と指定します。始点は `'e1.start'`、終点は `'e1.end'`、中心は `'e1.center'`、原点は `'O'`、軸は `'H'`、`'V'` です。内部 ID を使う場合、図形は `'eid3'`、点は `'p2'`、寸法・拘束は `'d12'` のように指定します。選択した3Dの辺や点を `'s1'` で投影参照できます。円の中心を投影するときは `'s1.center'` を使います。

図形の作成値は初期形状を決めます。寸法を維持するには `dimension` を追加します。次の例では2本の直線を平行、等長にし、1本目の長さを20 mmにします。スケッチだけでも確定できます。

```python
sketch()
line(0,0,10,0)
line(0,8,10,8)
coincident('e1.start','O')
constraint('horizontal',['e1'])
parallel('e1','e2')
equal('e1','e2')
dimension('length',['e1'],20)
```

## ソリッド加工

| 関数 | 動作 |
|---|---|
| `pad(length, reverse=False, sketch=None, direction=None)` | スケッチを法線または指定方向に押し出します。 |
| `pocket(depth=None, reverse=False, sketch=None, direction=None)` | 指定方向に材料を切削します。既定は **Through All** です。 |
| `shaft(angle=360, axis='V', reverse=False, sketch=None)` | 指定軸の周りに回転して材料を追加します。 |
| `groove(angle=360, axis='V', reverse=False, sketch=None)` | 指定軸の周りに回転して材料を削ります。 |
| `edit_sweep(feature, sketch=None, length=None, angle=None, direction=None, axis=None, reverse=None, through_all=None)` | 上記4加工の定義を変更します。Pocket は `length` で深さ指定、`through_all=True` で貫通に切り替えます。 |
| `fillet(radius, targets=('s1',), tangent=True)` | 指定した辺・面に一定半径の丸みを付けます。 |
| `chamfer(length, angle=45, targets=('s1',), tangent=True, reverse=False, length2=None, flipped=None)` | 長さと角度、または2方向の長さで面取りします。`reverse=True` で基準側を一括反転します。`flipped` に個別に反転する辺のリストを指定できます。 |
| `edit_dress(feature, targets=None, radius=None, length=None, angle=None, length2=None, tangent=None, reverse=None, flipped=None)` | フィレット、面取りの対象や寸法を変更。個別反転の解除には `flipped='none'` を指定します。 |

押し出しや回転には閉じた輪郭が必要です。作成中のスケッチを使うか、`sketch='s1'` で選択したスケッチを指定してください。`reverse=True` で方向を反転します。

- 押し出し方向と回転軸にはグローバルの `'X'`、`'Y'`、`'Z'`、選択した直線エッジやスケッチ線、別スケッチの線 `'k1.e1'` などが使えます。
- 押し出しでは `'normal'`、基準平面、または選択した平面の法線方向も使えます。スケッチ平面に平行な方向は指定できません。
- 回転ではスケッチの `'H'`、`'V'`、`'construction'`（補助軸）、`'e1'` なども選べます。

```python
sketch('XY')
rectangle(0,0,60,30)
pad(8)
sketch('top')
circle(30,15,6)
pocket()
```

フィレットと面取りでは `targets=['s1','s2']` のように複数の辺・面を指定できます。`'top'` は穴の縁も含む上面全周、`'top_outer'` は矩形の外周4辺です。接線伝播を止めるには `tangent=False` を指定します。

```python
plate(100,60,10)
corner_holes()
fillet(2,targets=['top_outer'])
```

## ブーリアン演算

| 関数 | 動作 |
|---|---|
| `boolean(kind, tools=None, keep=None, remove=None, fill=None)` | 現在の作図先を加工先にし、`tools` を工具 Body として演算します。 |
| `edit_boolean(feature, tools=None, keep=None, remove=None, fill=None)` | 既存の演算で工具や領域指定を変更します。領域の指定はまとめて置き換えます。 |

- `'add'`、`'remove'`、`'assemble'` は複数工具に対応し、工具ごとに加工を作ります。Assemble は工具の正負に従います。
- `'intersect'` と `'union_trim'` は工具1つで実行します。Union Trim の `keep` と `remove` には面、露出面上の座標 `[x,y,z]`、領域名 `'tool.top'` などを指定します。共通部分だけを残す場合は `keep='common'` を単独で使います。
- `'remove_lump'` は工具を使いません。`remove='solid.left'` で左側の離れた立体を削除し、`fill='cavity.all'` で閉じた空洞をすべて埋められます。

次の例は工具用の円柱を作成してから、作図先を板に戻して穴を開けます。

```python
plate(80,40,10)
new_body('tool')
sketch()
circle(40,20,8)
pad(15)
use_body('b0')
boolean('remove','tool')
```

## ツリー操作

| 関数 | 動作 |
|---|---|
| `parents_children(target)` | 直接の親子関係と参照理由を表示します。 |
| `delete(targets, mode='safe')` | 削除で参照を失うときは既定で停止します。`'isolate'` は固定できる参照を独立化し、`'cascade'` は依存先も削除します。 |
| `copy_body(targets, source=None, mode='history', isolate=None, after=None, alias=None)` | Body を履歴付き、または `mode='result'` で結果のみコピーします。`after` は挿入位置の直前の Body です。コピー元の別タブを指定する場合は `source='d2'` のように指定します。 |
| `repair_body(body, mode='auto', replacements=None)` | 参照切れの Body を修復します。`replacements=[(1,'s1')]` のように問題番号と参照先を指定するか、`mode='result'` で結果のソリッドに変換します。 |
| `replace_reference(target, reference, projection=None)` | 独立化された支持面・軸・方向を再割り当てします。投影要素は `projection` に投影IDを指定します。 |

履歴コピーでは一緒に複製する Body 同士の関係を保ちます。コピー範囲外の参照は既定で、同じ Part 内ではリンクを維持し、別 Part からは独立化します。単一 Body のコピーには `alias` を付けられます。

## 既存の寸法を変更する

| 関数 | 動作 |
|---|---|
| `set_parameter(feature, length=None, angle=None, radius=None)` | 加工の長さ、角度、半径のいずれか1つを変更します。貫通ポケットの深さなど、使われていない値は変更できません。 |
| `set_dimension(sketch, dimension, value)` | 指定スケッチの駆動寸法を変更します。`dimension` はそのスケッチ内の寸法IDで、`22` または `'d22'` のように指定します。参考寸法は対象外です。 |

既存の部品で **Pad** をツリーから選び、次の1行を実行すると押し出し長さが15 mmになります。

```python
set_parameter('s1',length=15)
```

**Preview Rebuild** は元のスクリプトと変更後の引数を比較し、変更した数値だけを現在の加工履歴に反映します。手動で板厚を15 mmにした後、元の `plate(100,60,10)` を `plate(120,60,10)` に直すと、幅120 mm、板厚15 mmになります。行ごとの加工の種類、参照先、穴数や軸の区間数を変えたい場合は、新しいスクリプトとして作図します。元の出力が削除された場合、名前が同じ別要素には適用しません。

## 入力の制限

各関数は新しい行から呼び出します。括弧の中で引数を複数行に分けられます。数値、引用符で囲んだ参照名、`True`、`False`、`None`、リスト、タプル、`#` コメントを使えます。3D 作成結果への参照名を除き、計算式、変数、属性呼び出し、繰り返し、`import`、ファイル入出力、ネットワーク操作には対応していません。保存と読込は WATCAD の **File** メニューから行います。

1回の上限は UTF-8 で16,384バイト、96命令、リスト1つにつき32項目です。数値の絶対値は1,000,000以下です。エラー時は **Line** の行番号と原因を確認してコードを修正します。途中の加工だけが確定することはありません。

## 画面操作

次の一覧は **Model** が使う [画面操作の定義](../../../src/watcad/scriptactions.py) です。Python Console のコードとは別に、`propose_actions.actions` に1操作ずつ文字列で指定します。例えば、等角投影で全体を表示してから、ユーザーにフィレットの設定を引き継ぐ提案は次のようになります。

```json
["view('iso')", "view('fit')", "panel('EdgeFillet')"]
```

| 操作 | 動作・選択肢 |
|---|---|
| `activate()` | 指定した Part を前面に出します。 |
| `view(name)` | `iso`、`top`、`bottom`、`left`、`right`、`front`、`back`、`fit`、`normal`。Normal View は Sketcher 内で使います。 |
| `style(name)` | `edges`、`shading`、`soft`、`half`、`sharp`、`hidden`、`wireframe`。 |
| `pan(x, y)` | 論理ピクセル単位でビューを平行移動します。 |
| `rotate(x, y)` | 水平・垂直方向の回転角を度で指定します。 |
| `zoom(factor)` | 正の倍率を指定します。 |
| `pivot(x, y, z)` | 回転中心をグローバル座標で指定します。 |
| `select(refs=None)` | 指定順に要素を選択します。省略すると選択を解除します。 |
| `selection_mode(name)` | 選択対象を `all`、`face`、`edge`、`point` から選びます。 |
| `visibility(refs, visible)` | Body、スケッチ、基準平面、幾何要素、グループまたは `'tree'` の表示を切り替えます。計測は `edit_measure` で指定します。 |
| `sketch_tool(name, repeat=False)` | 開いている Sketcher で `select`、`line`、`profile`、`rectangle`、`circle`、`arc`、`point`、`axis`、`dimension`、`constraints`、`trim`、`numeric` を起動します。作図の連続実行は `repeat=True` で指定します。 |
| `layout(name)` | `tabs`、`windowed`、`horizontal`、`vertical`、`tile`、`minimize`、`maximize`、`restore`。 |
| `window(x, y, width, height)` | 子ウィンドウの位置とサイズを論理ピクセルで指定。幅と高さはそれぞれ100以上です。 |
| `sketch_setting(name, enabled)` | `grid`、`auto`、`show_constraints`、`show_dimensions` の設定を切り替えます。 |
| `panel(name, target=None)` | 加工、計測、プロパティなどの画面を開きます。既存要素の編集等には対象IDを指定します。 |
| `set_field(name, value)` | 開いている加工設定の `length`、`length1`、`length2`、`radius`、`angle`、`reverse`、`through_all` を仮設定します。 |
| `undo()`、`redo()` | プレビューで確認後に1回取り消す、またはやり直します。Sketcher では編集中のスケッチの履歴だけが対象です。 |
| `file(name)` | `new`、`sample`、`open`、`save`、`save_as`、`close`、`close_all`、`exit`。ファイルの選択・保存確認には標準の画面を使います。 |

`panel` の名前は次のとおりです。

- 作図・加工は `Sketch`、`Pad`、`Pocket`、`Shaft`、`Groove`、`EdgeFillet`、`Chamfer`、`Add`、`Remove`、`Assemble`、`Intersect`、`UnionTrim`、`RemoveLump`。
- 3D作図は `Point`、`Plane`、`Line`、`Circle`、`Arc`、`Spline`、`Extrude`、`Revolve`、`Fill`、`Extract`、`Projection`、`Intersection`、`Boundary`、`Join`、`Split`、`Trim`。
- 計測は `MeasureBetween`、`MeasureItem`、`MeasureInertia`。
- その他は `Properties`、`Parents`、`Edit`、`Repair`、`RebuildDetails`、`Console`。`Parents`、`Edit`、`Repair`、`RebuildDetails` は `target` が必要です。

1回の提案に含められる画面操作は32件までです。`panel`、`sketch_tool`、`file` は最後に置きます。`undo`、`redo`、保存以外のファイル操作は単独で依頼します。画面操作は部品を開き直したときには再実行されません。
