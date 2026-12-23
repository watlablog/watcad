[← 円形パターン](circular-pattern.md) · [操作マニュアル](../README.md) · [ブーリアン演算 →](boolean.md)

# Body を追加して作図先を切り替える

1つの部品内で、プレートとその上のブロックを別々に作る例です。**下線が付いたBody** が新しいスケッチや加工の作成先です。選択中の項目とは独立しており、画面下の `Work object` でも確認できます。

![プレートはPartBody、上のブロックは下線付きのBody.2。選択したブロックだけがオレンジ](../assets/screenshots/solid-bodies.jpg)

各Bodyにはスケッチや複数のソリッドを格納できます。空のままでも構いません。上図のように互いに接していても個別に扱えます。

その Body で使う点、平面、曲線、サーフェスを整理するには、`PartBody` や追加した Body を右クリックして [New ShapeSet](geometry.md#shapeset-で整理する) を選びます。

ShapeSet での作図後は、親の Body を右クリックして **Define In Work Object** を選ぶと、下線が Body に戻ります。ShapeSet に入る直前と同じ Body も選べます。作図先の切り替えだけでは Undo の履歴は増えません。

## ツリーの並び順

`PartBody` は常に 3 つの基準平面のすぐ下に固定されます。その下では、部品直下の Body と ShapeSet を並べ替えられます。[複数選択](selection.md)してまとめて移動することもできます。

- **行の上端・下端に横線が出たら**、離すとその位置に入ります。
- **行全体が強調されたら**、離すと ShapeSet がその Body や ShapeSet の中に入ります。Body を別の Body の中にドラッグで入れることはできません。

移動は 1 回の `Undo` で取り消せます。`Redo` でやり直せます。並び順は `.watPart` に保存され、加工の計算順序は変わりません。

## 別のBodyにブロックを作る

1. `Help > Samples > Four-Hole Plate` を開き、**Insert > Body** を選びます。ツリーに空の <img src="../assets/icons/body.png" alt="Body" width="24"> `Body.2` が追加され、自動で作図先になります。
2. `PartBody` のプレート上面を選んで `Sketch` を開始します。上面はスケッチの位置を決める支持面です。新しい `Sketch.3` は作図先の `Body.2` に入ります。
3. `Rectangle` の始点を **(28, 15)**、対角点を **(64, 42)** mm にします。数値で指定する場合は始点を N で入力し、右上へ動かして再び N で幅 **36**、高さ **27** と入力します。
4. `Exit Sketcher` → <img src="../assets/icons/pad.png" alt="Pad" width="24"> `Pad` の順に進みます。**Target body が Body.2** であることを確認し、`Length` に **18 mm** を入力します。`Preview` で上に伸びることを確認し、`OK` を押します。

![Target bodyはBody.2、入力はSketch.3。PartBodyの上面から18 mm押し出す](../assets/screenshots/solid-target.jpg)

### Bodyごとに体積と位置を調べる

ツリーで `Body.2` を右クリックし、`Properties` を開きます。`Edit > Properties` から開くこともできます。`Body` 欄を切り替えると、個別の測定値を比較できます。

![Part Propertiesの計測欄。Body.2の体積、重心、外接範囲と検証結果](../assets/screenshots/solid-metrics.jpg)

| 項目 | PartBody の板 | Body.2 のブロック |
|---|---|---|
| Volume (mm³) | 約58,869.027 | 36 × 27 × 18 = 17,496 |
| Centroid (mm) | (50, 30, 5) | (46, 28.5, 19) |
| Bounds (mm) | (0, 0, 0) から (100, 60, 10) | (28, 15, 10) から (64, 42, 28) |

`Validation` が `Valid connected solid` なら連結したソリッドです。離れた立体が複数あるときは `Valid solids` になります。`Solids` は立体の数、`Closed cavities` は閉じた空洞の数です。空のBodyやスケッチだけのBodyでは `No solid` と表示されます。

### 支持面への追従を確認する

`Body.2` が作図先のまま、`PartBody` の `Pad.1` をダブルクリックし、板厚を **10 → 15 mm** に変えます。ブロックの底面は Z = 15 mm、上面は Z = 33 mm になります。ブロック自体の高さは18 mmのままです。

この操作で再編集するのは `PartBody` の板です。次の新規作図先は引き続き `Body.2` です。

## 作図先と表示を切り替える

| したいこと | 操作 |
|---|---|
| 板に穴を追加する | `PartBody` を右クリックして **Define In Work Object** を選び、下線を確認してから作図する |
| ブロックの下を確認する | `Body.2` をツリーで選び Space、または右クリックの `Hide` を使う |
| 再表示する | 再び Space、または `Show` を選ぶ。非表示のBodyを作図先にしたり編集を始めたりしても再表示される |
| 複数のBodyの表示をそろえる | [ツリーで複数選択](selection.md)し、選択中の行を右クリックして `Hide` または `Show` を選ぶ。作図先は変わらない |
| 見た目を分ける | Bodyを選び、[色と透明度](appearance.md)を変更する |

Bodyを非表示にすると配下のスケッチや ShapeSet も画面から消えます。個別の表示設定は保持されます。[ブーリアン演算](boolean.md)の工具Bodyを表示するには、そのBodyを作図先にします。

## 他のBodyを参照するとき

- 輪郭の `Profile` は加工するBodyのスケッチから選びます。他のBodyの平面状の面は支持面や押し出し方向に、直線エッジやスケッチ線は方向や回転軸に使えます。
- すべてのBodyを通じた**履歴順**で計算します。板を参照してブロックを作り、その後にブロックを参照する新しい加工を板に追加できます。以前の `Pad.1` を開いて、後から作ったブロックを参照することはできません。
- `Pocket` の `Through All` は対象のBodyだけを削ります。重なった別のBodyは残ります。別のBodyを工具として使う場合は [Boolean Operations](boolean.md) を選びます。工具側に追加した加工は、その工具を使う演算の直前に入ります。

作図先や参照の関係が分からなくなったら、[Parents/Children](dependencies.md) で加工ごとの親と子をたどれます。

[← 円形パターン](circular-pattern.md) · [操作マニュアル](../README.md) · [ブーリアン演算 →](boolean.md)
