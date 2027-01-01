[使い方](../README.md) · [チュートリアル一覧](../tutorials/README.md) · [WATCAD の導入](../../README.md#インストール)

# Markdown で技術レポートを作る

設計の根拠、計算式、結果の図を、対象の部品・組立・解析と一緒に保存できます。計算値とグラフを Python の出力に結び付けると、再計算のたびに数値を転記する手間が省けます。社外へ渡すときは、レポートを 1 つの HTML ファイルに書き出せます。

**Help > Samples > Markdown > Cantilever Beam Report** を開き、展開された **Markdown Documents** の **Cantilever Beam Report** をダブルクリックすると、保存済みの例を読めます。自分で同じ文書を書く場合は、前段階の **Python Scripts > Beam Deflection Comparison** から始めます。

- [MD01　片持ち梁の設計判断を Markdown に残す](../tutorials/cantilever-report.md)
- [画像の挿入・置換・圧縮と Asset Manager](report-images.md)
- [3D ビューを記録し、仕様変更後に更新する](report-update.md)
- [Python Script Editor でモデルと計算結果を読む](python-scripts.md)

## レポートを作って保存する

1. 対象の文書を開きます。Part と Simulation が同じタブにあるときは、保存したい側のワークベンチに切り替えます。解析ケースの結果を使うなら **Simulation** です。
2. **Insert → Markdown Document** を選び、**Name** にレポートの名前を入れます。
3. **Location** で配置先を確認し、必要に応じて **Description** に目的を書いて **OK** を押します。指定場所にフォルダがない場合は **Markdown Documents** が作られ、その中の文書がタブで開きます。
4. **Split** で左側に本文を入力し、右側で見た目を確認します。**Apply** を押すと、編集中の内容が親文書に反映されます。
5. **File → Save** または **⌘S／Ctrl+S** でファイルに保存します。登録済みレポートの未反映分も保存されます。Part と Simulation の組を開いている場合は通常の保存と同じく両方を保存します。

| 保存先 | 配置の例 |
|---|---|
| `.watPart` | 部品の仕様書を直下に、加工の注意点を Body、ShapeSet、スケッチや加工の下に配置 |
| `.watProduct` | 組立手順を直下に、取り付け条件を子組立や部品の配置の下に配置。記録はこの Product が保持 |
| `.watSim` | 比較レポートを直下に、個別の検討をケース、メッシュ設定、結果の下に配置 |

**Tools → Markdown Editor** から一時文書でも書き始められます。ツリーに残すには **Add to Tree** を使います。白紙から始めた場合は登録先の Part・Product・Simulation を作成または開いてから選びます。HTML だけが必要な場合は登録せずに書き出せます。

### ツリーとタブの整理

- **Insert → Markdown Documents** はフォルダを作ります。フォルダは入れ子にでき、同じ文書内でドラッグして移動できます。配置先の Body などを削除すると、配下のレポートはフォルダごと文書直下に移ります。
- 文書をダブルクリックすると同じタブが開きます。書き換える場合は **Split** または **Editor**、読むときは **Preview** を選びます。**Return to Document** は元のモデルに戻るボタンです。
- **Pop Out** でレポートを別窓に移すと、モデルと並べて編集できます。分離できるのは一度に 1 件です。**Dock** でタブに戻せます。別窓の × は非表示にする操作です。ツリーから開き直すとタブに戻ります。
- 右クリックの **Duplicate** で複製できます。別の文書へ **Copy → Paste** すると本文と必要な埋め込み画像を引き継ぎます。貼り付け先で Python やキャプチャを参照する場合は **References… → Rebind** で指定し直します。名前が同じだけでは再接続されません。
- フォルダやレポートの名前を変えるには **Rename…**、文書の説明や版を確認するには **Properties…** を選びます。

## 本文と数式を書く

次の例を **Split** の左側に貼り付けると、右側で見出し、表、数式を確認できます。数式は WATCAD に同梱した MathJax で描画します。LaTeX のインストールやネット接続は不要です。

```markdown
# 梁の断面を決める

高さ $h$ を 2 倍にしたときの影響を調べる。

| 項目 | 寸法 |
|---|---:|
| 幅 | 20 mm |
| 高さ | 10 mm |

$$
I = \frac{b h^3}{12}
$$
```

- **Insert** から見出し、箇条書き、リンク、表、コードを挿入できます。文中の式は **Inline Equation** で `$…$`、独立した式は **Equation** で `$$…$$` を使います。式が正しくないときはその位置の **Error** を見て修正します。
- 参照式をそのまま読者に見せたい場合はバッククォートで囲むか、コードブロックに入れます。本文の Python コードは実行されません。生の HTML は文字として扱われます。
- **View** で倍率、**Dark Preview**、**Synchronize Scrolling**、**Full Screen** を切り替えられます。検索と置換には **Find and Replace** を使います。

## Python の結果を参照する

1. レポートと同じ親文書でスクリプトを登録し、**Keep Results** をオンにします。コードを確認して **Run** で全文を実行します。**Run Selection** の一時結果は対象外です。
2. **Python Output** の **Values** で使いたい値を右クリックし、**Copy Markdown Reference** を選びます。レポートの本文に貼り付けると、参照先の登録と式の挿入が一緒に行われます。
3. 名前付きのグラフや表を選ぶ場合は、レポートの **References…** を開きます。**Source** でスクリプトを選び、**Alias** に短い名前を指定します。
4. **Output** で項目を選びます。数値を小数点以下 3 桁で表示したい場合は **Number format** に `.3f` を入れて **Insert** を押します。**Apply** でレポートに反映します。

次の例は同梱サンプルの別名 `beam` を使います。式だけを別のレポートに貼り付けた場合は、先に **References…** でその別名を登録してください。

| 本文の記法 | 表示 |
|---|---|
| `{{ beam.values.fem_100N:.6f }}` | キー `fem_100N` の数値を小数点以下 6 桁で表示 |
| `{{ beam.values["Beam · 100 N / FEM tip Uz"]:.3f unit }}` | 表示名から値を取得して単位を併記 |
| `{{ beam.values }}` | 名前、値、単位の一覧表。前後に空行を入れて配置 |
| `{{ beam.figures[0] }}` | 先頭の図。番号は 0 から始まり、順序を変えると同じ位置の新しい図を表示 |
| `{{ beam.figures["deflection"] }}{width=85% align=center}` | 出力順が変わっても `deflection` という名前の図を表示 |
| `{{ beam.executed_at }}`、`{{ beam.elapsed_s:.2f }}`、`{{ beam.status }}` | 実行日時、所要秒数、現在の状態 |
| `{{ captures["boundary_conditions"] }}` | レポートに登録した別名で Capture View を表示 |

名前で参照するには、Python から値に `key`、図に `name` を付けて公開します。たとえば `wcad.publish("Tip Uz", uz, "mm", key="fem_100N")` と `wcad.publish_figure(fig, name="deflection")` です。結果の値・図がなくなった場合は同じ位置の別の図に置き換えず、該当箇所にエラーを表示します。

**Broken Reference** が表示されたら、**References…** の **Binding** で該当の別名を選びます。**Source** で正しいスクリプトまたはキャプチャを選び、**Rebind** を押します。スクリプトを入れ替えた場合は、公開しているキーや単位が一致することも確認します。

## HTML を配布する

1. **Preview** を見て、数値、図、数式を確認します。**Update Required** や **Error** があれば、まず [更新手順](report-update.md) に沿って参照元を確認します。
2. **Export HTML…** を押し、**Report title**、必要なら **Author** を入力します。**Theme** を **Light** にすれば作業画面が暗い場合も白い紙面にできます。
3. **Image quality** を選びます。標準は **High Quality** です。元の画素数を維持するなら **Original** にします。出力用の処理で文書内の画像や解析結果は変わりません。
4. 必要なら出力日と WATCAD の版を含め、**Continue…** を押して保存先を選びます。
5. ファイル名と容量を確認して **Export** を押します。問題が表示された場合は **Cancel** で戻るか、未解決の内容も渡す必要がある場合のみ **Export with Errors** を選びます。後者では以前の結果や欠落箇所とともに赤い **Error** と理由が残ります。

できた HTML は WATCAD や Python がない環境でもオフラインで読めます。数値と図は出力時点で固定されるため、モデル変更後はもう一度書き出します。外部へ渡す前に、本文、図に写る情報、リンク先、著者欄を確認してください。

[画像を整理する →](report-images.md) · [キャプチャと更新 →](report-update.md)
