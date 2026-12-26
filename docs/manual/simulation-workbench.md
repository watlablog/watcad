[操作マニュアル](../README.md) · [材料と物性値](materials.md) · [メッシュの設定と品質](sim-mesh.md) · [線形静解析の自動検証と Python API](simulation.md)

# Simulation で部品を解析する

白紙から始める方は [梁の作図と曲げ解析](../tutorials/analysis-cantilever.md)、[円孔板の引張](../tutorials/analysis-kirsch.md)、[1/4 対称モデルで板幅を変える実習](../tutorials/analysis-kirsch-quarter.md) の順に進めます。

片持ち梁に 100 N を加え、変形と反力を確認します。同じ梁を使って、荷重を半分にすると変位がどう変わるかも調べます。次の作例では、4 穴プレートの 2 つの穴に荷重を分けて加えます。

**解析対象は開いている部品の PartBody です。** ブーリアン演算後の最終形状を使います。非表示の PartBody も対象です。独立した追加 Body は含めず、演算に使った工具 Body は重ねて数えません。PartBody の中で離れている立体はそれぞれに支持が必要です。

## 計算済みの作例を開く

穴の周りの応力分布を調べるには **Help > Samples > Analysis > Kirsch Plate Quarter** を開きます。**Results** の [Probe と Path](probe-path.md) で点の値と経路のグラフを確認できます。[円孔板の拘束と表面力](verification-setup.md) も参照してください。

**Help > Samples > Analysis > Cantilever Bending** を選びます。**Results** に 100 N の変位分布が表示されます。**Compare** を開き、A に `Beam · 100 N`、B に `Beam · 50 N` を選んで **Compare** を押します。**A** と **B** を切り替え、最大変位が約 0.776 mm から 0.388 mm に変わることを確認できます。

**Setup** で固定端と荷重、**Mesh** で共通の 5 mm メッシュを確認できます。ここまでは GUI だけで試せます。下の手順 1 からは、同じ梁を使って条件を一から設定します。

## 計算の準備

