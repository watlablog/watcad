[← 色と表示スタイル](appearance.md) · [操作マニュアル](../README.md) · [計測と結果の保存 →](measure.md)

# ツリーから再編集して Undo / Redo で戻す

**加工履歴**には「どの輪郭を、どれだけ押し出したか」が残ります。完成後もツリーからその指定を変更できます。操作を直前の状態へ戻すには **Undo**、戻した操作をやり直すには **Redo** を使います。

## 何を開けばよいか

ツリーの項目をダブルクリックするか、右クリックで `Edit` を選びます。加工に使ったスケッチは、加工名の左の三角を開くと現れます。

| 変えたいこと | 開く項目 | 修正箇所 |
|---|---|---|
| 板の縦横、穴の中心・直径 | <img src="../assets/icons/sketch.png" alt="Sketch" width="24"> `Sketch.1` や `Sketch.2` | [寸法](dimensions.md)の値をダブルクリック。赤い括弧寸法は読取専用 |
| 板の厚さ、穴の深さ | <img src="../assets/icons/pad.png" alt="Pad" width="24"> `Pad.1`、<img src="../assets/icons/pocket.png" alt="Pocket" width="24"> `Pocket.1` | [Length / To Plane / Through All と両側の設定](pad-pocket.md#終端と加工する側を決める) |
| 軸の向き、溝を切る範囲 | <img src="../assets/icons/shaft.png" alt="Shaft" width="24"> `Shaft.1`、<img src="../assets/icons/groove.png" alt="Groove" width="24"> `Groove.1` | [Axis / Angle](shaft-groove.md) |
| 丸みの半径、面取りの基準側 | <img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="24"> `EdgeFillet.1`、<img src="../assets/icons/chamfer.png" alt="Chamfer" width="24"> `Chamfer.1` | [Radius / Reverse](fillet-chamfer.md) と対象の辺・面 |

表示中のスケッチは下部の `Selection` が `All` なら3D上でダブルクリックしても開けます。非表示のものはツリーから開きます。

[As Result](body-copy.md#履歴と結果を選ぶ) で貼った `Solid.1` をダブルクリックすると、立体の `Properties` が開きます。貼り付け後に追加した加工は、ツリーから再編集できます。

## 板を厚くしても穴が貫通することを確かめる

1. `Help > Samples > Four-Hole Plate` を開きます。ツリーの `PartBody` に `Pad.1` と `Pocket.1` が並んでいます。
2. `Pad.1` をダブルクリックし、`Length` を **10 → 12 mm** に変更します。まず矢印と点線で変更後の範囲が示されます。
3. `Preview` を押します。`Preview active` が表示され、`Pad.1` でできた面がオレンジになります。上面に追従する `Sketch.2` と、`Through All` の `Pocket.1` も再計算されます。

| 値を入力した直後 | Preview で後続の加工も再計算 |
|---|---|
| ![12 mmの矢印と変更後の上面を示す点線](../assets/screenshots/solid-edit.jpg) | ![板が厚くなり、板の面はオレンジ、4つの穴の内面は元の色](../assets/screenshots/solid-edit-preview.jpg) |

4. この段階ではまだ履歴は変わりません。`Cancel` で元の厚さに戻せます。今回は `OK` を押して12 mmで確定します。
5. `Edit > Properties` を開き、`PartBody` の `Volume` が約 **70,642.832 mm³**、`Centroid` が **(50, 30, 6) mm** であることを確認します。

加工を開き直して方向や回転軸の参照を選択すると、一時的にその加工直前の形状が表示されます。後続の加工で隠れた辺を指定するためです。もとの面や辺を一意に特定できず再計算が失敗した場合は、最後に確定した部品が残ります。エラーに表示された加工の入力を [Parents/Children](dependencies.md) で調べてください。

形状を計算している間も視点を動かせます。加工を取り消すと、進行中だった計算の結果が後から届いても部品には反映されません。

## 取り消しの範囲

| どこで操作するか | 結果 |
|---|---|
| 3Dで `Edit > Undo`（⌘Z） | 直前の確定を戻す。上の例では板厚が10 mmに戻り、穴も追従 |
| 続けて `Edit > Redo`（⇧⌘Z） | 再び12 mmになる。Undo後に別の編集を確定すると以前のRedoは使えなくなる |
| Sketcher内で Undo / Redo | 編集中のスケッチの操作だけを戻す・やり直す |
| `Cancel Sketch` | 今回のスケッチ編集全体を破棄する |
| `Exit Sketcher` で確定後、3Dで Undo | 今回のスケッチ編集全体とそれによる再計算をまとめて戻す |
| ツリーの複数削除後に Undo | その削除、依存先の削除、参照の切り離しをまとめて戻す |
| Bodyの貼り付け後に Undo | 1回の貼り付けで増えたBodyをまとめて戻す。後で行った参照の修復は別の1回として戻せる |

開いている部品ごとに Undo / Redo が独立しています。保存しても、その部品を開いている間は Undo できます。保存した後に Undo して保存時の内容と異なる状態になると、タブに `*` が付きます。

**ファイルを閉じて再び開くと、Undo / Redo は空から始まります。** 加工履歴と変更記録は [.watPart](files.md) に保存されているため、以前作ったスケッチや加工はツリーから再編集できます。

[← 色と表示スタイル](appearance.md) · [操作マニュアル](../README.md) · [計測と結果の保存 →](measure.md)
