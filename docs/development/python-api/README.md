# WATCAD Python API v1

[操作マニュアル](../../README.md) · [開発者向け資料](../README.md) · [関数定義](../../../src/watcad/cadscript_api.py)

**Tools → Python Console** から、WATCAD の作図関数をローカルで使えます。ログインは不要です。チャットの **Model** も同じ関数で形状を提案します。入力欄の **API Reference** で引数を確認できます。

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

- 1回に作図・編集する対象は1つの Body です。既存 Part を選んだときは作図先 Body を確認してください。
- 長さは mm、角度は度、座標は右手系です。スケッチ上の `x`、`y` はその面の H、V 軸に沿います。`'XY'` は X、Y、`'YZ'` は Y、Z、`'ZX'` は Z、X の順です。
- `'top'` は Body の最高点を含み +Z を向く平面です。一意に決まらなければ、目的の面を選んで `'s1'` を使います。
- `'s1'`、`'s2'` は選択順です。参照するスケッチは `'k1'`、加工は `'f2'`、Body は `'b0'` のように内部IDを指定できます。`Pad.1` の「1」は内部IDを表しません。既存要素を手動で指定するときはツリーで選んで `'s1'` を使えます。

## 部品と穴

| 関数 | 動作 |
|---|---|
| `plate(width, height, thickness)` | 空の Body に矩形の板を作成。XY 平面の左下隅が原点です。 |
| `corner_holes(d=6, offset=10, support='top', body=None)` | 矩形の平面に等径の貫通穴4個を配置。`offset` は隣接する各辺から穴中心までの距離です。`body` を指定する場合は作図先と同じIDを使います。 |
| `hole_pattern(centers, d=6, support='top', depth=None)` | 支持面上の中心座標のリストに等径穴を配置。既定は貫通。止まり穴では正の深さを与え、底が材料内に残るようにします。 |
| `stepped_shaft(sections)` | 空の Body に +X 方向の段付きシャフトを作成。各組を **直径、軸方向長さ** の順に入力します。1〜12区間で、隣り合う同径の区間は入力時に1つにまとめてください。 |
| `bracket(width, height, depth, thickness)` | 空の Body に XY 平面の L 字断面を作り +Z に押し出します。X=0 と Y=0 側の脚は同じ板厚です。 |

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

## スケッチと寸法

| 関数 | 動作 |
|---|---|
| `sketch(support='XY')` | 基準平面、`'top'` または選択平面でスケッチを開始します。 |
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

スケッチ内の図形は作成順に `'e1'`、`'e2'` と指定します。始点は `'e1.start'`、終点は `'e1.end'`、中心は `'e1.center'`、原点は `'O'`、軸は `'H'`、`'V'` です。選択した3Dの辺や点を `'s1'` で投影参照できます。円の中心を投影するときは `'s1.center'` を使います。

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
| `pad(length, reverse=False, sketch=None)` | スケッチを法線方向に押し出します。 |
| `pocket(depth=None, reverse=False, sketch=None)` | 材料を切削します。既定は **Through All** です。 |
| `shaft(angle=360, axis='V', reverse=False, sketch=None)` | 指定軸の周りに回転して材料を追加します。 |
| `groove(angle=360, axis='V', reverse=False, sketch=None)` | 指定軸の周りに回転して材料を削ります。 |
| `fillet(radius, targets=('s1',), tangent=True)` | 指定した辺・面に一定半径の丸みを付けます。 |
| `chamfer(length, angle=45, targets=('s1',), tangent=True, reverse=False)` | 長さと角度で面取りします。`reverse=True` で基準側を反転します。 |

押し出しや回転には閉じた輪郭が必要です。作成中のスケッチを使うか、`sketch='s1'` で選択したスケッチを指定してください。`reverse=True` で方向を反転します。回転軸にはスケッチの `'H'`、`'V'`、またはグローバルの `'X'`、`'Y'`、`'Z'` を使えます。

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

各関数は新しい行から呼び出します。括弧の中で引数を複数行に分けられます。数値、引用符で囲んだ参照名、`True`、`False`、`None`、リスト、タプル、`#` コメントを使えます。計算式、変数、属性呼び出し、繰り返し、`import`、ファイル入出力、ネットワーク操作には対応していません。保存と読込は WATCAD の **File** メニューから行います。

1回の上限は UTF-8 で16,384バイト、96命令、リスト1つにつき32項目です。数値の絶対値は1,000,000以下です。エラー時は **Line** の行番号と原因を確認してコードを修正します。途中の加工だけが確定することはありません。
