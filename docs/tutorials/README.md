← [使い方](../README.md)　｜　[WATCAD トップ](../../README.md)

# WATCAD チュートリアル

**Help > Samples** にある部品 9 件、組立 2 件、解析 3 件を、白紙の画面から作ります。各手順の画像で選択位置や入力値を確認できます。

- [WATCAD の導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意)
- [最初の部品を作る](../manual/tutorial.md)　4穴プレートを作図し、保存した部品を開いて厚さを変えます。
- [片持ち梁を解析する](analysis-cantilever.md)　梁の作図から荷重の設定、たわみと理論値の比較まで進めます。
- [冷却ファンを組み立てる](product-cooling-fan.md)　4 種類の部品を使い、羽根車だけが回るようにします。
- [全 14 作例を画像から選ぶ](#サンプルから選ぶ)

[![冷却ファンの完成形。クリックで必要な4部品の作成と組立へ](../assets/screenshots/cooling-fan.jpg)](product-cooling-fan.md)

## 目的から選ぶ

| やってみたいこと | 白紙から進む順番 | 完成の目安 |
|---|---|---|
| 初めての作図 | [P01 プレート](../manual/tutorial.md) | 100 × 60 × 10 mm の板に直径 6 mm の穴が 4 つ |
| 部品を組み合わせる | [P01 板](../manual/tutorial.md) → [P02 ボルト](part-simple-bolt.md) → [A01 組立](product-bolted-plate.md) | 同じボルトを 4 か所に配置できる |
| 梁の曲がり方を予想する | [P03 梁](part-cantilever-beam.md) → [S01 曲げ解析](analysis-cantilever.md) | 荷重を半分にしたときのたわみを実測し、式と比べられる |
| 動く冷却ファンを作る | [P06 ブラケット](part-fan-bracket.md) → [P07 フレーム](part-fan-frame.md) → [P08 羽根車](part-impeller.md) → [P09 ねじ](part-socket-screw.md) → [A02 組立](product-cooling-fan.md) | 羽根車だけを回せる |
| 穴の縁の応力を調べる | [P04 全板](part-kirsch-plate.md) → [S02 引張](analysis-kirsch.md) → [P05 1/4 板](part-kirsch-quarter.md) → [S03 対称条件と板幅の比較](analysis-kirsch-quarter.md) | 穴のどこに力が集中するかを読み、板幅の影響を説明できる |

## サンプルから選ぶ

**Help > Samples** と同じ順に並んでいます。画像または名前をクリックすると作り方が開きます。P・A・S の番号はこのガイド内での目印です。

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

### Analysis ｜ 部品を解析する

| [S01 Cantilever Bending](analysis-cantilever.md) | [S02 Kirsch Plate](analysis-kirsch.md) | [S03 Kirsch Plate Quarter](analysis-kirsch-quarter.md) |
|---|---|---|
| [![片持ち梁の変形](../../src/watcad/assets/samples/basics/Cantilever%20Bending.png)](analysis-cantilever.md) | [![全板を引っ張ったときの分布](../../src/watcad/assets/samples/basics/Kirsch%20Tension.png)](analysis-kirsch.md) | [![対称条件を使った1/4板の分布](../../src/watcad/assets/samples/basics/Kirsch%20Tension%20Quarter.png)](analysis-kirsch-quarter.md) |
| 荷重・長さ・高さとたわみ | 一様引張と円周方向応力 | 板幅と応力集中係数 |

### 寸法を変えて結果を比べる

比較用の部品は自分の作業フォルダに保存します。

- [梁の長さと高さを変える](analysis-cantilever.md#長さと高さを変える)
- [円孔板の幅を変える](analysis-kirsch-quarter.md#板幅を変える実習)
- [板幅ごとのグラフと数値表を見る](analysis-kirsch-quarter.md#無限板の理論値と比べる)

## 進め方

1. [導入と起動](../../README.md#初回ビルド) を済ませます。
   - [静解析の導入](../../README.md#静解析を試す任意)　自分で解析を実行する場合に追加します。計算済みの結果は GUI だけで開けます。
2. 作例ごとに作業用フォルダを決めます。組立に使う部品は同じフォルダに保存しておくと選びやすくなります。
3. 上の画像からページを開きます。白紙からなら部品の作成から、部品を保存済みなら「組立を始める」または「解析を始める」から進めます。
4. 完成形を先に触ってみたいときだけ、アプリの **Help** → **Samples** を選び、同じ区分・名前の画像をクリックします。開いた文書は独立したコピーです。自作した同名の部品とは別に管理されます。
5. 途中で終えるときは **File** → **Save** で保存します。再開時は部品なら `.watPart`、組立なら `.watProduct`、解析なら `.watSim` を **File** → **Open** から開きます。関連部品も手元に残してください。

### 手順の読み方

- **太字** は画面上の名前、`等幅の文字` は入力例です。
- 座標は X, Y, Z、スケッチはその平面の H, V の順です。長さは特記がなければ mm です。
- 数値を置き換えるには、欄をクリックして ⌘A で選んでから入力します。
- 右側のアイコンが手順と違うときは、小さな三角を押して展開します。

### 操作に迷ったら

- [同梱サンプルの開き方](../manual/samples.md)
- [画面の見方](../manual/interface.md) · [マウスとトラックパッド](../manual/navigation.md) · [面や辺の選択](../manual/selection.md)
- [保存](../manual/files.md) · [困ったとき](../manual/troubleshooting.md)

---

← [使い方](../README.md)　｜　[WATCAD トップ](../../README.md)
