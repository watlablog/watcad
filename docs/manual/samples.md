[操作マニュアル](../README.md) · [円形パターン](circular-pattern.md) · [組立拘束](assembly.md)

# サンプルを開く

同じ作例を白紙から作るには [チュートリアルの画像一覧](../tutorials/README.md#サンプルから選ぶ) を開きます。各画像から、その作例の作成手順に進めます。

白紙の画面でも作業中の文書があるときでも、**Help > Samples** を開き、試したい画像を 1 回クリックします。上から **Parts**（部品）、**Products**（組立）、**Simulation**（解析）、**Python Scripts**（技術計算）、**Markdown**（レポート）の順です。開発版ではその下に **Utilities**（その他便利機能）が続きます。下の作例はスクロールして選びます。毎回、未保存の独立したコピーが開きます。

<a href="../assets/screenshots/samples.png"><img alt="Help から開く Samples の 5 区分" width="560" src="../assets/screenshots/samples.png"></a>

上の画面は公開版 0.1.0 です。開発版では **Simulation** の静解析 3 件の下に、[機構解析の作例](#組立の動きを再生する開発版) が 2 件加わります。

## Utilities でカメラ経路を試す（開発版）

<a href="../assets/tutorials/video/utilities.png"><img src="../assets/tutorials/video/utilities.png" width="660" alt="Samples の Markdown の下にある Utilities。ファンの組立、回転、クランク、梁の 4 作例"></a>

**Help → Samples → Utilities** の画像を選ぶと、ツリーの **Camera Paths** が開きます。経路名をダブルクリックして **Preview** で再生します。組立を周回する **Fan Overview** は `.watProduct`、機構の再生と梁の静解析は `.watSim` です。カードの右下に拡張子があります。

- [4 作例で試せる 7 本の経路](../tutorials/camera-work.md#完成例を再生する)
- [経路の編集・動画の書き出し](video.md)

## 片持ち梁のたわみを調べる

[梁を作図する](../tutorials/part-cantilever-beam.md) → [固定端・荷重を指定して計算する](../tutorials/analysis-cantilever.md#解析を始める)

長さ 200 mm、幅 20 mm、高さ 10 mm の SS400 の梁で、荷重を半分にしたときの変形を比べます。

| 計算結果を見たいとき | 自分で固定端や荷重を設定したいとき |
|---|---|
| [![100 N を加えた梁の変位分布](../../src/watcad/assets/samples/basics/Cantilever%20Bending.png)](simulation-workbench.md) | [![解析前の梁](../../src/watcad/assets/samples/basics/Cantilever%20Beam.png)](simulation-workbench.md) |
| **Simulation > Cantilever Bending** で 100 N の変位分布が開きます。**Compare** で 50 N の結果と比較できます。 | **Parts > Cantilever Beam** で部品を開き、**Start > Simulation** から [静解析の手順](simulation-workbench.md) に進みます。 |

### 同じ梁で技術計算とレポートを開く

下の 3 件は、同じ高さ 10 mm の梁と 2 ケースの結果を使います。いずれも **Simulation** のツリーから始まります。サンプルを開いても Python は実行されません。

> **開いた作例の見分け方**
>
> 初回保存までは、参照する部品名に合わせて 3 件ともツリーの最上段に `Cantilever Beam.watSim` と表示されます。Python Scripts の作例では **Python Output**、Markdown の作例では **Cantilever Beam Report** が選択されています。

| Help → Samples の区分 | 完成ファイル | 最初に見る場所 |
|---|---|---|
| Simulation | [Cantilever Bending.watSim](../../src/watcad/assets/samples/basics/Cantilever%20Bending.watSim) | 100 N の **Results** にある **Probe.1** と **Path.1** |
| Python Scripts | [Beam Deflection Comparison.watSim](../../src/watcad/assets/samples/basics/Beam%20Deflection%20Comparison.watSim) | **Python Output** をダブルクリック。グラフの下で **Values** を選択 |
| Markdown | [Cantilever Beam Report.watSim](../../src/watcad/assets/samples/basics/Cantilever%20Beam%20Report.watSim) | **Cantilever Beam Report** をダブルクリック。**Preview** の最後にある判断と改善案を確認 |

手動でダウンロードするときは、使いたい `.watSim` と [Cantilever Beam.watPart](../../src/watcad/assets/samples/basics/Cantilever%20Beam.watPart) を同じフォルダに置き、`.watSim` を開きます。

- [解析から始めて、自分でスクリプトや文書を追加する](../tutorials/README.md#片持ち梁で設計の流れを学ぶ)

サンプル一覧から開いた解析を手元に残すには **File > Save**（⌘S）で部品と解析の保存先を順に選びます。次回は保存した `.watSim` から再開できます。

## 円孔板の応力集中を調べる

[全板を作図する](../tutorials/part-kirsch-plate.md) → [全板を引っ張る](../tutorials/analysis-kirsch.md) · [1/4 板を作図する](../tutorials/part-kirsch-quarter.md) → [対称条件を設定して板幅を比べる](../tutorials/analysis-kirsch-quarter.md)

| 全板 | 1/4 対称モデル |
|---|---|
| ![全板の引張](../../src/watcad/assets/samples/basics/Kirsch%20Tension.png) | ![1/4 板の引張](../../src/watcad/assets/samples/basics/Kirsch%20Tension%20Quarter.png) |
| **Simulation > Kirsch Plate** | **Simulation > Kirsch Plate Quarter** |

**Results** の **Path A · Hole** を開くと、穴の周りの円周方向応力を角度別に読めます。1/4 板には通常荷重の **Finite** と無限平板の境界条件を使った **Exact BC** が入っています。[比較の手順と精度の読み方](verification.md)

形状を編集するには **Parts** で同名の部品を選びます。手動でダウンロードするときは、[全板の Part](../../src/watcad/assets/samples/basics/KirschPlate.watPart) と [解析](../../src/watcad/assets/samples/basics/Kirsch%20Tension.watSim)、または [1/4 版の Part](../../src/watcad/assets/samples/basics/KirschPlateQuarter.watPart) と [解析](../../src/watcad/assets/samples/basics/Kirsch%20Tension%20Quarter.watSim) を同じフォルダに置いてください。

## 組立の動きを再生する（開発版）

**Help → Samples → Simulation** から作例を開きます。**Kinematics.1 → Results · Up to date** をダブルクリックし、**Play** を押します。どちらも計算済みで、1 秒間の動きを 0.01 秒ごとに確認できます。

<a href="../assets/tutorials/kinematics/samples.png"><img src="../assets/tutorials/kinematics/samples.png" width="600" alt="Simulation の Inclined Fan と Slider Crank。どちらも Solved と表示された計算済みの作例"></a>

| 作例 | 試してみること |
|---|---|
| [Inclined Fan](../tutorials/simulation-inclined-fan.md) | 斜めの軸で回る羽根上の点を選び、回転数を半分にしたときの速さと加速度を比べる |
| [Slider Crank](../tutorials/simulation-slider-crank.md) | クランクだけを駆動し、ピストンがどの時刻に折り返すかを調べる |

**Stop** で再生を閉じて **File → Save** を選びます。初回は新しいフォルダ名を指定します。例えば `My Crank` にすると、中に `My Crank.watSim`、`My Crank.watProduct`、部品を収めた `Parts/` ができます。フォルダごと移動し、解析を再開するときは **.watSim** を開いてください。

## 冷却ファンを調べる

[ブラケット](../tutorials/part-fan-bracket.md) · [フレーム](../tutorials/part-fan-frame.md) · [羽根車](../tutorials/part-impeller.md) · [ねじ](../tutorials/part-socket-screw.md) → [冷却ファンを組み立てる](../tutorials/product-cooling-fan.md)

**Products > Cooling Fan Unit** を開きます。組立のツリーには 4 種類の部品が計 7 個並びます。部品の行をダブルクリックすると、その組立が参照している部品を別タブで編集できます。**Parts** から同じ名前の部品を開いた場合は独立したコピーです。

| Parts | 組立内の個数 | 確認できること |
|---|---:|---|
| [Fan Bracket](../../src/watcad/assets/samples/fan/Fan%20Bracket.watPart) | 1 | L 字ブラケットの長穴と補強リブ。組立の基準として Fix で固定 |
| [Fan Frame](../../src/watcad/assets/samples/fan/Fan%20Frame.watPart) | 1 | 四角いフレーム、軸と支持腕を一体で作成 |
| [Impeller](../../src/watcad/assets/samples/fan/Impeller.watPart) | 1 | 傾けた平面に作った 1 枚の羽根をハブの周りに 7 枚配置 |
| [Socket Screw](../../src/watcad/assets/samples/fan/Socket%20Screw.watPart) | 4 | 1 ファイルのねじを 4 か所で共有。六角穴を持ち、ねじ山は省略 |

### 羽根車だけを回す

1. ツリーで **Impeller.1** を選び、<img src="../assets/icons/assembly-manipulation.png" width="25" alt="Manipulation"> **Manipulation** を押します。
2. **With respect to constraints** にチェックを付けたまま、**Motion** で **Rotate about Y** を選びます。この組立では羽根車の回転軸が Y 方向を向いています。
3. **Angle** に `20` を入れます。ブラケットとフレームは静止し、羽根車だけが回ります。`OK` で確定、`Cancel` で元の位置に戻ります。

拘束記号は最初は隠れています。ツリーの **Constraints** を右クリックし、**Hide / Show** で記号を一括表示できます。表示を切り替えても拘束は有効です。

### 羽根の枚数を変える

**Impeller.1** をダブルクリックし、部品ツリーの **CircularPattern.1** を開きます。`Complete Crown` のまま **Instances** を `7` から `9` に変え、`Preview` で形を確認して `OK` を押します。組立タブに戻り、下部の <img src="../assets/icons/assembly-update.png" width="25" alt="Update"> **Update** を押すと、変更が反映されます。設定の意味は [Circular Pattern](circular-pattern.md) で説明しています。

このファンは作図と組立の学習用です。風量や強度、製造用の公差は検証していません。

## 4 穴プレートとボルトを試す

- **自分で組み立てる**　**Parts** から **Four-Hole Plate** と **Simple Bolt** を順に開きます。[A01 の組立手順](../tutorials/product-bolted-plate.md#組立を始める) に沿って、ツリー最上段の **Plate** と **Bolt** をそれぞれコピーし、新しい Product に貼り付けます。
- **完成例を見る**　**Products > Bolted Plate** で、4 本のボルトを取り付けた組立が開きます。
- **部品から作る**　[4穴プレート](tutorial.md) と [簡易ボルト](../tutorials/part-simple-bolt.md) を作図し、[保存済みファイルから挿入](../tutorials/product-bolted-plate.md#保存済みファイルから挿入する) できます。

## 自分のファイルとして保存する

**Parts** から開いた部品は **File > Save** で保存先と名前を指定します。未保存の部品を新しい Product に貼り付けた場合は、[組立の初回保存時](../tutorials/product-bolted-plate.md#保存して開き直す) に部品の保存先も指定できます。

**Products** から開いた完成例の初回保存では、**Save** と **Save As…** のどちらでも、新しいフォルダに組立と付属部品をまとめます。例えば `My Fan.watProduct` と入力すると、選んだ場所に次の構成ができます。

```text
My Fan/
├── My Fan.watProduct
└── Parts/
    ├── Fan Bracket.watPart
    ├── Fan Frame.watPart
    ├── Impeller.watPart
    └── Socket Screw.watPart
```

同名フォルダがある場合は別の名前を指定します。移動するときはフォルダごと移動してください。後から追加した外部ファイルは通常の参照のままです。初回保存後は、[通常の Save と Save As](files.md#saveとsave-asの使い分け) と同じ動作になります。

[操作マニュアル](../README.md) · [部品と組立のファイル操作](files.md)
