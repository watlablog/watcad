# 技術レポートの描画と検証

[開発資料](README.md) · [レポートの操作](../manual/reports.md) · [画像の操作](../manual/report-images.md)

## 表示と書き出し

Markdown のプレビューと HTML 書き出しには同じパーサーとスタイルを使います。保存するのは本文、参照、埋め込み画像などの元データです。プレビューや書き出しの要求時に、その時点の値と画像を解決します。保存済みの Python Script や本文のコードブロックは実行しません。

| 処理 | 実装 | 確認する点 |
|---|---|---|
| Markdown の解釈 | [render.py](../../src/watcad/reports/render.py) | コード・数式に書いた参照例は解決しない。生の HTML はエスケープ。表、打ち消し、タスクリスト、Python の色分けに対応 |
| 画像の使用箇所 | [library.py](../../src/watcad/reports/library.py) | 同じ画像を複数回使っても各挿入箇所に別の ID と日時を持たせる。文書間コピーでは有効な参照だけを付け替える |
| 出力の解決 | [references.py](../../src/watcad/reports/references.py) | 文書内の別名と ID から保存済みの値、図、キャプチャを取得。未実行、更新待ち、参照切れを区別 |
| 数式 | [equations.py](../../src/watcad/reports/equations.py) | インラインと独立行の TeX をローカルで SVG に変換。構文エラーは式の位置に表示 |
| プレビュー | [preview.py](../../src/watcad/reports/preview.py) | Qt WebEngine の一時プロファイルを使い、現在のページと登録した画像だけを専用スキームで配信 |
| HTML 出力 | [export.py](../../src/watcad/reports/export.py) | CSS、数式の SVG、処理済みの画像を含む単一ファイルを作成。画像は 1 枚ずつ処理。保存先と同じ場所に一時ファイルを作り、確認後に置き換える |

`render.expressions(source)` は描画と同じ規則で有効な参照を本文順に返します。依存関係を追加する場合は、ここで抽出する式とレンダラーから渡される式の一致をテストします。参照の書式は許可されたキー、添字、数値フォーマットに限定し、任意の Python 式やオブジェクト属性を評価しません。HTML に埋め込む値、単位、見出し、警告文もエスケープします。

`export_html(path, source, resolver, allow_errors=False)` はウィジェットなしで呼び出せます。未解決の参照や数式エラーがあれば書き出しを中止し、既存ファイルを維持します。`allow_errors=True` の場合は HTML にもエラーを残し、警告のタプルを返します。閲覧時に外部画像の取得やスクリプト実行は発生しません。本文中の通常の Web リンクは読者がブラウザで開けるため、配布前にリンク先と図や本文自体に含まれる情報を確認してください。

## 構成を選んだ理由

- **構文解析**　Markdown の処理には CommonMark のトークン列を直接扱える markdown-it-py を選びました。Python-Markdown や Mistune への置換を検討するときも、独自の参照式がコードブロックや数式の中で誤って解決されず、表や画像の中でも表示と参照管理が一致することが条件です。GitHub 固有のすべての拡張は対象にしていません。
- **数式**　分数や添字に加え、`aligned`、`cases`、`bmatrix` を扱うため、MathJax の SVG 出力を使います。Matplotlib MathText に合わせて入力範囲を狭める必要がなく、KaTeX の HTML 出力を使う場合に必要になる数式用フォントの配信も省けます。本文や日本語の字形は端末のフォントで補います。
- **画面表示**　書き出した HTML と同じ CSS を確認できる Qt WebEngine を GUI で使います。簡易表示用の QTextDocument は Qt だけで文字・画像を確認できますが、Web ブラウザとレイアウトが異なるため印刷の確認には向きません。GUI なしでの書き出しに Qt は不要です。
- **容量**　親文書では画像データを重複排除します。配布用 HTML は各挿入箇所に画像を埋め込むため、同じ図を繰り返すと容量が増えます。図ごとに幅と代替テキストを維持し、閲覧時のスクリプト実行を不要にするための選択です。**Export HTML** で画質と書き出し後の容量を確認できます。

## 依存関係

通常のビルドでは [pyproject.toml](../../pyproject.toml) と [uv.lock](../../uv.lock) の指定を使用します。GUI には既存の `gui` オプションが必要です。手順は [ビルドと更新](build.md) にあります。

