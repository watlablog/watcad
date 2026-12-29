[← 断面・投影・曲線と面の加工](shape-operations.md) · [操作マニュアル](../README.md) · [ファイルの操作](files.md)

# Assembly Design で部品を組み立てる

**1 枚のプレートに同じボルトを 4 本取り付けます。** 開いている Part や Product のツリー最上段をコピーし、別の Product に貼り付けると、部品や組立をそのまま配置できます。個々の配置を「インスタンス」と呼びます。

- [初めての組立 ｜ Bolted Plate](../tutorials/product-bolted-plate.md)　サンプルの 2 部品を開くところから画像で案内します。
- [保存済みファイルから挿入する](../tutorials/product-bolted-plate.md#保存済みファイルから挿入する)　手元のファイルを選ぶには `Insert > Existing Component…` を使います。

![4 穴プレートと簡易ボルトの組立画面](images/assembly.png)

**完成例を開く**　`Help > Samples` の **Products** から **Bolted Plate** を選ぶと、組立を編集できるコピーが開きます。[冷却ファンの組立](samples.md)でも拘束を試せます。

ファイルから開く場合は、[作例フォルダ](../assets/parts/assembly) の [Assembly.watProduct](../assets/parts/assembly/Assembly.watProduct)、[Plate.watPart](../assets/parts/assembly/Plate.watPart)、[Bolt.watPart](../assets/parts/assembly/Bolt.watPart) を同じフォルダに置き、`File > Open…` で **Assembly.watProduct** を開きます。クローンした場合はそのまま開けます。編集を試すときはフォルダごと複製してください。

## プレートを固定する

1. `Help > Samples` の **Parts** から **Four-Hole Plate** と **Simple Bolt** を順に開きます。ファイルから始める場合は `File > Open…` で **Plate.watPart** と **Bolt.watPart** を開きます。
2. `File > New Product` を選びます。ツリーには **Product** が 1 行だけあります。
3. 板のタブでツリー最上段の **Plate** をクリックして **⌘C** を押します。組立タブに戻り、**Product** を選んで **⌘V** を押します。`Plate (Plate.1)` の括弧の中が、この組立でのインスタンス名です。`PartBody` を選んでコピーすると [Body のコピー](body-copy.md) になります。
4. **Plate.1** を選び、右側の <img src="../assets/icons/assembly-fix.png" alt="" width="24"> **Fix** を押します。先に Fix を押してからツリーの行か 3D 画面の部品をクリックしても指定できます。`Constraints` の下に `Fix.1` が入ります。
5. 画面下部の <img src="../assets/icons/assembly-update.png" alt="" width="24"> **Update** を押します。以降、プレートを基準にしてボルトを動かせます。

**拘束の定義と配置の計算は別の操作です。** 拘束を作ると Update の矢印が黄色になります。複数の拘束を続けて設定してから、まとめて Update できます。

## ボルトの軸と座面を合わせる

1. ボルトのタブでツリー最上段の **Bolt** をクリックして **⌘C** を押します。組立タブに戻り、**Product** を選んで **⌘V** を 1 回押します。
2. **Bolt.1** を選び、右側の <img src="../assets/icons/assembly-manipulation.png" alt="" width="24"> **Manipulation** を開きます。`Motion` で `Rotate about X` を選んで **180°** 回転し、軸を下に向けます。同じパネルで `Translate X` を **−18 mm**、次に `Translate Z` を **24 mm** にして `OK` を押します。板と離すと、軸の側面と頭の裏面を選びやすくなります。
3. <img src="../assets/icons/assembly-coincidence.png" alt="" width="24"> **Coincidence** を開きます。プレートの穴の**内側の円筒面**とボルトの**細い軸の円筒面**を選び、`OK`。2 つの中心軸を一致させます。まだ Update を押さずに次に進みます。
4. <img src="../assets/icons/assembly-contact.png" alt="" width="24"> **Contact** を開きます。プレートの**上面**と、ボルトの**頭の裏のドーナツ状の平面**を選び、`OK`。選びづらいときはビューを回転し、下部の選択モードを `Face` にします。
5. **Update** を押します。ボルトの軸が穴に入り、頭がプレートの上面に着きます。ボルトを右クリックし、`Properties` の `Degrees of freedom` を確認します。**1** はボルトが自分の軸の周りに回れる状態です。
6. 残る 3 本は、**Product** を選んで **⌘V** を押すたびに 1 本ずつ追加できます。追加したボルトごとに別の穴で手順 2〜5 を繰り返します。`File > Save` で[部品と組立を保存](../tutorials/product-bolted-plate.md#保存して開き直す)します。

軸回りの向きまで決めるには、ツリーでプレートとボルトを展開し、**Angle** で両方の `YZ plane` を選びます。例えば **30°** にして `OK`、`Update` の順に押すと、残る自由度は **0** になります。

## 拘束を選ぶ

拘束は右側のツールバーから開始します。先に対象を選んでおくこともできます。複数選択は **⌘＋クリック** です。Fix の左下の三角を開くと Fix Together に切り替えられます。

**1件だけ作るときはクリック、同じ拘束を続けて作るときはダブルクリック**します。下表の6種類で使えます。連続入力中はアイコンに濃い枠が付き、画面下部に `Repeat` と表示されます。

1. 例えば **Coincidence** をダブルクリックし、穴の内壁とボルトの軸を選んで **OK** を押します。
2. 同じ画面で **Element 1** と **Element 2** が空になるので、次の穴とボルトを選びます。向きや数値などの設定は引き継がれます。選び直すには **Clear** を押します。
3. 最後の組を **OK** で確定したら、同じアイコンをもう一度押すか、**Esc**、**Cancel**、画面の **×** で終了します。未確定の組だけが取り消されます。
4. **Update** で配置をまとめて計算します。更新前なら **Undo** で最後に確定した拘束から1件ずつ戻せます。

**Fix** は対象を選んだ時点で確定します。先に部品を1つ選んでダブルクリックすると、その部品を固定して次の選択を待ちます。**Fix Together** は一覧のアイコンをダブルクリックします。実行中の代表アイコンは **Fix Together**、終了後は **Fix** です。ツリーから既存の拘束を開いたときは、その1件だけを編集します。

| ツール | 使う場面と指定方法 |
|---|---|
| <img src="../assets/icons/assembly-fix.png" alt="" width="26"> **Fix** | 部品または子 Product の位置と姿勢を親 Product の中で固定します。最上段の Product は座標の基準です。 |
| <img src="../assets/icons/assembly-fix-together.png" alt="" width="26"> **Fix Together** | 2 つ以上の部品の相対位置を保ちます。グループ全体の位置も決めたい場合は、うち 1 つに Fix を付けます。 |
| <img src="../assets/icons/assembly-coincidence.png" alt="" width="26"> **Coincidence** | 軸同士、点同士、平面同士を合わせたり、点を線や平面に置いたりします。円周を選んだら `Axis` で軸、`Center` で中心点を指定できます。 |
| <img src="../assets/icons/assembly-contact.png" alt="" width="26"> **Contact** | 端面と端面を当てたり、円筒と平面を接触させたりします。対応する組は平面同士、平面と円筒面・球面、円筒面同士、球面同士です。円筒面同士・球面同士では `External` と `Internal` で外接・内接を選べます。 |
| <img src="../assets/icons/assembly-offset.png" alt="" width="26"> **Offset** | 2 平面の間隔や 2 軸の距離などを mm で指定します。平面が基準のときは負の値も使えます。 |
| <img src="../assets/icons/assembly-angle.png" alt="" width="26"> **Angle** | 軸や直線、平面を選び、角度を 0〜180° で指定します。`Parallel` と `Perpendicular` で平行・垂直も指定できます。 |

- **対象が選びにくいとき**は 3D 画面を右クリックし、`Other Selection…` で候補を選びます。基準平面や [ShapeSet の要素](geometry.md) は部品の行を展開して選べます。Contact では面積を持つ実際の面を選びます。
- **向きが逆のとき**は拘束をダブルクリックし、`Orientation` の `Same` または `Opposite`、角度の場合は `Sector` も確認します。修正後に `Update` を押します。
- **一時的に無効にする**には、拘束を右クリックし `Deactivate`、再度使うには `Activate` を選んで `Update` します。`Hide / Show` や Space は記号の表示だけを切り替えます。
- **拘束記号をまとめて切り替える**には、ツリーの `Constraints` を右クリックして `Hide / Show` を選ぶか、選択して Space を押します。その階層の記号が切り替わり、拘束の有効状態と配置は維持されます。
- **動きを確認する**には `Manipulation` でドラッグするか、移動量や回転角を入力します。`With respect to constraints` がオンの間は、前回の Update で適用した拘束が効きます。自由に動かした場合も、再び Update すると有効な拘束に従って配置を計算します。

## 子 Product と編集する階層

| 目的 | 操作 |
|---|---|
| 開いている組立を別の組立に配置する | コピー元のツリー最上段で **⌘C**。貼り付け先の Product を選んで **⌘V**。元の組立を参照する子 Product として配置されます。 |
| 組立の中に階層を作る | 親を選択し `Insert > New Product`。同じファイル内に子 Product ができます。`Rename…` で名前を付けます。 |
| 保存済みの部品や組立を使う | `Insert > Existing Component…` で `.watPart` や `.watProduct` を指定します。別ファイルの組立は親からは一体として動きます。 |
| 子 Product の中で拘束を作る | 内部の子 Product をダブルクリック、または右クリックして `Define In Work Object`。青い下線の付いた行が作業対象です。上の階層へ戻るときは親をダブルクリックします。 |
| 並び順や親を変える | ツリーで対象をドラッグします。行間に落とすと並べ替え、内部 Product の行の中央ならその中へ、余白なら最上位へ移動します。 |
| 参照先の形状や組立を編集する | ファイルを参照している行をダブルクリックするか、`Open in New Window` を選びます。部品の編集から戻るには組立のタブか `Start > Assembly Design` を使います。 |

**行の選択と作業対象を区別します。** 例えば子 Product の中に 2 個の部品がある場合、親から見ると子 Product 全体が 1 つの剛体です。その 2 個の間に拘束を付けるには、子 Product を作業対象にします。外部の子 Product はそのファイルを開いて編集します。

階層を移すときは、空間内の位置と姿勢を保ちます。移動先で同じ部品同士の関係を維持できる拘束は一緒に移ります。無効になる拘束があるときは `Move Components` の一覧を確認し、`Yes` で続行するか `Cancel` で戻ります。部品を Delete しても元ファイルは残ります。

## 保存と更新

- **保存**　`.watProduct` には構成、部品への相対パスと識別情報、位置・姿勢、表示状態、拘束と更新待ちの内容を保存します。参照元に未保存の部品や変更があると `Save Referenced Documents` が表示されます。`Save` で参照元から順に保存します。**保存だけでは Update は実行されません。**
- **別名保存と共有**　組立を別名保存すると、新しい組立も同じ部品ファイルを参照します。部品を別名保存した場合、既存の組立は引き続き元のファイルを参照します。組立を渡すときは、参照先も含めて相対的なフォルダ構成を保ってください。
- **寸法を変更したら**　例えばプレートの板厚を 10 mm から 15 mm に変更し、保存して組立に戻ります。`Update` を押すと 4 本のボルトの座面も 5 mm 移動します。別ファイルの子 Product があるときは、下位から順に開いて更新・保存してください。
- **参照が見つからないとき**　赤い「！」の行で理由を確認します。ファイルの移動や改名は `Relink…` で同じ文書 ID の移動先を指定します。元の面や辺が失われた場合は、拘束をダブルクリックして対象を選び直します。
- **更新できないとき**　矛盾する拘束がある場合、更新前の配置が残ります。赤い行の対象や向き、固定しすぎていないかを見直します。黄色い警告では、重複した拘束や、計算上は接しても実際の面の範囲が重ならない箇所を確認します。

Contact は平面、円筒面、球面を延長して接触位置を計算します。実際の面の範囲が重なっているかは表示用の三角形メッシュから推定するため、境界付近では警告に誤差が生じることがあります。

現在の Assembly Design は剛体の配置と拘束を扱います。部品表の出力、干渉検査、内部が動くサブアセンブリ、AI による組立操作には対応していません。

[← 断面・投影・曲線と面の加工](shape-operations.md) · [操作マニュアル](../README.md) · [ファイルの操作](files.md)
