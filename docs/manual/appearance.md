[← 依存関係と削除](dependencies.md) · [操作マニュアル](../README.md) · [再編集と履歴 →](history.md)

# 色・透明度と表示スタイル

**上部の Graphic Properties** は選んだ部品内の要素に色や透明度を設定します。**下部の View Mode** は開いている全部品の面や線の見せ方を切り替えます。部品の内部を一時的に確認するときは、まず `Wireframe` や `Shading with Hidden Edges` を試してください。

## 上面だけを透かす

1. 4穴プレートを開きます。透け具合を見分けやすくするため、`View > Standard Views > Bottom` で部品を下から見て、板の下面をクリックします。上部が `Selection` になっていることを確認して `Color` から赤を選びます。
2. `Isometric` に戻し、画面下部の `Selection` を `Face` にして上面を1回クリックします。上部の設定先が **Selection** のままであることを確認します。
3. `Transparency` のスライダーまたは数値欄で **50%** にします。背景をクリックして選択を解除し、上面だけが透け、側面が元の色のままか確認します。

| 0% · 不透明 | 50% · 半透明 | 100% · 完全に透明 |
|---|---|---|
| ![上面は灰色で下面の赤は見えない](../m18/view-opacity-0.jpg) | ![上面から赤い下面が透ける](../m18/view-opacity-50.jpg) | ![上面が透明になり、穴の内壁と赤い下面が見える](../m18/view-opacity-100.jpg) |

透明度100%でも通常の面表示では面を選べます。ポインターを乗せ、輪郭が水色になったら右クリックで **Reset Property** を選びます。選びにくいときは下部を `Face` にします。

## Bodyや複数の要素にまとめて設定する

| 設定したいもの | 選び方 |
|---|---|
| Body全体 | 上部の対象を `PartBody` や `Body.2` にします。色と透明度は面・エッジ・頂点にそれぞれ引き継がれ、個別指定が優先されます。 |
| 複数のBodyやスケッチ | ツリーで ⌘ または Control ＋クリックして選び、選択中の行を右クリックします。`Color` と `Transparency` が使えます。 |
| 面・辺・頂点・スケッチ全体 | 上部を `Selection` にし、3D画面で選びます。`⌘` または `Control` ＋クリックで複数指定できます。基準平面は対象外です。 |
| スケッチの線・円・円弧・点 | Sketcher内で選択し、上部から設定します。編集中は拘束状態を示す白や緑が優先され、`Exit Sketcher` で3Dに戻ると指定した外観になります。 |

![上部でPartBody、Blue、透明度40%を指定した例。プレート全体に色が付く](../assets/screenshots/ui-blue-body.png)

図は `PartBody` の `Color` を `Blue`、`Transparency` を40%にした例です。`Color > Custom...` で任意の色も選べます。選択を変えると上部の対象が `Selection` に戻るため、次の変更前に設定先を確認します。

複数選択で値の異なる項目は `Mixed` と表示されます。その項目を変更すると同じ値をまとめて設定できます。スライダー操作は放すと確定し、1回の `Undo` で戻せます。

例えば、透明度が10%と60%のBodyを2つ選んで右クリックし、**Color > Blue** を選ぶと、両方が青になり、透明度はそれぞれの値を保ちます。続けて **Transparency > 50%** を選ぶと両方が50%になります。`Custom...` では0〜100%の任意の整数を入力できます。ここで一度 `Undo` すると青色を保ったまま透明度が10%と60%に戻ります。

## Reset Propertyの範囲

対象を右クリックして **Reset Property** を選ぶと、対象とその配下の色・透明度の個別設定をまとめて解除します。親に指定があればその値を引き継ぎます。

- 面では境界のエッジや頂点、エッジでは端点、スケッチ内の円では中心点も対象です。
- ツリーの `PartBody` ではそのBodyの面・辺・頂点、スケッチ全体と内部の線・点まで戻ります。[ブーリアン演算](boolean.md)の下に格納された工具Bodyも対象です。支持面や方向として参照しているだけのBodyは含みません。
- 部品全体を戻すには、ツリー最上段の部品名を右クリックします。複数の対象だけを戻す場合は、選択中の要素を右クリックします。
- 操作直後の `Undo` で解除前に戻せます。Sketcherでの変更は編集中のスケッチの履歴に入り、`Cancel Sketch` で破棄されます。

## View Modeの7種類を比べる

下部の <img src="../assets/icons/shading-with-edges.png" alt="Shading with Edges" width="24"> **View Mode** アイコンの左上の三角で一覧を開きます。`View > View Mode` からも選べます。先頭は最後に選んだ機能で、下の7個の並びは固定です。

![Wireframeを選択して一覧を開いた画面。最上段と固定順の最下段が同じアイコン](../assets/screenshots/ui-style-palette.png)

比較用に、4穴プレートの隣に半円と直線を滑らかにつないだ別のBodyを置いています。プレートの穴の縁と、隣のBodyの平面・曲面のつなぎ目に注目してください。

| 表示と使いどころ | 同じ形状での比較 |
|---|---|
| <img src="../assets/icons/shading-with-edges.png" alt="Shading with Edges" width="24"> **Shading with Edges**<br>面とエッジを両方表示。新規部品から始めたときの標準です。 | ![すべての見える境界を表示](../m18/view-edges.jpg) |
| <img src="../assets/icons/shading.png" alt="Shading" width="24"> **Shading**<br>面だけで曲面の変化を確認します。辺や頂点を選ぶには `Edge` または `Point` に絞ります。 | ![面だけを表示](../m18/view-shading.jpg) |
| <img src="../assets/icons/soft-edges.png" alt="Soft Edges" width="24"> **Soft Edges**<br>すべての線を細く淡く表示します。 | ![プレートの外周も薄く表示](../m18/view-soft.jpg) |
| <img src="../assets/icons/half-visible-smooth-edges.png" alt="Half Visible Smooth Edges" width="24"> **Half Visible Smooth Edges**<br>滑らかなつなぎ目と円筒の継ぎ目だけを淡く表示します。 | ![丸みと直線のつなぎ目が薄く見える](../m18/view-half.jpg) |
| <img src="../assets/icons/shading-without-smooth-edges.png" alt="Shading without Smooth Edges" width="24"> **Shading without Smooth Edges**<br>滑らかなつなぎ目と円筒の継ぎ目を省略します。鋭い穴の縁は残ります。 | ![接線境界を省いて外形を強調](../m18/view-sharp.jpg) |
| <img src="../assets/icons/shading-with-hidden-edges.png" alt="Shading with Hidden Edges" width="24"> **Shading with Hidden Edges**<br>不透明面の奥だけを破線にします。`All` は手前を優先し、`Edge`・`Point` や軸・方向の指定では奥も選べます。 | ![裏側の輪郭や穴を破線で表示](../m18/view-hidden.jpg) |
| <img src="../assets/icons/wireframe.png" alt="Wireframe" width="24"> **Wireframe**<br>裏側まで実線で表示します。`All` では面を拾いません。`Face` やスケッチの支持面指定では面を選べます。 | ![ソリッドの面を塗らず背面の辺まで実線で表示](../m18/view-wireframe.jpg) |

表示スタイルを変えても、個別の色・透明度、倍率、向き、選択、加工履歴を維持します。起動後最初に開いた部品のスタイルを採用し、以降は全部品で共有します。詳細は[複数部品の表示](windows.md)を参照してください。

[← 依存関係と削除](dependencies.md) · [操作マニュアル](../README.md) · [再編集と履歴 →](history.md)
