[← トリムと削除](trim.md) · [操作マニュアル](../README.md) · [回転と溝 →](shaft-groove.md)

# Pad / Pocket で押し出す・削る

板の厚さを決めるときは **Pad**、穴やくぼみを作るときは **Pocket** を使います。どちらも、閉じた輪郭を指定した方向に動かした範囲が加工範囲です。

| 右側の Sketch-Based Features | 必要なもの | 初期方向 |
|---|---|---|
| <img src="../assets/icons/pad.png" alt="Pad" width="28"> **Pad** | 閉じたスケッチ | スケッチの法線と同じ向きに材料を追加 |
| <img src="../assets/icons/pocket.png" alt="Pocket" width="28"> **Pocket** | 閉じたスケッチと削るソリッド | 法線と反対向きに材料を除去 |

## まっすぐ押し出す

1. `File > New Part` で部品を作り、`XY plane` と <img src="../assets/icons/sketch.png" alt="Sketch" width="24"> `Sketch` を選びます。先に `Sketch` を押しても構いません。
2. <img src="../assets/icons/rectangle.png" alt="Rectangle" width="24"> `Rectangle` で 100 × 60 mm の矩形を描き、`Exit Sketcher` で戻ります。寸法を指定する詳しい手順は[4穴プレートの作例](tutorial.md)にあります。
3. スケッチが選択された状態で `Pad` を押します。右側の上から2番目が別の工具なら、左下の三角で開き、左から2番目の `Pad` を選びます。
4. `Profile` の `Target body` が `PartBody`、`Selection` が `Sketch.1` であることを確認します。`First Limit` の `Length` に **10 mm** を指定します。
5. オレンジの矢印が進む向きです。逆向きなら矢印の先端か `Reverse Direction` を押します。`Preview` で板ができることを確認し、`OK` で確定します。

<img src="../assets/tutorials/four-hole-plate/pad-length.png" width="320" alt="Pad の First Limit を Length、長さを10 mmに設定">

点線が押し出し先を示し、`Preview` で加工後の形状が表示されます。押し出し方向と視線が重なるときは[視点を回して](navigation.md)確認できます。

## 終端と加工する側を決める

スケッチから矢印に沿う側が **First Limit**、反対側が **Second Limit** です。**Type** をそれぞれ選びます。

| Type | 終端の決まり方 | 使用できる加工 |
|---|---|---|
| **Length** | スケッチから加工方向に測った長さ | Pad、Pocket |
| **To Plane** | 指定した平面との交点まで。終端が傾いていれば斜めに仕上がる | Pad、Pocket |
| **Through All** | 指定した側の材料をすべて貫通 | すでに材料がある正の Body の Pocket |

**More >>** を押すと右側に **Second Limit** と、両側で共有する **Direction** が現れます。反対側は初期状態でオフです。**Enable Second Limit** にチェックを入れるか、右側の終端タイプ・長さ・平面を変更すると有効になります。方向を変えただけではオンになりません。**Reverse Direction** で両側の向きが同時に反転します。

**Enable Second Limit** のチェックを外すと反対側は加工しません。同じ画面を開いている間はチェックを入れ直すと値が戻ります。オフのまま **OK** で確定すると反対側の値も平面への参照も残りません。**<< Less** は設定欄を閉じるだけです。

### 練習　片側を指定平面まで、反対側を 4 mm 伸ばす

1. **File → New Part** を選びます。`XY plane` を選択して [Plane](geometry.md) を開始し、**Offset from plane** で +Z 側に `12` mm の `Plane.1` を作ります。
2. `PartBody` に下線がなければ右クリックして **Define In Work Object** を選びます。**元の XY plane** に 20 × 10 mm の矩形を描き、**Exit Sketcher → Pad** と進みます。
3. **First Limit → Type → To Plane** を選び、ツリーで `Plane.1` をクリックします。平面は **Plane** 欄の一覧や 3D 画面からも指定できます。
4. **More >>** を押し、右側の **Length** を `4` にします。自動で **Enable Second Limit** がオンになることを確認します。

![左に Plane.1 までの To Plane、右に反対側 4 mm の Length を設定した Pad](../assets/tutorials/four-hole-plate/pad-two-limits.png)

5. **Preview → OK** で確定します。**Edit → Properties** で Z の範囲が −4 ～ 12 mm、体積が 20 × 10 × 16 = **3,200 mm³** と確認できます。
6. `Plane.1` をダブルクリックし **Offset** を `16` に変更します。反対側は −4 のまま、全体の厚さが 20 mm になり、体積は **4,000 mm³** になります。

**平面の選び方**　基準平面、ShapeSet の平面、加工より前に作った平坦な面を使えます。他の Body の面でも、元の平面を延長して輪郭全体を止めます。片側加工で反対側の平面を選ぶと、その場で向きが変わります。両側を使う場合や、参照先を後から動かした場合は自動反転しません。エラーに表示された **First Limit** または **Second Limit** の平面と矢印を確認します。輪郭に触れる面、輪郭を横切る面、加工方向と平行な面は使えません。

### 練習　中央のスケッチから両側に穴を開ける

