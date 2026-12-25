[操作マニュアル](../README.md) · [円形パターン](circular-pattern.md) · [組立拘束](assembly.md)

# サンプルを開く

白紙の画面でも作業中の文書があるときでも、**Help > Samples** を開き、試したい画像を 1 回クリックします。**Products** は部品を組み合わせた組立、**Parts** は加工履歴を持つ単品です。毎回、新しい文書 ID を持つ未保存のコピーが開きます。

![Samples で Products と Parts を選択する画面](../assets/screenshots/samples.png)

## 片持ち梁のたわみを調べる

**Parts** を下にスクロールして **Cantilever Beam** を開きます。長さ 200 mm、幅 20 mm、高さ 10 mm の部品で、材料は SS400 です。**Sketch.1** の寸法または **Pad.1** の長さを編集し、**File > Save As** で保存すると、[静解析](simulation.md)で寸法による違いを確認できます。

[![SS400 の片持ち梁](../../src/watcad/assets/samples/basics/Cantilever%20Beam.png)](simulation.md)

## 冷却ファンを調べる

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

**Products > Bolted Plate** を開くと、プレートの穴とボルトの軸を合わせた結果を確認できます。自分で組み立てるときは、**Parts** から **Four-Hole Plate** と **Simple Bolt** を開き、[組立の手順](assembly.md)に進んでください。プレートは [入門作例](tutorial.md) と同じ 100 × 60 × 10 mm、貫通穴は直径 6 mm です。

## 自分のファイルとして保存する

部品単体は **File > Save** で保存先と名前を指定します。組立サンプルの初回は **Save** と **Save As…** のどちらでも、新しいフォルダに組立と付属部品をまとめます。例えば `My Fan.watProduct` と入力すると、選んだ場所に次の構成ができます。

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