[初回ビルド](../../README.md#初回ビルド)の後、WATCAD を閉じてリポジトリ直下で実行します。次回は 2 行目で起動できます。

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
.venv/bin/watcad view
```

`uv run` で起動する場合も `uv run --locked --extra gui --extra sim watcad view` と両方の機能を指定します。

## 1. 片持ち梁の固定端と荷重を設定する

![長さ200 mm、幅20 mm、高さ10 mmの梁。左端面を固定し、右端面を下向きに100 Nで押す](../assets/simulation/conditions.png)

1. **Help > Samples > Parts > Cantilever Beam** を開きます。材料は SS400、長手方向は X 軸です。部品は未保存のまま使えます。
2. **Start > Simulation** を選びます。同じタブで視点を保ったまま解析用のツリーとツールに切り替わります。最初に表示される **Reference Model** で対象の部品を確認します。
3. **Insert > Static Analysis** を選びます。`Static Analysis.1` が最初の解析ケースです。ツリーで **Material** が SS400、**Mesh.1** が 5 mm であることを確認します。
4. 梁の X = 0 側にある 20 × 10 mm の端面を選び、右側の **Clamp** を押します。1 面だけが選択されていることを確認し、**OK** で完全固定します。
5. 反対の X = 200 mm 側の端面を選び、**Distributed Force** を押します。X を `0`、Y を `0`、Z を `-100` N にして **OK** を押します。矢印の向きと、固定端とは別の面に荷重があることを確かめます。重力は追加しません。

下の画面では X 軸が左下を向いています。右上の緑の記号が固定端、左下のオレンジの矢印が荷重です。

![Simulation の条件設定画面。片持ち梁の支持面と荷重の向きを確認する](../assets/simulation/workbench-setup.png)

Part Design で選択した PartBody の面は Simulation に引き継がれます。面はツールを押してからでも選べます。**Support** が **Selected faces** のとき、面をクリックすると追加され、もう一度クリックすると外れます。ツールが見つからないときは右側の **Restraints** または **Loads** のアイコンの角を押して展開します。[パレットの使い方](interface.md)

## 2. 計算して結果を読む

1. 右側の **Compute** を押し、`Static Analysis.1` にチェックを付けます。先に分割状態を調べたいときは **Mesh Only** を選び、表示された要素が薄い部分や穴の周囲にも入っているか確認します。
2. **Compute > Mesh and Run** でメッシュ生成から求解まで実行します。上部の進捗バーで処理中のケース、計算の段階、経過時間を確認します。計算中も回転・パン・ズームができます。条件の編集とタブの切替は完了まで待ちます。**Stop** を押すと残りの計算を中止し、完了したケースと前回成功した結果を保持します。
3. **Results** で `Uz [mm]` を選びます。固定端（X = 0）ではほぼ 0、自由端（X = 200 mm）に近づくほど下向きの変位が大きくなります。
4. **Reaction force [N]** も確認します。色は反力の大きさです。鉛直方向の釣り合いは反力の Z 成分の合計が約 +100 N となることで確認できます。ケースを右クリックすると **Calculation Details** を開けます。

![片持ち梁の計算結果。凡例と変形倍率を確認する](../assets/simulation/workbench-results.png)

3D ビュー右上の **Setup**、**Mesh**、**Results** を押すと、視点を保ったまま条件、要素の分割、計算結果を切り替えられます。座標軸は切替ボタンの左隣です。小さな画面では、設定欄をスクロールするか、右上の **−** で折りたたみます。

| 表示・設定 | 読み方 |
|---|---|
| Displacement、Ux、Uy、Uz | 変位の大きさと、グローバル XYZ の各成分を mm で示します。下向きの変位の符号は Uz で確認します |
| Von Mises、Stress Components | ミーゼス応力や応力成分を MPa で示します。各四面体の重心値を使うため、要素の境界で色が変わることがあります |
| Deformation scale | `Auto` は見やすい倍率、`1×` は実寸、`0` は変形前の位置です。倍率を変えても計算値は変わりません |
| Show Undeformed Shape | 計算時の PartBody を薄いグレーの面と輪郭で重ねます。**Transparency** で透明度を調整します（初期値 75%） |
| Mesh（チェックボックス） | 変形後の図に要素の辺を描きます。元の形状も重ねているときは、変形前後の両方がメッシュ表示になります |
| Show Setup | 拘束や荷重の記号を表示します。Results では記号の位置が変形に追従し、矢印は計算時の向きを保ちます |
| Labels | 記号を残したまま、条件名と数値だけを表示・非表示にします |

上の画面では **Displacement** の最大値が 0.776224 mm、変形の表示倍率が 20.74 倍です。梁のたわみの理論値（約 0.7805 mm）との比較には自由端面の **Uz の面積平均** を使います。5 mm メッシュの[自動検証の実測例](simulation.md#5-梁理論との比較)では −0.775664 mm です。

### 拘束や荷重がかかる場所を確かめる

最初は **Setup** に記号と文字、**Mesh** に記号と適用範囲が表示されます。**Results** で荷重を確認するときは **Show Setup** をオンにします。ツリーの条件を 1 回クリックすると、その図のまま対象が強調されます。条件を編集するときはダブルクリックします。

| Mesh での見え方 | 対象 |
|---|---|
| 緑の点 | **Clamp** と **Displacement** が拘束する節点。四面体の各辺の中間節点も含みます |
| オレンジの三角形 | **Distributed Force** が作用する面。入力した力は選択面全体での合計です |
| 赤い三角形 | **Pressure** が作用する面。矢印は押す方向を示します |
| 紫の表示と矢印 | **Gravity** が作用する部品全体 |

| 固定端を手前に回転 | 荷重端を手前に回転 |
|---|---|
| ![固定端にある緑の節点と記号](../assets/simulation/workbench-mesh-support.png) | ![荷重面の三角形と力の向き](../assets/simulation/workbench-mesh-force.png) |
| 同梱の梁では固定端の 95 節点が拘束されています。 | 端面の 33 枚の三角形に合計 100 N が分布します。 |

**Results** に表示される条件は、表示中のケースを計算した時点のものです。部品の形状が変わった場合や参照ファイルが見つからない場合、**Show Undeformed Shape** は計算時のメッシュ外表面を使い、その旨を設定欄に表示します。

### 断面を見る

1. **Help > Samples > Analysis > Cantilever Bending** を開き、右上の **Setup** を押します。
2. 画面下の <img src="../assets/icons/section-view.png" width="25" alt="Section View"> **Section View** を押すと、梁の中央（X = 100 mm）を通る YZ 断面が現れます。ベージュの部分が材料です。穴や空洞は開いたままです。切り口には荷重や拘束を設定できません。
3. **Mesh** に切り替えます。四面体の重心を基準に、表示する側にある要素を丸ごと残します。階段状に露出する内部の三角形で分割状態を確認します。新しく見えた内部の面に荷重は加わりません。

| Setup の切り口 | Mesh で見た内部の要素 |
|---|---|
| ![中央を切った梁の材料部分](../assets/simulation/workbench-section-setup.png) | ![重心で要素を選んだ階段状の切り口](../assets/simulation/workbench-section-mesh.png) |

4. **Results** で **ZX** を押し、梁の長手方向に沿って切ります。**Von Mises [MPa]** を選び、**Mesh** にチェックを入れると、断面の応力と要素境界を重ねて読めます。図では **Show Undeformed Shape** をオフにしています。

![ZX 断面に表示した梁内部のミーゼス応力と要素境界](../assets/simulation/workbench-section-results.png)

**XY / YZ / ZX** で軸に沿った中央断面に切り替えます。平面を基準にするには **Face** を押して部品の平らな面を選びます。オレンジの矢印、スライダー、**Offset**（mm）で位置を調整し、水色か緑の円弧をドラッグして傾けます。**Reverse** は残す側を反転し、**Reset** は最初の YZ 断面に戻します。

変位や反力は節点の表示値を切り口で補間し、応力は元の四面体の重心値で色分けします。最小値・最大値と凡例はモデル全体の値です。変形倍率や A/B を切り替えても、断面の位置と角度は空間に固定されます。

断面は一時的な表示です。アイコンをもう一度押すか、パネルの **×** または **Esc** で終了します。部品の形状は変わらず、保存して開き直すと断面はオフになります。

## 3. 荷重を変えて A/B で比較する

1. ツリーの `Static Analysis.1` を右クリックし、**Duplicate** を選びます。新しいケースに条件がコピーされます。使用中のケースには下線が付きます。別のケースを編集するにはその名前をダブルクリックします。
2. `Static Analysis.2` の **Loads** 配下にある分布力をダブルクリックし、Z 成分を `-50` N に変えます。
3. **Compute** で 2 番目のケースを選んで **Mesh and Run** を押します。同じ形状とメッシュ設定なら生成済みのメッシュを再利用します。複数のケースを続けて計算する場合は対象をチェックします。**ALL** で全件を選べます。あるケースで計算が失敗しても、次のケースの計算は続きます。
4. 両ケースが **Up to date** になったら **Compare** を開き、A に `Static Analysis.1`、B に `Static Analysis.2` を指定します。**A** と **B** を切り替えると、同じ視点・色の範囲・変形倍率で結果を比べられます。

![同じ梁の荷重を100 Nと50 Nに変えたときの変位と応力を比較する画面](../assets/simulation/workbench-compare.png)

この作例では荷重を半分にすると、変位の最大値は 0.77622 mm から 0.38811 mm、ミーゼス応力の最大値は 48.532 MPa から 24.266 MPa に下がりました。右端の **B − A** 列が差分です。

材料による違いを調べるには、元のケースをもう一度複製し、**Material** で **Use Part material** を外して A5052 を選びます。Part の材料と質量計測は変わりません。両ケースの荷重は同じにして比較します。

## 4. 4 穴プレートの円筒面をまとめて選ぶ

**Help > Samples > Parts > Four-Hole Plate** を開き、**Start > Simulation**、**Insert > Static Analysis** の順に選びます。ケースの **Material** で SS400 を選び、**Mesh.1 > Global > Element Size** を `6` mm にします。

| 作る Face Group | 選ぶ面 | 使う条件 |
|---|---|---|
| `Supports` | X = 10 mm 側の穴 2 つの内周面 | Clamp |
| `LoadedHoles` | X = 90 mm 側の穴 2 つの内周面 | Distributed Force、XYZ = (0, 0, −100) N |

1. 右側の **Face Group** を押し、名前を `Supports` にします。板を斜めに回転し、穴の内壁を 2 面選んで **OK** で確定します。反対側も同じ手順で `LoadedHoles` を作ります。
2. **Clamp** を開き、**Support** で `Supports` を指定します。次に **Distributed Force** で `LoadedHoles` を指定し、表の荷重を入力します。
3. **Compute > Mesh and Run** で計算します。分布力は選択面全体に与える**合計値**です。等面積の 2 穴にはそれぞれ −50 N が加わります。[検証コマンド](simulation.md#1-サンプルを計算する)ではこの荷重配分と反力も調べます。

**Face Groups はケース間で共有されます。** 共有グループの面を変更すると、それを使う各ケースの対象が変わります。異なる支持位置を比較したいときは、別名のグループを作るか、ケースの条件で **Selected faces** を使います。

### ほかの条件と単位

- **Displacement** は指定した成分だけ変位を拘束します。例えば X にチェックを付けて `0` mm とすると X 方向を固定し、チェックのない Y、Z は自由です。
- **Pressure** は面に垂直な圧力を MPa で指定します。正の値は材料の中に向かって押す方向です。穴の内壁では半径方向の外側に作用します。
- **Gravity** は部品全体への重力加速度を m/s² で指定します。質量にはケースで使う材料の密度が反映されます。

ベクトルの成分はグローバル XYZ 順です。拘束や荷重を右クリックして **Hide** を選ぶと、記号を隠して計算条件は維持できます。

## 5. 保存する、開き直す、条件を交換する

- **File > Save**（Mac では ⌘S）で部品と解析をまとめて保存します。`.watPart` には部品の加工履歴と材料、`.watSim` には部品へのリンク、ケースごとの条件、メッシュ、直近の成功結果が入ります。**Save As…** は部品と解析の独立したコピーを作ります。
- 初回に部品と解析を同じフォルダへ保存するときは、[File > Save Management…](files.md#save-all-と-save-management) で解析の行だけに **Save As…** を指定できます。未保存の部品は **Save auto** となり、現在の部品名で保存されます。
- 作業を再開するには **File > Open…** で `.watSim` を開くか、WATCAD にドロップします。`.watPart` だけを開いたときは部品設計から始まります。ファイルを移動するときは、相対位置を保って両方を移します。
- 同じ部品に対する別の `.watSim` を開くと、同じタブで解析を切り替えます。今の解析に変更があるときは **Save** で保存して切替、**Discard** で変更を破棄して切替、**Cancel** で今の解析を続けられます。
- **Missing Part** のときも、保存した結果や **Mesh Only** のメッシュを確認できます。再計算には **Reference Model** を右クリックして **Relink…** を選び、移動先にある元の部品を指定します。同じ名前でも部品 ID が違うファイルには自動で接続しません。

| Simulation の Tools メニュー | 使い方 |
|---|---|
| Import Study JSON… | [Python API やコマンド](simulation.md)で同じ部品に作った条件を、追加のケースとして読み込みます |
| Export Study JSON… | 選択したケースの設定を `sim solve` や `sim.StaticStudy.load` に渡します。対応する部品も保存してください |
| Export Results… | 成功した計算の結果をフォルダに書き出します。HTML レポートを開くか、`watcad sim view` にそのフォルダを渡します |
| Verification | [片持ち梁と円孔板で静解析を検証](verification.md)します。編集中の Study は変更しません |

## 6. 形状を編集した後に確認すること

**Start > Part Design** で寸法を変更し、**Start > Simulation** に戻ります。面の参照には加工履歴を使います。面番号が変わっても元の面が一意に見つかれば、同じ拘束と荷重を使えます。加工前と同じ位置に新しい穴を開け直した場合や、溝で支持面が 2 つに分かれた場合は、対象を確認し直してください。

| ケースの状態 | 次の操作 |
|---|---|
| Empty PartBody | Part Design で PartBody にソリッドを復元します。保存済みの解析結果は引き続き確認できます |
| Needs material / Needs restraints | 解析用の材料を選ぶ、または支持条件を追加します |
| Needs selection | 対象が見つからない条件やグループをダブルクリックし、対象面を選び直します |
| Ready / Meshed | 条件を確認し、**Compute > Mesh and Run** を選びます |
| Up to date | 現在の条件で得られた結果を表示できます |
| Out of date | 表示中の結果は変更前のものです。再計算します |
| Error | **Calculation Details** を確認します。失敗や停止の前に成功した結果があれば残ります |

**Last successful run** が表示されたら、結果は最後に成功した計算のものです。現在の荷重や形状で計算されたかを **Calculation Details** で確認してください。**Compare** には現在の部品と条件に一致するケースだけが表示されます。

この解析は等方性・線形弾性・微小変形を仮定します。接触、塑性、大変形、座屈、組立の解析は対象外です。拘束不足のときは、離れた立体も含めて各立体の移動と回転が止まるか確認します。応力を評価する際はメッシュを変えて結果を比べ、固定端など局所的な応力集中に注意してください。[計算できない場合](simulation.md#計算できない場合)