1. 上の板の **XY plane** に新しいスケッチを作ります。板の中央付近に円を描き、[4 穴プレートの手順](tutorial.md#5-円の直径と位置を決める)で直径を `4`、中心の横位置を `10`、縦位置を `5` mm にします。
2. **Exit Sketcher → Pocket** で **First Limit** を **Through All** にします。まず片側だけが開くことを **Preview** で確認します。
3. **More >>** から **Second Limit → Type → Through All** を選びます。再度 **Preview** で両側に開口があることを確認し、**OK** を押します。ツリーには `Pocket.1` が 1 件だけ追加されます。

**確認**　板厚が 20 mm、穴の半径が 2 mm なので、取り除いた体積は π × 2² × 20 ≈ 251.327 mm³ です。**Edit → Properties** の **Volume** は約 **3,748.673 mm³** になります。約 **3,949.735 mm³** なら、スケッチから下の 4 mm だけに穴が開いています。`Pocket.1` をダブルクリックし、**Enable Second Limit** を確認します。

## 止まり穴と貫通穴を比べる

新しい穴を作るには板の上面に円を描き、`Exit Sketcher` → `Pocket` と進みます。複数の円を1枚のスケッチに描くと、同じ深さでまとめて加工できます。

設定の違いは `Help > Samples > Four-Hole Plate` ですぐに試せます。1 個の穴や突起を円周上に繰り返す手順は [Circular Pattern](circular-pattern.md) を参照してください。

1. ツリーの `Pocket.1` をダブルクリックします。輪郭の `Selection` は4個の円を含む `Sketch.2` です。
2. **First Limit → Type** に **Length** を選び、長さを **4 mm** にします。`Preview` を押し、板を裏返します。厚さ10 mmの板には底が6 mm残ります。
3. **Type** を **Through All** に変更して再び `Preview` を押します。裏面に4つの開口が現れます。グレーになった `Length` の値は使われず、後で板を厚くしても貫通します。
4. 残したい設定で `OK` を押します。比較だけなら `Cancel` で元に戻ります。

| 4 mmの止まり穴を裏から見る | Through All を裏から見る |
|---|---|
| ![裏面は平らなまま](../assets/screenshots/solid-depth.jpg) | ![裏面に穴が4つ見える](../assets/screenshots/solid-through.jpg) |

上図は従来の画面で見た加工結果です。現在は **Type** から終端を選びます。図では方向を `Z Axis` に指定しています。このプレートの上面では、標準の `Normal to profile` でも同じ結果になります。

## 押し出す方向を選ぶ

`More >>` で `Direction` を開き、`Normal to profile` をオフにします。`Reference` が青くなったら、次のいずれかで方向を決めます。

- **メニューから指定**　欄を右クリックするか右端の矢印を押し、`X Axis`、`Y Axis`、`Z Axis`、基準平面の法線などを選びます。`Sketch Lines` には非表示のスケッチの直線や補助線もあります。
- **3Dで指定**　欄を左クリックするか `Select in 3D` を選び、部品原点の軸、スケッチ線、直線エッジ、基準平面、平面状の面をクリックします。面は法線方向を使います。右上のXYZは視点を示す目印です。
- **選び直す**　`Clear Selection` で参照を外します。選択待ちでの Esc は方向指定を終え、もう一度押すと加工を取り消します。

![Pocketの方向選択中。加工直前の板と部品原点に選択できるZ軸が現れる](../assets/screenshots/solid-direction.jpg)

候補は水色、確定した参照はオレンジです。上図でX・Y軸はスケッチと平行なので選べません。輪郭が移動しても厚さが生じないためです。直線エッジは隣り合う2枚の平面から一意に決まるものを選びます。

### 斜めに15 mm押し出す

`Length` は**選んだ方向に沿った距離**です。高さを12 mm、横方向のずれを9 mmにする例を試します。

1. 新規部品の `ZX plane` に、スケッチ上の座標 **(−4, −3)** から **(16, 12)** までの直線を作ります。線を選択し、`Standard / Construction` で補助線にして `Exit Sketcher` で戻ります。
2. `XY plane` に別のスケッチを作り、原点から幅24 mm、高さ16 mmの矩形を描きます。この矩形を含む `Sketch.2` を選んで `Pad` を開始します。
3. 前述の `Direction` で `Sketch Lines` から `Sketch.1` の補助線を選びます。長さを **15 mm** にし、+X、+Z 側へ進む向きを確認します。
4. `Preview` → `OK` で確定します。`Edit > Properties` の `Volume` は 24 × 16 × 12 = **4,608 mm³** です。

| 補助線を方向に指定 | 斜めに押し出した形状 |
|---|---|
| ![進む向きに沿った15 mmの矢印](../assets/screenshots/solid-oblique.jpg) | ![上面はX方向に9 mm移動し高さは12 mm](../assets/screenshots/solid-oblique-result.jpg) |

## 確定できないとき

- `Selection` が空なら、その欄を押して3Dの輪郭かツリーのスケッチを選びます。起動時に候補が複数ある場合もこの操作が必要です。輪郭は[作図先のBody](bodies.md)から1つ選びます。
- 開いた端点、自己交差、重なる線、互いに接する輪郭がないか[スケッチ](sketcher.md)を調べます。補助線は加工輪郭から除外されます。
- 同じBodyの中で `Pad` により離れた立体を追加したり、`Pocket` で板を分割したりできます。削り残しが不要な場合は [Remove Lump](boolean.md) を使います。
- 空の追加Bodyで `Pocket` から始めると [Assemble 用の負のBody](boolean.md) になります。`Through All` は正のBodyにある材料を削る場合に使えます。

[← トリムと削除](trim.md) · [操作マニュアル](../README.md) · [回転と溝 →](shaft-groove.md)
