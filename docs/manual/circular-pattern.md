[← フィレットと面取り](fillet-chamfer.md) · [操作マニュアル](../README.md) · [複数の Body →](bodies.md)

# Circular Pattern で羽根や穴を円周上に並べる

右側の <img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="28"> **Circular Pattern** で、1つの `Pad` または `Pocket` を軸のまわりに繰り返します。**Instances は元の加工を含む総数**です。羽根を7枚にするには、1枚だけ作って `7` を指定します。

## 羽根車で試す

1. `Help > Samples` の **Parts** から **Impeller** を開きます。
2. ツリーで `CircularPattern.1` をダブルクリックします。元の羽根を作った `Pad.2` が **Object**、部品の中心を通る `Z Axis` が **Reference axis** です。
3. **Parameters** を `Complete Crown` にしたまま、**Instances** を `7` から `5` に変えます。角度間隔が約51.43°から72°に変わり、点線の輪郭が動きます。
4. **Preview** で実際のソリッドを確認します。**Exit Preview** で選び直しに戻れます。**OK** または Enter で確定し、**Cancel** または Esc で変更を取り消します。

![7枚の設定で、元の羽根とコピー先の輪郭を表示](../assets/screenshots/circular-pattern-guides.jpg)

上図は変更前の7枚の設定です。黄色の一点鎖線が回転軸、オレンジの点が配置位置です。個数や輪郭の点が多い場合、輪郭の表示を省略します。

![5枚に変更したPreview。元の羽根は緑のまま、追加した4枚の羽根をオレンジで表示](../assets/screenshots/circular-pattern-preview.jpg)

## 角度の決め方

| Parameters | 4個を配置する例 | 元の加工からの角度 |
|---|---|---|
| Complete Crown | 360°を4等分 | 0°、90°、180°、270° |
| Instances & Angular Spacing | Angular spacing を 30° に設定 | 0°、30°、60°、90° |
| Instances & Total Angle | Total angle を 180° に設定 | 0°、60°、120°、180° |

**Reverse direction** で並べる向きを反転できます。個数は2〜360個です。間隔や全体角度を指定するときは、最初から最後までの角度が0°より大きく360°未満になるようにします。全周に均等に置く場合は `Complete Crown` を使います。

## 新しく穴を4個並べる

1. `XY plane` の原点を中心に直径60 mmの円を描き、`Pad` で厚さ5 mmの円板を作ります。
2. 上面の中心から12 mm離れた位置に直径4 mmの円を1つ描き、`Pocket` の `Through All` で貫通させます。
3. ツリーでこの `Pocket` を選び、**Circular Pattern** を押します。先にコマンドを起動したときは、`Object` で同じ作図先 Body にある加工を選びます。
4. `Reference axis` の矢印から **Z Axis** を選びます。3Dで円板の外周や円筒面をクリックしても中心軸を指定できます。穴の縁を選ぶと、その穴の中心が軸になります。
5. `Complete Crown`、`Instances = 4` に設定し、`Preview` で穴が90°ごとに並ぶことを確認してから `OK` を押します。

軸には X・Y・Z 軸、直線エッジ、円や円弧の中心軸、円筒面の軸、スケッチや ShapeSet の直線・円・円弧を使えます。面と辺を選び分けたいときは、画面下の選択モードを `Face` または `Edge` に切り替えます。

元の穴径を変えるときは、`Pocket` の下のスケッチを編集します。すべての穴に変更が反映されます。配置の変更は `CircularPattern.1` を開き直して行います。再計算でエラーが出た場合は、元の部品が保たれます。軸・個数・角度や、各穴が円板にかかるかを確認してください。

[← フィレットと面取り](fillet-chamfer.md) · [操作マニュアル](../README.md) · [複数の Body →](bodies.md)
