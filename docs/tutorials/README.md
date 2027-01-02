← [使い方](../README.md)　｜　[WATCAD トップ](../../README.md)

# WATCAD チュートリアル

**Help → Samples** の作例を、部品、組立、解析、Python の技術計算、Markdown のレポート、便利機能の順に紹介します。公開版 0.1.0 の 16 作例に、開発版では機構解析の 2 作例（**S04・S05**）とカメラ経路を設定した 4 作例（**V01**）が加わります。

- [WATCAD の導入](../../README.md#インストール)
- [目的から選ぶ](#目的から選ぶ) · [片持ち梁で設計の流れを学ぶ](#片持ち梁で設計の流れを学ぶ) · [組立の運動を比べる](#組立の運動を比べる) · [作例を画像から選ぶ](#サンプルから選ぶ)

[![冷却ファンの完成形。クリックで必要な4部品の作成と組立へ](../assets/screenshots/cooling-fan.jpg)](product-cooling-fan.md)

## 目的から選ぶ

| やってみたいこと | 進む順番 | 完成の目安 |
|---|---|---|
| 初めての作図 | [P01 プレート](../manual/tutorial.md) | 100 × 60 × 10 mm の板に直径 6 mm の穴が 4 つ |
| 部品を組み合わせる | [A01 Bolted Plate](product-bolted-plate.md) で同梱の 2 部品を開く | 同じボルトを 4 か所に配置できる |
| 梁の曲がり方を予想する | [P03 梁](part-cantilever-beam.md) → [S01 曲げ解析](analysis-cantilever.md) | 荷重を半分にしたときのたわみを計算し、式と比べられる |
| 動く冷却ファンを作る | [P06 ブラケット](part-fan-bracket.md) → [P07 フレーム](part-fan-frame.md) → [P08 羽根車](part-impeller.md) → [P09 ねじ](part-socket-screw.md) → [A02 組立](product-cooling-fan.md) | 羽根車だけを回せる |
| 穴の縁の応力を調べる | [P04 全板](part-kirsch-plate.md) → [S02 引張](analysis-kirsch.md) → [P05 1/4 板](part-kirsch-quarter.md) → [S03 対称条件と板幅の比較](analysis-kirsch-quarter.md) | 穴のどこに力が集中するかを読み、板幅の影響を説明できる |
| 組立の動きを計算する（開発版） | [S04 斜め軸ファン](simulation-inclined-fan.md) → [S05 スライダークランク](simulation-slider-crank.md) | 回転数から羽根上の点の速さやピストンの移動量を求められる |
| 設計や解析を動画にする（開発版） | [V01 カメラワーク](camera-work.md) | 同梱の部品や計算済みの機構を撮影し、同じ構図で再び書き出せる |

## 片持ち梁で設計の流れを学ぶ

**100 N で先端のたわみを 0.5 mm 以下に抑えるには、梁の高さをどう決めるか。** これを練習用の設計条件にします。作図から始めるなら [P03 片持ち梁](part-cantilever-beam.md) で高さ 10 mm の梁を作って保存します。

| 進む章 | ここから始めるときに Help → Samples で開くもの | この章で追加するもの |
|---|---|---|
| [S01　Simulation](analysis-cantilever.md) | Parts → Cantilever Beam | 100 N と 50 N の静解析、先端の Probe.1、中心線の Path.1 |
| [PY01　Python Scripts](python-cantilever.md) | Simulation → Cantilever Bending | 先端変位を読むコード、理論曲線と解析値のグラフ、数値表 |
| [MD01　Markdown](cantilever-report.md) | Python Scripts → Beam Deflection Comparison | 数式、解析図、Python の結果、高さ 10 mm を見送る理由と改善案 |

**完成品を読むには**、**Markdown → Cantilever Beam Report** を開き、ツリーの同名の文書をダブルクリックします。3 段階とも高さは 10 mm です。最後に別名保存したコピーで高さを 20 mm に変え、再計算して採否を記録します。

## 組立の運動を比べる

**回転数を半分にすると、動く距離や加速度はどう変わるでしょうか。** [開発版を起動](../development/build.md#cadワークベンチを開く)し、**Help → Samples → Simulation** から好きな方を開きます。どちらも組立と計算結果が入っています。

| 作例 | 結果を再生する | 回転数を変えて再計算する | 組立から自分で設定する |
|---|---|---|---|
| S04 Inclined Fan | [羽根上の点を追う](simulation-inclined-fan.md) | [−120 rpm と −60 rpm](simulation-inclined-fan.md#回転数を半分にする) | [斜めの回転軸と評価点](simulation-inclined-fan.md#組立から機構を作る) |
| S05 Slider Crank | [ピストンの折り返しを見る](simulation-slider-crank.md) | [60 rpm と 30 rpm](simulation-slider-crank.md#回転を遅くして同じ位置で比べる) | [回転と直動をつなぐ](simulation-slider-crank.md#組立から機構を作る) |

途中から再開するときは、比較した結果を見るなら保存先の `.watSim`、ジョイントを一から設定するなら同じフォルダの `.watProduct` を開きます。

## サンプルから選ぶ

**Help > Samples** と同じ順に並んでいます。画像または名前をクリックすると作り方が開きます。P・A・S・PY・MD・V の番号はこのガイド内での目印です。

### Parts ｜ 部品を作る

| [P06 Fan Bracket](part-fan-bracket.md) | [P07 Fan Frame](part-fan-frame.md) | [P08 Impeller](part-impeller.md) |
|---|---|---|
| [![長穴のあるL字ブラケット](../../src/watcad/assets/samples/fan/Fan%20Bracket.png)](part-fan-bracket.md) | [![軸と支持腕を持つフレーム](../../src/watcad/assets/samples/fan/Fan%20Frame.png)](part-fan-frame.md) | [![ハブと傾いた7枚の羽根](../../src/watcad/assets/samples/fan/Impeller.png)](part-impeller.md) |
| 長穴・リブ | 角枠・支持腕・軸 | 傾斜平面・円形パターン |
| **[P09 Socket Screw](part-socket-screw.md)** | **[P01 Four-Hole Plate](../manual/tutorial.md)** | **[P02 Simple Bolt](part-simple-bolt.md)** |
| [![六角穴付きねじ](../../src/watcad/assets/samples/fan/Socket%20Screw.png)](part-socket-screw.md) | [![4穴プレート](../../src/watcad/assets/samples/basics/Plate.png)](../manual/tutorial.md) | [![簡易ボルト](../../src/watcad/assets/samples/basics/Bolt.png)](part-simple-bolt.md) |
| 六角形をくり抜く | 板を押し出して穴を開ける | 軸と頭を同心に描く |
| **[P03 Cantilever Beam](part-cantilever-beam.md)** | **[P04 Kirsch Plate](part-kirsch-plate.md)** | **[P05 Kirsch Plate Quarter](part-kirsch-quarter.md)** |
| [![長さ200 mmの片持ち梁](../../src/watcad/assets/samples/basics/Cantilever%20Beam.png)](part-cantilever-beam.md) | [![中心に丸穴のある板](../../src/watcad/assets/samples/basics/KirschPlate.png)](part-kirsch-plate.md) | [![丸穴を中心に切り出した1/4板](../../src/watcad/assets/samples/basics/KirschPlateQuarter.png)](part-kirsch-quarter.md) |
| 基準寸法・SS400 | 板厚中央の原点・貫通穴 | 対称面・隅の円弧 |

### Products ｜ 部品を組み立てる

| [A02 Cooling Fan Unit](product-cooling-fan.md) | [A01 Bolted Plate](product-bolted-plate.md) |
|---|---|
| [![冷却ファンとブラケット](../../src/watcad/assets/samples/fan/Cooling%20Fan%20Unit.png)](product-cooling-fan.md) | [![プレートと4本のボルト](../../src/watcad/assets/samples/basics/Assembly.png)](product-bolted-plate.md) |
| 4 種類・7 配置。回転の自由度を残す | 2 種類・5 配置。固定、軸合わせ、接触 |

### Simulation ｜ 部品の変形と組立の運動を調べる

| [S01 Cantilever Bending](analysis-cantilever.md) | [S02 Kirsch Plate](analysis-kirsch.md) | [S03 Kirsch Plate Quarter](analysis-kirsch-quarter.md) |
|---|---|---|
| [![片持ち梁の変形](../../src/watcad/assets/samples/basics/Cantilever%20Bending.png)](analysis-cantilever.md) | [![全板を引っ張ったときの分布](../../src/watcad/assets/samples/basics/Kirsch%20Tension.png)](analysis-kirsch.md) | [![対称条件を使った1/4板の分布](../../src/watcad/assets/samples/basics/Kirsch%20Tension%20Quarter.png)](analysis-kirsch-quarter.md) |
| 荷重・長さ・高さとたわみ | 一様引張と円周方向応力 | 板幅と応力集中係数 |

**組立の運動学（[開発版](../development/build.md)）**　どちらも計算済みの結果を再生してから、同じ組立にジョイントと駆動条件を自分で設定します。

| [S04 Inclined Fan](simulation-inclined-fan.md) | [S05 Slider Crank](simulation-slider-crank.md) |
|---|---|
| [![斜めの軸で回転する羽根車](../../src/watcad/assets/samples/fan/Inclined%20Fan.png)](simulation-inclined-fan.md) | [![クランクとピストンをつなぐ連接棒](../../src/watcad/assets/samples/motion/Slider%20Crank.png)](simulation-slider-crank.md) |
| 局所軸・回転数・評価点の速度と加速度 | 回転と直動・死点・ストローク |

### Python Scripts ｜ 計算をモデルに残す

<a href="python-cantilever.md"><img alt="梁理論と 2 ケースのたわみ曲線" width="400" src="../../src/watcad/assets/samples/basics/Beam%20Deflection%20Comparison.png"></a>

- [PY01 Beam Deflection Comparison](python-cantilever.md)　先端の 1 点を 4 行で読み、同じスクリプトで中心線上の 101 点を比較します。

### Markdown ｜ 判断の根拠を残す

<a href="cantilever-report.md"><img alt="片持ち梁のレポートに埋め込んだ変位分布と比較表" width="400" src="../../src/watcad/assets/samples/basics/Cantilever%20Beam%20Report.png"></a>

- [MD01 Cantilever Beam Report](cantilever-report.md)　計算済みの値と図を引用し、設計変更前後の判断を HTML で共有します。

### Utilities ｜ その他便利機能

[V01 カメラワーク（開発版）](camera-work.md)　**Help → Samples → Utilities** の完成例を開くと、ツリーの **Camera Paths** に経路が並びます。経路をダブルクリックして **Preview** を押すと、動画を書き出す前に動きを確認できます。

| [Fan Overview](camera-work.md#2組立の周囲をカメラで回る) | [Fan Camera Paths](camera-work.md#3ファンを回す) |
|---|---|
| [![組立全体を見せてから周回する](../../src/watcad/assets/samples/fan/Fan%20Overview.png)](camera-work.md#2組立の周囲をカメラで回る) | [![斜め軸ファンの回転を2種類の速さで比べる](../../src/watcad/assets/samples/fan/Fan%20Camera%20Paths.png)](camera-work.md#3ファンを回す) |
| [Crank Camera Path](camera-work.md#4ピストンの往復を撮る) | [Beam Camera Paths](camera-work.md#5梁のたわみを拡大する) |
| [![クランクの回転とピストンの往復](../../src/watcad/assets/samples/motion/Crank%20Camera%20Path.png)](camera-work.md#4ピストンの往復を撮る) | [![片持ち梁の条件・メッシュ・たわみ](../../src/watcad/assets/samples/basics/Beam%20Camera%20Paths.png)](camera-work.md#5梁のたわみを拡大する) |

## 寸法を変えて結果を比べる

比較用の部品は自分の作業フォルダに保存します。

- [梁の長さと高さを変える](analysis-cantilever.md#長さと高さを変える)
- [円孔板の幅を変える](analysis-kirsch-quarter.md#板幅を変える実習)
- [板幅ごとのグラフと数値表を見る](analysis-kirsch-quarter.md#無限板の理論値と比べる)

## 進め方

1. [導入と起動](../installation.md) を済ませます。静解析・Python Scripts・Markdown も標準で使えます。S04・S05・V01 には [機構解析と録画を含む開発版](../development/build.md) を使います。
2. 作例ごとに作業用フォルダを決めます。組立に使う部品は同じフォルダに保存しておくと選びやすくなります。
3. 上の画像から作例を選びます。[A01](product-bolted-plate.md) は部品の作図を省いて組立から始められます。[P01 板](../manual/tutorial.md) と [P02 ボルト](part-simple-bolt.md) を自作した方は [保存済みファイルを挿入](product-bolted-plate.md#保存済みファイルから挿入する) できます。
4. アプリの **Help → Samples** で画像をクリックすると、その作例の独立したコピーが開きます。**Simulation**・**Python Scripts**・**Markdown** は解析ファイル（`.watSim`）です。**Utilities** には組立と解析の両方があり、作例名の横に拡張子が表示されます。
5. 途中で終えるときは **File** → **Save** で保存します。再開時は部品なら `.watPart`、組立なら `.watProduct`、解析なら `.watSim` を **File** → **Open** から開きます。関連部品も手元に残してください。

### 手順の読み方

- **太字** は画面上の名前、`等幅の文字` は入力例です。
- 座標は X, Y, Z、スケッチはその平面の H, V の順です。長さは特記がなければ mm です。
- 寸法図と座標表は、描く位置と完成寸法の目安です。先にマウスで図形を描き、後から寸法線で形と位置を決めます。
- 途中の立体の写真は形の見本です。**Pad** の設定欄が写真と違うときは、**First Limit → Type** で **Length** を選んでから長さを入れます。
- 右側のアイコンが手順と違うときは、小さな三角を押して展開します。

## スケッチの共通操作

初めてなら [4穴プレート](../manual/tutorial.md) で一度練習できます。作図アイコンは1回クリックで単発、ダブルクリックで連続作図です。作図を終えるときは同じアイコンをもう一度クリックするか、Esc を押します。

### 概形を描いて寸法を入れる

1. **Sketch** で平面に入り、H と V の根元にポインターを合わせてみます。水色の印が出たところでクリックすると原点に一致します。端点同士も同じように重ねます。意図しない吸着は Shift を押して避けられます。
2. 大まかに輪郭を描いたら **Select / Edit** で空白をクリックして選択を外します。
3. <img src="../assets/icons/dimension.png" width="24" alt="Dimension"> **Dimension** を1回押し、下表の位置をクリックします。水色の寸法線を図形の外へ動かし、空白をクリックして配置します。
4. 寸法の**数字**をダブルクリックして **Edit Dimension** で値を変更し、Enter で決めます。別の寸法を入れるときは手順 2 から繰り返します。

| 決める量 | 選ぶ箇所 | 寸法線の置き方 |
|---|---|---|
| 辺の長さ | 線の途中 | 線から離して平行に置く |
| 円の直径・円弧の半径 | 円周・弧の途中 | **Ø** または **R** を確認。円の **Radius (R)** をオフにすると直径 |
| 原点からの H と V | 端点または中心を1点 | 点と原点を対角とする矩形の上下で H、左右で V。左または下なら負の値 |
| 2点間の差 | 基準点 → 相手の点 | 同じ要領で上下か左右へ。矩形の中なら斜距離 |

![2点を選択し寸法を配置する位置で水平、垂直、斜めを使い分ける](../assets/diagrams/sk-distance.svg)

一点が軸上にあると、軸に沿う向きの距離が出ます。点を H 軸上に保ちたいときは、点と H 軸を Ctrl／⌘ で複数選択し、**Constraints → Coincidence → OK** を使います。V 軸も同様です。

### 自由度を読む

- 選択を解除して、**白い通常線はまだ動ける、緑は完全拘束**と覚えます。選択中はオレンジ、補助図形は水色です。スケッチ全体は下部の **Fully constrained** または **Under-constrained** と残りの自由度（DOF）で判断します。
- 例えば円に直径だけを付けると、中心はまだ動けます。そのまま板幅を変えると意図した位置関係を保てないことがあります。原点への一致、または中心の H・V 寸法を加えます。
- **赤い括弧**は、ほかの条件で決まった値を読む参考寸法です。数値を変えるには元の寸法や拘束を調べます。
- 入門用の板・梁は完全拘束を確認してから次へ進みます。ファンの部品では、どの部分が動くと組立に影響するかを各ページで確認します。

詳しい操作は [寸法](../manual/dimensions.md)・[幾何拘束](../manual/constraints.md) を参照してください。

> [!TIP]
> **Selection の使い分け**　普段は **All** のまま選べます。面の手前で辺を拾う場合は **Face**、細い辺だけなら **Edge**、頂点なら **Point** に一時的に絞り、選び終えたら **All** に戻します。解析条件の入力欄で選ぶ対象の種類は、その条件に合わせます。

### 操作に迷ったら

スケッチを部分的に描き直すには、**Select / Edit** で空白から左ドラッグし、線や寸法の数字を[枠でまとめて選びます](../manual/sketcher.md#枠でまとめて選ぶ)。選択を確認して Delete を押します。線を消すとその線に依存する寸法や拘束も消えます。

- [同梱サンプルの開き方](../manual/samples.md)
- [画面の見方](../manual/interface.md) · [マウスとトラックパッド](../manual/navigation.md) · [面や辺の選択](../manual/selection.md)
- [保存](../manual/files.md) · [困ったとき](../manual/troubleshooting.md)

---

← [使い方](../README.md)　｜　[WATCAD トップ](../../README.md)
