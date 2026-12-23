[← 回転と溝](shaft-groove.md) · [操作マニュアル](../README.md) · [円形パターン →](circular-pattern.md)

# Edge Fillet / Chamfer で角を仕上げる

右側の上から3番目が **Dress-Up Features** です。角を丸めるときは <img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="28"> **Edge Fillet**、斜めに削るときは <img src="../assets/icons/chamfer.png" alt="Chamfer" width="28"> **Chamfer** を使います。左下の三角から切り替えられます。

| Edge Fillet で R2 | Chamfer で 2 mm × 1 mm |
|---|---|
| ![板の上端と穴の入口に丸みを付けた例](../assets/screenshots/solid-fillet.jpg) | ![板の上端と穴の入口を面取りした例](../assets/screenshots/solid-chamfer.jpg) |

## 面を選ぶか、辺を選ぶか

`Help > Samples > Four-Hole Plate` で上図の元になる板を開きます。どこまで加工するかで選び方を変えます。

| 仕上げたい範囲 | 選び方 | 後から穴を追加すると |
|---|---|---|
| 上面の外周と穴の入口すべて | 上面を1回クリック | 同じ面に開けた新しい穴の縁にも追従 |
| 外周だけ | 外周の直線4本を個別に選択 | 穴の縁は対象外 |
| 特定の穴の入口だけ | 対象の円形エッジを選択 | 最初に選んだ縁を追跡 |

起動**前**は ⌘ または Ctrl を押しながら[複数選択](selection.md)します。同じエッジを面と個別の両方で指定しても1本と数えます。別Bodyの辺や点が混じると、パネルに除外件数と理由が出ます。`Target body` と対象数を確認してください。

起動**後**はクリックだけで追加、同じ要素を再クリックして解除します。リストで選んだ行を `Remove` で外し、`Clear` で全解除できます。ワイヤーフレームで面を選ぶ場合は、起動前に下部の `Selection` を `Face` にします。

## Edge Fillet で上面を R2 にする

1. 4穴プレートの上面を選択し、`Edge Fillet` を押します。`Objects to fillet` のリストは面1件、見出しは **8 edges** です。外周4本と穴の縁4本がオレンジになります。
2. `Radius` に **2 mm** を入力します。すべての対象に共通の半径を使います。別の半径を付けるときは加工を分けます。
3. `Propagation` を確認します。`Tangency` は接線方向につながる隣の辺に伝播し、`Selected Only` は指定した対象に限定します。**面を選んだ場合はどちらもその面の全周が対象**です。
4. `Preview` で実際の形状を確認し、`OK` または Enter で確定します。`Exit Preview` で対象を選び直せます。

![上面1つを選ぶと8本がオレンジになり共通のR2が表示される](../assets/screenshots/solid-radius.jpg)

ツリーの `EdgeFillet.1` をダブルクリックすると、加工直前の形状で対象や半径を変更できます。後から追加した加工も再計算されます。

## Chamfer で2方向の長さを指定する

1. 直前のフィレットを `Edit > Undo` で戻します。上面の選択が復元されたら、右側の上から3番目の三角から `Chamfer` を選びます。
2. `Mode` の初期値は `Length 1 / Angle`、**1 mm・45°** です。`Length 1` を **2 mm**、`Angle` を **30°** に変えます。
3. `Mode` を `Length 1 / Length 2` に切り替えます。直角の角なので `Length 2` は 2 × tan(30°) ≈ **1.154701 mm** になります。ここでは **1 mm** に変更します。

| 長さと角度で指定 | 2方向の長さで指定 |
|---|---|
| ![Length 1は2 mm、Angleは30度](../assets/screenshots/solid-angle.jpg) | ![Length 1は2 mm、Length 2は1 mm](../assets/screenshots/solid-lengths.jpg) |

### 基準側を確かめる

オレンジの矢印が **Length 1 を取る側**を示します。矢印の長さはクリックしやすい固定サイズです。実寸はエッジを横切る短い線とパネルの値で確認します。

![2 mmと1 mmの面取り断面。Reverseで上面側と側面側の寸法が入れ替わる](../assets/diagrams/solid-chamfer.svg)

- 面を選ぶとその面が基準側になります。指定が重なる辺は先に選んだ要素が優先です。
- 個別に入れ替えるには、対象の辺の**矢印の先端**をクリックします。`Reverse` は全体を一括反転します。
- `Angle` は断面で、基準側の面と面取り面がなす角度です。交角が異なる辺をまとめて指定した場合、モード切替時の換算には最初の辺を使います。

`Preview` で外周と穴の面取り面を確認し、`OK` で `Chamfer.1` を作ります。上面側2 mm、深さ1 mmの設定なら、元の直径6 mmの穴は入口だけ直径10 mmになります。

![Chamferのプレビューで面取り部分がオレンジになった状態](../assets/screenshots/solid-chamfer-preview.jpg)

## 既存の丸みにつなぐ

新しい4穴サンプルで、`Radius` **1 mm**、`Propagation` **Tangency** を維持し、各段階で `OK` を押します。

1. 上面全周にR1を付けます。
2. X = 100 mm の端面を選んでR1を追加します。
3. X = 0 mm、Y = 60 mm に残る縦辺を1本選び、`Preview` を押します。上端の丸みに伝播し、見出しは **2 edges** になります。
4. 確定後に板を裏返し、下面を選んでR1を追加します。角の円弧と4穴の縁を含め **10 edges** が対象です。

| 縦辺の上端に伝播 | 下面全周と交差部を処理 |
|---|---|
| ![3回目のフィレットをプレビューして接続部の丸みを確認](../assets/screenshots/solid-third-round.jpg) | ![4回目のフィレットで下面の穴の縁と角の円弧を加工](../assets/screenshots/solid-bottom-perimeter.jpg) |

**黄色の Warning** は、通常の計算で失敗した後、半径と指定対象を保って別の方法で形状を作れたことを示します。この例では、同じBody内で連続する同半径の加工について元の辺と角の対応を確認し、まとめて計算しています。途中に別の加工やスケッチがある場合は順序を変えません。各フィレットは個別に再編集でき、関連する加工を右クリックして `Rebuild Details` で説明を再表示できます。

## 赤い Error が出たら

指定条件では形状を生成できませんでした。元の部品は維持されています。次の例は、先行するR1にR1.005の丸みをつなごうとした場合です。

![赤いErrorと、半径を変える案・接線伝播を外す案を示すAvailable solutions](../assets/screenshots/solid-recovery.jpg)

`Available solutions` には実際に再計算できた案だけが出ます。例では半径を **1.005 → 0.99495 mm** にするか、`Selected Only` にして伝播先を除く **5本 → 3本** の案があります。どちらも直接指定した3本は残ります。候補を選ぶとプレビューされ、`OK` で初めて変更を確定します。設計に合わない場合は `Cancel` を押します。

- 候補がなければ、半径や面取り量を小さくする、2方向の差を減らす、対象や伝播を選び直す方法を試します。
- 滑らかな面の継ぎ目や円筒の継ぎ目には加工できません。チャンファーは平面同士の直線境界と、平面と円筒が直交する円・円弧に対応します。
- 個別指定した辺が消えたり、分割されて特定できなくなったりした場合は[親子関係](dependencies.md)を確認し、元の加工か対象を見直します。

[← 回転と溝](shaft-groove.md) · [操作マニュアル](../README.md) · [円形パターン →](circular-pattern.md)
