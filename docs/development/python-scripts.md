[開発者向けガイド](README.md) · [操作例](../manual/python-scripts.md) · [作図用 Python API](python-api/README.md)

# Python Script Editor の設計と検証

## 作図と技術計算の境界

| 入口 | 実行対象 | 文書との関係 |
|---|---|---|
| Tools > Python Console、WATCAD AI の Model | 登録済みの作図関数と検証済みの引数 | 加工履歴、コード履歴、Undo／Redo に連携 |
| Tools > Python Script Editor | 独立した Python プロセスで動く一時コード | アプリ全体で 1 ウィンドウ。**Add to Tree…** で登録先を指定できる |
| Insert > Python Script、ツリーの Open | 同じエディタで文書のコードを編集・実行 | **Apply** で文書に反映。コード変更だけなら形状の版、組立拘束、解析結果の有効性を維持 |

両者は行番号やエラー行の表示を共用します。作図用の入力検証が失敗しても、汎用 Python に処理を引き継ぎません。AI から汎用スクリプトを自動実行したり、エディタのコードや出力を自動送信したりする経路もありません。

## スクリプトの実行フロー

実装は [pyscript パッケージ](../../src/watcad/pyscript/) にあります。

1. エディタで **Run** または **Run Selection** を押すと、コードの由来に応じて確認します。選択実行では共通の字下げを除き、元の行番号でエラー表示できるように先頭に改行を補います。
2. **Auto** は登録先の文書、一時コードでは表示中の文書の保存先を使います。白紙・未保存時はアプリ共用の一時フォルダを使います。作業フォルダは実行開始時に固定し、WATCAD 本体のカレントディレクトリは変更しません。
3. [ScriptRunner](../../src/watcad/pyscript/runner.py) が Qt の QProcess で毎回 `sys.executable -I -u -X utf8 -m watcad.pyscript.worker` を起動します。UTF-8 ソースは標準入力へ送って閉じ、コマンドライン引数には含めません。
4. [Worker](../../src/watcad/pyscript/worker.py) が新規の `__main__` で計算します。標準出力・標準エラーはテキスト専用です。GUI 側では UTF-8 の文字境界に対応して段階的に読み取り、上限超過時の省略を通知します。
5. 正常終了したときだけ図の受け渡しを確定します。失敗や停止、新しい図がない場合は前回の図を残します。Worker の終了後に通信用ファイルを破棄します。

実行時間の上限は設けません。**Stop** は macOS で Worker 専用のプロセスグループに終了を要求し、応答しなければ強制終了します。別セッションに切り離された外部プロセスの停止や、ファイル変更の巻き戻しは保証できません。エディタを非表示にしても本体下部から停止できます。

## Phase 2 の文書連携

### 配置と履歴

[ScriptLibrary](../../src/watcad/pyscript/library.py) が各文書でフォルダとスクリプトを管理します。親は文書直下、親フォルダ、または同じ文書のツリー要素を表す組です。参照先ファイルをたどりません。ツリーの表示位置を変えても、計算内容や作図順は変わりません。

| 保存先 | フォルダの親として使える識別子 | スクリプトを含む SQLite の形式 |
|---|---|---|
| [Part](../../src/watcad/storage.py) | 文書直下、Body、ShapeSet | 12 |
| [Product](../../src/watcad/productfile.py) | 文書直下、組立や部品の配置 ID | 2 |
| [Simulation](../../src/watcad/sim/storage.py) | 文書直下、ケース ID、Mesh ID、Results に対応するケース ID | 4 |

- 空フォルダを含め、項目があれば `python_folders` と `python_scripts` の 2 テーブルに保存します。項目がなければ機能に応じた従来の形式を使います。Simulation の解析定義や結果の版番号は、このファイル形式の版と独立です。
- UUID、親、順序、名前、説明、作成・更新日時を保持します。コードには全文、版、SHA-256 ダイジェストも記録します。読込時に内容の整合性、配置先、階層、重複やサイズを検査します。ダイジェストを実行許可には使いません。
- 編集時は `commit_scripts()` で文書の Undo／Redo に 1 操作として反映します。`scripts_only_step()` は履歴を戻す前にスクリプトだけの変更かを判定します。解析用の一時 Part は [prepare_save の include_scripts=False](../../src/watcad/sim/compute.py) で作ります。
- モデル側の親を消す操作では、配下のフォルダを文書直下へ移し、元の ID を保ちます。保存済みファイルの壊れた親参照は読込エラーです。コピーや複製では配下の項目に新しい ID を付けます。**As Result** はコードを含みません。解析ケースを複製するときは、共用する Mesh のコードを重複させません。

### エディタと保存

[Binding](../../src/watcad/pyscript/binding.py) は開いている履歴または解析文書とスクリプト ID を保持します。タブを切り替えても編集先は変わりません。登録先を閉じるときは、保存・破棄の処理を経て関連付けを外し、実行中の処理とエディタの内容を保持します。

