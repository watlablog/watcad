[← Bodyのコピー](body-copy.md) · [操作マニュアル](../README.md) · [色と表示スタイル →](appearance.md)

# Parents/Children で参照を調べて削除する

**他の要素に問題が起きない削除は、その場で確定します。** 中身のあるBodyも同じです。削除する前に参照先を知りたい場合は、ツリーの項目を右クリックして `Parents/Children...` を選びます。

## どの加工につながっているか

[別のBodyにブロックを追加した例](bodies.md)で `Pad.1` を調べると次のようになります。

![左は入力元Sketch.1、中央は選んだPad.1、右はSketch.2とPocket.1、Body.2のSketch.3](../assets/screenshots/solid-parents.jpg)

**左の Parents → 中央の要素 → 右の Children** の順に読みます。項目をクリックすると該当する形状やツリー行が強調され、ダブルクリックするとその項目を中央にしてさらにたどれます。`Close` または Esc で閉じます。

| 表示 | 読み方 |
|---|---|
| `Profile` | 加工に使った輪郭。上図の板の輪郭は `Sketch.1` |
| `Support` | スケッチの支持面。板の上面を `Sketch.2` と別Bodyの `Sketch.3` が参照 |
| `Body order` | 同じBody内の加工順。`Pad.1` の次は `Pocket.1`。削除時に後続すべてを消す必要があるとは限らない |
| `Direction` / `Axis` | 押し出し方向や回転軸に使う要素 |
| `External` | [スケッチに投影した3D要素](constraints.md)の参照 |
| `Fillet` / `Chamfer` | 指定した面や、指定した辺の両側の面を作った加工 |
| `Tool body` / `Tool result` | [ブーリアン演算](boolean.md)に使うBodyと、演算に渡す形状を作る最後の加工 |
| `Member` | Bodyに含まれるスケッチや加工 |

## ツリーから削除する

1. ツリーでスケッチ、加工、または追加したBodyを**直接**選択します。⌘＋クリックで個別追加・解除し、Shift＋クリックで範囲を選べます。
2. Delete または Backspace を押します。右クリックの `Delete`、`Edit > Delete` も使えます。
3. 残りの要素が成立すれば削除完了です。参照が失われるか残りの形状を作れない場合は、下記の `Dependency errors` を確認します。

部品の最上位、基準平面、`PartBody` は保護されています。3D画面で面や辺を選んで連動表示された行も削除できません。スケッチ内の線や円を消す場合は[トリムと削除](trim.md)を参照してください。

### 例1　穴を消して円を残す

`Help > Samples > Four-Hole Plate` で **Pocket.1** を削除します。板が穴のない状態に戻り、元の `Sketch.2` の円が白く再表示されます。この円は次の加工にも使えます。

![Pocket.1を削除。板の上に元の円が白く残り、Sketch.2はPartBodyの直下に移った](../assets/screenshots/solid-pocket-kept.jpg)

加工だけを削除したときは入力スケッチが残ります。最後の使用先がなくなると再表示されます。次の例に進む前に `Edit > Undo` で4穴に戻してください。

### 例2　板の押し出しを消して2枚のスケッチを残す

元の4穴サンプルで **Pad.1** を削除すると、`Sketch.2` は支持面を、`Pocket.1` は切削する板を失います。この段階では `Delete` が無効です。

![Dependency errorsに支持面と切削対象の2件が表示された状態](../assets/screenshots/solid-delete.jpg)

1. `Dependency errors` から **Sketch.2** の行を選び、**Isolate reference** を押します。現在の位置と向きで支持面を固定し、板への追従を止めます。
2. **Pocket.1** の行で **Delete dependent element** を押します。切削する材料がないため、この加工も削除対象に加えます。
3. 上部が **2 to delete / 1 to isolate** になり、`Sketch.1` が `Keep`、`Sketch.2` が `Isolate` であることを確認します。

![Pad.1とPocket.1を削除し、Sketch.2を切り離す設定でDeleteが有効になった状態](../assets/screenshots/solid-isolate.jpg)

青い `Delete` を押すか Enter で確定します。選び直すには `Reset choices`、部品を変更せずに閉じるには `Cancel` または Esc を使います。

![Z=0に矩形、Z=10に4個の円が残り、Sketch.2の名前に◇が付く](../assets/screenshots/solid-isolate-result.jpg)

支持面や方向・軸を切り離すと、部品座標で固定した要素に **◇** が付きます。外部投影も最後の有効な形状を保持できる場合は切り離せます。加工輪郭、切削するソリッド、フィレットや面取りに必要な境界は切り離せません。

固定した参照の行から [Replace Reference...](body-copy.md#固定した参照を付け替える) で新しい参照元を指定できます。貼り付けたBodyの赤い「！」を解消する手順は [Repair References...](body-copy.md#赤いマークの付いたbodyを直す) を参照してください。

## Body全体を消す場合

`Add.1` など演算だけを削除すると、その下の工具Bodyが独立したBodyに戻ります。追加したBodyごと削除すると、中のスケッチや加工に加えて、配下の工具Bodyも削除対象です。別のBodyが参照を失う場合は同じ画面で解決します。作図先を削除した場合は `PartBody` が作図先になります。

複数選択、切り離し、依存先の削除を含め、**1回の Undo** で削除前へ戻せます。再計算に失敗した場合は元の部品が維持され、原因を確認して選び直せます。

[← Bodyのコピー](body-copy.md) · [操作マニュアル](../README.md) · [色と表示スタイル →](appearance.md)
