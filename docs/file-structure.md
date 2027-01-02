← [構想](vision.md)　｜　[WATCAD トップ](../README.md)　｜　[導入](../README.md#インストール) →

# ファイル構成

**部品を 1 つ作るなら、保存するのは `.watPart` だけです。** 組立や解析を始めたら、その部品を参照するファイルを追加します。プロジェクトの作成は不要です。

## 作業を再開するときに開くファイル

| やりたいこと | 開くファイル | 保存される内容 |
|---|---|---|
| 部品の寸法や形を変える | `.watPart` | スケッチ、加工履歴、ShapeSet、材料、外観、計測結果 |
| 部品を配置して動きを確かめる | `.watProduct` | 部品や子組立への参照、位置、向き、組立拘束 |
| 荷重を変える、解析結果を見直す | `.watSim` | 部品への参照、面グループ、メッシュ、ケースごとの条件と結果 |
| 回転数を変える、機構の動きを再生する（開発版） | `.watSim` | 組立への参照、機構、駆動条件、ケースごとの計算結果 |

設計モデルと解析は同じタブに表示されますが、**別々のファイルに保存されます**。`.watPart` を開くと部品設計、`.watProduct` を開くと組立設計から始まります。解析を再開するには `.watSim` を開きます。

## 計算コードを一緒に渡す

3 種類のどの文書にも **Python Scripts** フォルダを作れます。たとえば組立のボルトの配置に登録したコードは `.watProduct`、解析ケースの **Results** に登録したコードは `.watSim` に入ります。参照先の `.watPart` には転記されません。

- フォルダの階層、名前、説明、ソース、版、日時、参照設定を保存します。実行許可と作業フォルダの個別指定は保存しません。
- **Keep Results** をオンにすると、直近の成功した全文実行の出力・図・数値表・入力と実行環境の記録も残ります。開くだけでコードが実行されることはありません。
- 共有前に、コードのコメントやパス、保存した出力と図に公開したくない情報がないか確認してください。
- [登録と再実行の手順](manual/python-scripts.md#文書のツリーに保存する) · [旧版との互換性](manual/files.md#部品の保存と再読込の範囲)

## 技術レポートを保存する・配布する

編集用の **Markdown Documents** は、作成した `.watPart`・`.watProduct`・`.watSim` の中に本文、参照設定、埋め込み画像、記録した 3D ビューと一緒に保存します。Python の結果を参照する場合は、スクリプトと同じ文書にレポートを置きます。たとえば梁の解析値を再計算してレポートを更新する場合は `.watSim` を開き、参照先の `.watPart` も用意します。

閲覧用には **Export HTML…** で数式や図を含む 1 つの `.html` を作れます。受け取った人はブラウザーで読めます。設計変更を反映するには、元の文書で結果を更新してから再度書き出します。

- [Markdown と HTML の操作](manual/reports.md)
- [画像と容量の管理](manual/report-images.md) · [設計変更後の更新](manual/report-update.md)
- [同じ梁の解析、Python、Markdown を収めた 3 段階の .watSim](manual/samples.md#同じ梁で技術計算とレポートを開く)
- [片持ち梁の解析レポートを作る](tutorials/cantilever-report.md)

## 動画を書き出す・同じ構図で撮り直す（開発版）

**Record Video** で撮影した動画は独立した `.mp4` ファイルです。**Manual** の録画は動画だけが残ります。**Camera Path** で作った経路は、時刻ごとの視点や倍率、出力条件を含めてツリーの **Camera Paths** に残せます。

| 撮り直す映像 | 経路の保存先 |
|---|---|
| 部品の外観 | `.watPart` |
| 組立の外観 | `.watProduct` |
| 静解析の条件・メッシュ・変位図、機構解析の再生 | `.watSim` |

経路を作成した文書を **File → Save** で保存してください。例えば、回転中のファンを撮り直すときは、組立を参照する **`.watSim`** を開きます。MP4 とその保存先は文書に含まれません。閲覧用の動画は別に渡してください。

- [撮影と再実行](manual/video.md) · [保存形式と旧版との互換性](manual/files.md#部品の保存と再読込の範囲)

## 冷却ファンの例

**Help > Samples > Products > Cooling Fan Unit** では、4 種類の部品を 7 か所に配置しています。ねじは 1 つのファイルを 4 回使います。

```text
Cooling Fan Unit.watProduct
├── Fan Bracket.watPart    ブラケット × 1
├── Fan Frame.watPart      フレーム   × 1
├── Impeller.watPart       羽根車     × 1
└── Socket Screw.watPart   ねじ       × 4
```

この組立を保存した後、保存先の `Impeller.watPart` を開いて羽根車を静解析し、結果を `Impeller.watSim` として保存したとします。組立と解析の両方が同じ部品を参照するので、羽根の厚さを直すのは 1 か所です。

| 羽根の厚さを変えて保存した後の操作 | 反映される内容 |
|---|---|
| 組立で **Update** | 新しい形状を読み込み、部品の配置を更新します。 |
| 解析で **Compute > Mesh and Run** | 支持面と荷重面を確認してから、新しい形状でメッシュと結果を作り直します。**Out of date** は変更前の結果を示します。 |

開発版では、この組立から [羽根車の回転を計算する](manual/kinematics.md) こともできます。組立を参照する運動学の結果は、羽根車を単体で静解析した `Impeller.watSim` とは別の `.watSim` に保存します。

### コピーや受け渡しの注意点

- **別案を作る**　部品だけを **Save As…** で別名保存すると、コピーに新しい文書 ID が付きます。既存の組立と解析は元の部品を参照し続けます。
- **まとめて渡す**　組立や解析と、参照先の部品や子組立をフォルダごと渡します。**Save Management** で参照先を確認できます。
- **移動後に参照を直す**　参照が切れたら **Relink** で元のファイルを指定します。解析結果が保存されていれば、部品が見つからない間も前回の結果を閲覧できます。

## 今後追加を予定しているファイル

| 将来の形式 | 役割 |
|---|---|
| `.watDrawing` | 部品や組立の投影図、寸法、注記、参照した解析結果の版を保存する |
| `.watMaterial` | 材料名、物性値、出典を複数の部品で共有する。現在は部品ごとに材料を保存できる |
| `.watProject` | 設計変更、解析条件、比較やレビューの記録を必要に応じてまとめる |

矢印の先が参照先です。**実線は開発版を含む実装済みの機能、破線は将来の構想**を示します。運動学は公開版 0.1.0 には含まれません。

```mermaid
flowchart TD
    Project[".watProject"] -.-> Drawing[".watDrawing"]
    Project -.-> Sim[".watSim"]
    Project -.-> Product[".watProduct"]
    Project -.-> Part[".watPart"]
    Drawing -.-> Product
    Drawing -.-> Part
    Drawing -.-> Sim
    Sim -->|静解析| Part
    Sim -->|運動学・開発版| Product
    Product --> Part
    Product --> Child["子組立 .watProduct"]
    Part -.-> Library[".watMaterial"]
```

## 関連する操作

- [部品・組立・解析の保存とコピー](manual/files.md)
- [冷却ファンを組み立てる](tutorials/product-cooling-fan.md)
- [部品に解析条件を設定する](manual/simulation-workbench.md)

---

← [構想](vision.md)　｜　[WATCAD トップ](../README.md)　｜　[導入](../README.md#インストール) →