[文書側の操作](../../src/watcad/pyscript/controller.py)が登録先の状態を確認し、[ツリー表示](../../src/watcad/pyscript/tree.py)と[ドラッグ操作](../../src/watcad/pyscript/drag.py)が文書別の行を共通の配置先に変換します。スクリプトだけを変更した場合は、CAD のツリー全体や 3D ビューを再構築せずに該当行を更新します。

**Insert > Python Script** の下書きは、最初の **Apply**、全文の **Run**、または登録先の保存で内容がある場合に追加します。**Run** は実行確認の後、Worker 起動前に全文を反映します。エラーや停止で反映済みの変更を取り消しません。**Run Selection** では反映せず、文書の保存時には未反映の全文が対象です。出力、図、作業フォルダ、実行許可は文書に保存しません。

## 安全性とデータの受け渡し

> [!WARNING]
> プロセス分離と Python の `-I` はセキュリティサンドボックスではありません。Worker は利用者の OS 権限でファイルやネットワークにアクセスできます。作業フォルダの設定は相対パスの基準だけを決めます。

- [RunPolicy](../../src/watcad/pyscript/security.py) は手入力の初回に確認します。同じセッションで手入力して登録したものは、登録先のオブジェクト、ID、コードが一致する範囲で区別します。再読込、コピー、取込、貼り付けを含むコードには毎回 **Run Once** を要求します。ファイルの内容を根拠に信頼を付与しません。
- 環境変数は必要な項目を選んで渡し、AI のトークンは渡しません。BLAS や OpenMP のスレッド数は初期値を 1 にします。Worker に Qt の画面や編集中の CAD オブジェクトを公開しません。
- 解析、作図、汎用 Python の実行経路を分けます。汎用 Python の戻り値には固定長の状態情報と [Agg で生成した RGBA 画像](../../src/watcad/pyscript/figures.py) を使います。標準出力に書かれた命令や pickle を処理しません。
- 通信用ディレクトリと **Working Folder** を分け、親が決めたファイル名だけを読みます。リンク・通常ファイル以外の入力・長さの不一致を拒否します。画像は寸法、枚数、合計サイズを検証し、独立した QImage として保持します。
- Matplotlib は初めて図を作るときに Agg の描画処理を読み込みます。フォントキャッシュは実行ごとの通信用データとは分け、同じエディタの次回実行に利用します。

## 変更時の確認

[テスト方針](testing-policy.md#変更影響分析) に沿って次の中から選びます。テストには専用の一時フォルダと模擬データを使います。

| 対象 | 優先テスト | 確認内容 |
|---|---|---|
| 由来・確認 | `test_pyscript_security.py` | 手入力と外部コードの判定、確認の維持 |
| プロセス・実行 | `test_pyscript_worker.py`、`test_pyscript_runner.py` | NumPy／SciPy、例外行、無限ループと子プロセスの停止、異常終了と再開、出力制限 |
| 画像 | `test_pyscript_plots.py` | 複数 Figure、不正なデータの拒否、前回表示、拡大・パン・PNG 保存 |
| 編集とアプリ連携 | `test_pyscript_code.py`、`test_pyscript_editor.py` | ショートカット、選択範囲、貼り付け、作業フォルダ、ウィンドウの状態 |
| 文書とエディタ | `test_pyscript_library.py`、`test_pyscript_controller.py`、`test_pyscript_files.py` | 文書間のコピー、登録と再読込、保存時の反映と取消、実行確認、タブの切替 |
| ツリーの移動 | `test_pyscript_drag.py` | 3 文書のドラッグ操作、並べ替え、入れ子と循環防止、CAD 要素の配置境界 |
| 部品の保存と複製 | `test_pyscript_part.py` | 形状版の維持、旧形式、階層の複製と削除、解析用コピーからの除外 |
| 組立と解析 | `test_pyscript_product_sim.py`、`test_productfile.py`、`test_sim_storage.py`、`test_sim_pair.py` | 配置ごとの保存、共有 Mesh、Results、Undo／Redo、壊れた参照と不整合の拒否 |
| 作図用 Console の回帰 | `test_cadscript.py`、`test_codehistory.py` | 作図命令の範囲、コードと加工の関連付け |

画像テストの Qt 操作は、専用の子プロセスで `offscreen` を確認し、保存ダイアログを置き換えます。ほかの Qt テストは[画面を使うテストの実行条件](testing-policy.md#画面を使うテスト)を個別に確認してください。

## 今後の拡張案

| 計画 | 内容 |
|---|---|
| Phase 3 | 保存した ID による参照、計算時点の読み取り専用データ、Probe・Path 連携 |
| Phase 4 | [片持ち梁](../tutorials/analysis-cantilever.md)の理論たわみと FEM の比較、古い結果の識別と任意保存 |