| 用途 | パッケージ | ライセンス |
|---|---|---|
| CommonMark と拡張構文 | [markdown-it-py](https://github.com/executablebooks/markdown-it-py)、[mdit-py-plugins](https://github.com/executablebooks/mdit-py-plugins) | MIT |
| Python コードの色分け | [Pygments](https://pygments.org/) | BSD-2-Clause |
| PNG と JPEG | [Pillow](https://python-pillow.org/) | MIT-CMU |
| 数式変換の実行環境 | [quickjs-ng](https://pypi.org/project/quickjs-ng/) | MIT |
| TeX の解釈と SVG 描画 | [MathJax](https://docs.mathjax.org/en/latest/server/direct.html) と TeX フォント | [Apache 2.0](../../src/watcad/reports/mathjax/LICENSE.txt)、[SIL OFL 1.1](../../src/watcad/reports/mathjax/OFL.txt) |

### 同梱した数式描画処理の更新

利用者の環境に Node.js や LaTeX をインストールする必要はありません。リポジトリには [変換用エントリーポイント](../../src/watcad/reports/mathjax/renderer.mjs)、圧縮済みの `renderer.js.gz`、ライセンスと [バージョン・再生成手順](../../src/watcad/reports/mathjax/NOTICE.txt) を収録します。

1. 更新時だけ空の作業ディレクトリに `renderer.mjs` をコピーし、`NOTICE.txt` に記載のコマンドでバンドルを作り直します。
2. 数式に使う拡張を見直し、外部 URL、動的ダウンロード、利用者が指定するスクリプトの読み込みが入っていないことを確認します。採用した版と同梱ライセンスを更新します。
3. 生成した `renderer.js.gz` を `src/watcad/reports/mathjax/` に反映し、下記の検証を行います。配布用の wheel でも CSS、圧縮ファイル、ライセンス類がパッケージ内にあることを確認します。

QuickJS にはバンドルだけを読み込ませます。TeX は関数の引数として渡し、ファイル、通信、Python へのコールバックは公開しません。式ごとに MathJax の処理系を初期化し、前の式のマクロやラベルを持ち越しません。現在の対象は `base` と `ams` です。入力は 1 式あたり 8,192 文字まで、実行時間とメモリにも上限を設けています。SVG は許可した作図要素と属性だけを残し、リンクや外部画像を取り除きます。

## 画面を使わない検証

[テスト方針](testing-policy.md) に従い、対象を明示します。以下はセットアップ済みの仮想環境で実行する例です。

```sh
QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/python -m pytest -q tests/test_report_render.py \
  tests/test_report_references.py tests/test_report_preview.py
```

- `test_report_render.py` と `test_report_references.py` は GUI を起動せず、数式・画像・参照と出力ファイルを検証します。
- `test_report_preview.py` は Qt の Offscreen で非表示の `QTextBrowser` とインメモリの画像配信を確認します。Qt WebEngine の描画プロセスは開始しません。
- 通常起動では `QApplication` の生成前に `prepare_preview()` で専用スキームを登録します。`offscreen`、`minimal`、既に Qt を起動済みの環境では簡易表示に切り替わります。レイアウト、画像の遅延表示、スクロール同期、ダークテーマの実画面確認は専用環境または明示的な許可のある Native GUI Test で別途行います。

### 文書ウィンドウと WebEngine の組み合わせ

macOS と PySide6 6.12.1 で、レポートを開いた直後に `QWebEngineUrlRequestJob` の構築中に異常終了した事例があります。アプリ全体に登録したイベントフィルターが、Qt の内部オブジェクトを Python に渡す段階で `SIGSEGV` を起こしました。Python の `eventFilter()` に入る前に発生するため、[MDI](../../src/watcad/mdi.py) の監視先を表示領域と文書ウィジェットに限定します。[Qt の子オブジェクトの生成時期](https://doc.qt.io/qt-6/qobject.html#childEvent)を考慮し、後から追加した部品はイベント中に取得せず次の処理で登録します。

次の 2 つは個別に実行します。2 番目は専用スキームを登録してから Qt を起動する必要があります。

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_mdi_inputs.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python tests/report_webengine.py
```

- [入力監視の回帰テスト](../../tests/test_mdi_inputs.py) は文書以外の内部イベントが届かないこと、初回クリック、編集中のロック、タブのサイズ変更を確認します。
- [WebEngine の結合テスト](../../tests/report_webengine.py) はウィンドウを表示せず、実際の `QWebEnginePage` で片持ち梁の本文と画像 3 枚を読み込みます。Tabbed → Windowed → Tabbed の各モードで再読み込みとページの破棄を確認します。macOS と PySide6 6.12.1 で画面非表示を確認済みです。隔離環境で WebEngine の初期化が制限される場合、この検証は通常の開発環境で行います。

### CAD とレポートの描画を同じウィンドウで確認する

macOS で Markdown 表示が点滅し、タブの切り替えで `QPlatformBackingStore::rhiFlush` が異常終了した事例があります。CAD の OpenGL と、WebEngine が内部で使う `QQuickWidget` の描画方式が競合し、`Failed to get a QRhi` が繰り返し出ていました。[Qt の画面合成の制約](https://doc.qt.io/qt-6/qquickwidget.html#graphics-api-support)を踏まえ、`prepare_preview()` でアプリ起動前に [Qt Quick のソフトウェア描画](https://doc.qt.io/qt-6/qtwebengine-features.html#force-use-of-software-rendering)を指定します。CAD ビューは OpenGL を使い続けます。

タブの再表示とツリーの同期では、本文・テーマ・参照する画像や計算結果とその状態が前回と同じなら、表示中のページを維持します。連続入力時は最後の編集から 300 ミリ秒待ってプレビューを更新します。

**実画面テスト限定**　ページの読込テストだけではウィンドウの合成を検証できません。[専用環境または明示的な許可を得たデスクトップ](testing-policy.md)でのみ、次のコマンドを実行します。

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \
  .venv/bin/python tests/report_display.py --desktop
```

[実画面の回帰テスト](../../tests/report_display.py) は独立した WATCAD で同梱の Cantilever Beam Report を開きます。レポートの数値と描画方式を確認し、CAD タブと 3 往復して表示が残ること、ページの再読込や描画方式の競合警告がないことを調べます。画素の確認はテスト用のプレビュー内で完結し、画像を保存しません。
