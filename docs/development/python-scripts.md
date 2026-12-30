[開発者向けガイド](README.md) · [操作例](../manual/python-scripts.md) · [片持ち梁の比較](../tutorials/python-cantilever.md) · [作図用 Python API](python-api/README.md)

# Python Script Editor の設計と検証

## 作図と技術計算の境界

| 入口 | 実行対象 | 文書との関係 |
|---|---|---|
| Tools > Python Console、WATCAD AI の Model | 登録済みの作図関数と検証済みの引数 | 加工履歴、コード履歴、Undo／Redo に連携 |
| Tools > Python Script Editor | 独立した Python プロセスで動く一時コード | 一時タブを作成。**Add to Tree…** で同じタブを文書に登録 |
| Insert > Python Script、ツリーの Open | 文書のスクリプトごとに 1 タブを使用 | **Apply** で文書に反映。コード変更だけなら形状の版、組立拘束、解析結果の有効性を維持 |

両者は行番号やエラー行の表示を共用します。作図用の入力検証が失敗しても、汎用 Python に処理を引き継ぎません。AI から汎用スクリプトを自動実行したり、エディタのコードや出力を自動送信したりする経路もありません。

## 統合タブ

[ScriptTabs](../../src/watcad/pyscript/tabs.py) が本体の [MdiWorkspace](../../src/watcad/mdi.py) にスクリプトのページを追加します。CAD 文書には正の番号、スクリプトには負の番号を使い、**Window** メニューとタブバーから同じページに移動できます。スクリプトを表示中は CAD の操作先をいったん外し、保存と終了を表示中のページに振り分けます。スクリプトは登録先文書の一部として保存するため、Save Management の独立した文書には数えません。

- [Editor](../../src/watcad/pyscript/editor.py) と [Output](../../src/watcad/pyscript/outputview.py) は同じタブの中で切り替えます。計算を開始・終了しても表示先は維持します。実行できるのはアプリ全体で 1 本です。別のタブからもステータスバーの **Stop** が使えます。
- **Output** は全文結果と選択実行の結果を分け、再実行中は直前の図に **Previous Run** を付けます。下段の **Console** には実行中のログを表示します。失敗・停止後も成功した結果を選び直せます。
- ツリーには保存対象の全文結果がある場合だけ **Python Output** を 1 行置きます。開くと同じタブの全文結果に戻ります。未反映の編集と保存済み入力の変更を区別し、**Update Required** の場合は親子の両方に黄色い渦巻きを付けます。入力中は前回の参照情報を使い、CAD モデルの変更時は同じ文書の各タブとツリーで取得した情報を共有します。

## スクリプトの実行フロー

実装は [pyscript パッケージ](../../src/watcad/pyscript/) にあります。

1. エディタで **Run** または **Run Selection** を押すと、コードの由来に応じて確認します。選択実行では共通の字下げを除き、元の行番号でエラー表示できるように先頭に改行を補います。
2. **Auto** は登録先の文書、一時コードでは **Document** で指定した文書の保存先を使います。白紙・未保存時はタブごとの一時フォルダを使います。作業フォルダは実行開始時に固定し、WATCAD 本体のカレントディレクトリは変更しません。
3. [Snapshot](../../src/watcad/pyscript/snapshot.py) が確定済みの文書から入力を取得します。[ScriptRunner](../../src/watcad/pyscript/runner.py) が別スレッドで実行ごとの一時領域に JSON と必要な数値配列を準備します。
4. Qt の QProcess から毎回 `sys.executable -I -u -X utf8 -m watcad.pyscript.worker` を起動します。UTF-8 ソースは標準入力へ送って閉じ、コマンドライン引数には含めません。
5. [Worker](../../src/watcad/pyscript/worker.py) は新規の `__main__` に [ScriptAPI](../../src/watcad/pyscript/api.py) のインスタンス `wcad` を用意します。標準出力・標準エラーはテキスト専用です。GUI では UTF-8 の文字境界に合わせて段階的に読み取り、上限超過時の省略を通知します。
6. 正常終了したときだけ図・公開値・アクセス記録の受け渡しを確定します。失敗や停止、新しい図がない場合は前回の図を区別して表示します。終了後に通信用ファイルを破棄します。

実行時間の上限は設けません。**Stop** は macOS で Worker 専用のプロセスグループに終了を要求し、応答しなければ強制終了します。別セッションに切り離された外部プロセスの停止や、ファイル変更の巻き戻しは保証できません。実行中のタブを閉じる場合は停止を確認します。

## 文書連携

### 配置と履歴

[ScriptLibrary](../../src/watcad/pyscript/library.py) が各文書でフォルダとスクリプトを管理します。親は文書直下、親フォルダ、または同じ文書のツリー要素を表す組です。参照先ファイルをたどりません。ツリーの表示位置を変えても、計算内容や作図順は変わりません。

| 保存先 | フォルダの親として使える識別子 | コード・フォルダのみ | 参照または Keep Results あり | レポートあり |
|---|---|---|---|---|
| [Part](../../src/watcad/storage.py) | 文書直下、Body、ShapeSet | 12 | 13 | 14 |
| [Product](../../src/watcad/productfile.py) | 文書直下、組立や部品の配置 ID | 2 | 3 | 4 |
| [Simulation](../../src/watcad/sim/storage.py) | 文書直下、ケース ID、Mesh ID、Results に対応するケース ID | 4 | 5 | 6 |

- 空フォルダを含め、項目があれば `python_folders` と `python_scripts` に保存します。Markdown の項目、画像、Capture View が 1 つでもあれば Python の有無にかかわらず右端の形式を使います。どちらもなければ機能に応じた従来の形式を使います。Simulation の解析定義や結果の版番号は、このファイル形式の版と独立です。
- UUID、親、順序、名前、説明、作成・更新日時を保持します。コードには全文、版、SHA-256 ダイジェストも記録します。読込時に内容の整合性、配置先、階層、重複やサイズを検査します。ダイジェストを実行許可には使いません。
- 編集時は `commit_scripts()` で文書の Undo／Redo に 1 操作として反映します。`scripts_only_step()` は履歴を戻す前にスクリプトやレポートに限った変更かを判定します。解析用の一時 Part は [prepare_save の include_scripts=False](../../src/watcad/sim/compute.py) で作ります。
- モデル側の親を消す操作では、配下のフォルダを文書直下へ移し、元の ID を保ちます。保存済みファイルの壊れた親参照は読込エラーです。コピーや複製では配下の項目に新しい ID を付けます。**As Result** はコードを含みません。解析ケースを複製するときは、共用する Mesh のコードを重複させません。

### エディタと保存

[Binding](../../src/watcad/pyscript/binding.py) は開いている履歴または解析文書とスクリプト ID を保持します。タブを切り替えても編集先は変わりません。登録先を閉じるときは、保存・破棄の確認後、配下のタブも閉じます。実行中のタブだけは一時コードとして残し、閉じた文書には書き戻しません。

[文書側の操作](../../src/watcad/pyscript/controller.py)が登録先の状態を確認し、[ツリー表示](../../src/watcad/pyscript/tree.py)と[ドラッグ操作](../../src/watcad/pyscript/drag.py)が文書別の行を共通の配置先に変換します。スクリプトだけを変更した場合は、CAD のツリー全体や 3D ビューを再構築せずに該当行を更新します。

**Insert > Python Script** は名前と配置先の確定時に空のスクリプトを追加します。登録先の保存時には、対象文書に属する全タブの未反映分を確認し、実行せずに反映します。**Run** は実行確認の後、Worker 起動前に全文を反映します。エラーや停止で反映済みの変更を取り消しません。**Run Selection** では反映せず、文書の保存時には未反映の全文が対象です。作業フォルダと実行許可は文書に保存しません。

## 読み取り専用 API

登録済みのスクリプトは、その登録先と参照モデルを読み取ります。一時コードは作成時の文書を固定し、**Document** で変更できます。`wcad.refs["beam"]` のように要素を別名で取得できます。実際に使えるプロパティは **References > Insert Property…** で確認します。コレクションと要素接続番号は 0 始まりです。

### 設計データ

[models.py](../../src/watcad/pyscript/models.py) は確定形状と既存の計測処理を使います。スクリプトの配置位置にかかわらず、Body の最終状態を提供します。

| 対象 | プロパティの例 |
|---|---|
| `wcad.part` | `bodies`、`features`、`sketches`、`groups`、`geometries`、`measures`、`material` |
| Part・Body | `bounds_mm` は最小点と最大点の 2×3 配列。`density_kg_m3`、`provisional_density` も取得可能 |
| Part・Body・組立・配置 | `volume_mm3`、`surface_area_mm2`、`mass_kg`、`center_of_gravity_mm`、`inertia_kg_mm2`、`principal_moments_kg_mm2` |
| 加工 | Pad／Pocket の `limit` と長さ指定時の `length_mm`、Shaft の `angle_deg`、Edge Fillet の `radius_mm` など |
| スケッチ | `dimensions` の各項目に `kind`、`reference`、`value_mm` または `value_deg` |
| ShapeSet・計測 | `geometries` の線の `length_mm`、点の `point_mm`、面の `area_mm2` など。保存済み計測は `values.distance_mm` など |
| `wcad.product` | `children` は直下の配置、`occurrences` は下位を含む配置一覧。配置の `transform` はローカルから最上位組立への 4×4 行列で、並進は mm |

Part の物性は Measure Inertia と同じ扱いです。ブーリアン工具の重複を除き、非表示を含む独立した Body を合算します。材料未設定時は仮密度 1,000 kg/m³ を使い、`provisional_density` が真になります。未設定の `material` を要求するとエラーになります。

組立では同じ部品も配置ごとに数えます。重心と重心まわりの慣性テンソルは組立座標で返します。各配置の `local_center_of_gravity_mm`、`local_inertia_kg_mm2` は配置のローカル座標表現です。参照切れや更新待ちのため合計できない場合は物性値の取得時にエラーを返します。

### 解析データ

[simulation.py](../../src/watcad/pyscript/simulation.py) が現在の Part と解析ケースを照合します。Simulation では `wcad.part` から参照元の Part を取得できます。静解析の対象は PartBody です。

| 取得例 | 内容 |
|---|---|
| `wcad.sim` | `studies`、`active_study`、`meshes`、`face_groups` |
| `study = wcad.refs["study"]` | `status`、`mesh`、`loads`、`restraints`、`probes`、`paths` |
| `study.material` | ケースで上書きした材料を優先。`young_modulus_mpa` は MPa、`density_kg_m3` は kg/m³、`poisson_ratio` は無次元 |
| 荷重・拘束 | 分布力の合計 `vector_N`、圧力 `pressure_MPa`、重力加速度 `vector_m_s2`、指定変位 `vector_mm` など |
| `result = study.result` | 最新の解析のみ。`max_displacement_mm`、`max_von_mises_mpa`、合計反力 `reaction_N`、合計反力モーメント `reaction_moment_Nmm` など |

**Include Numerical Data** を有効にしたケースで `result.arrays` の NumPy 配列を利用できます。N は節点数、M は要素数です。解析結果のキーは大文字と小文字を区別します。

| キー | 形状・単位 |
|---|---|
| `nodes`、`displacement_mm` | N×3、節点の初期座標と変位、mm |
| `reaction_N`、`load_N` | N×3、節点反力と節点荷重、N |
| `tetra4` または `tetra10` | M×4 または M×10、要素ごとの節点番号 |
| `stress_MPa` | M×6、要素中心の xx、yy、zz、xy、yz、zx、MPa |
| `stress_xx_corners_MPa` | M×4、各四面体の頂点で評価した xx 成分、MPa |
| `von_mises_MPa` | M、要素中心のミーゼス応力、MPa |

`result.centroids()` は要素中心、`result.probe((x, y, z))` は 1 点、`result.path.line(start, end, samples=101).evaluate("displacement_z")` は直線上の表を返します。経路には `points`、`arc`、`circle` も使えます。保存済み Probe／Path の参照は `.evaluate()` で表を返します。

変形前の座標を mm で指定します。変位は mm、応力・主応力は MPa、ひずみは mm/mm です。せん断ひずみはテンソル成分です。[Probe・Path](../../src/watcad/sim/probe.py) の既定値では隣接する要素から補間したテンソルを平均して主応力等を求めます。要素中心値と補間値を区別し、範囲外を `valid` で確認します。

## 参照と結果の更新判定

- [References](../../src/watcad/pyscript/references.py) は別名に要素種別と永続 ID、外部文書の識別情報、必要に応じて組立の配置経路や数値データの利用設定を対応付けます。名前による自動再接続は行いません。**Rebind…** で対象を選び直せます。
- Worker は実際にアクセスしたプロパティ、配列を使用した解析結果の版、列挙した項目の順序などを記録します。読取箇所が多すぎる場合は入力全体を更新判定に使います。コードの変更、読み取った値の変更、解析結果の更新時は **Update Required** を表示します。無関係なケースを編集しても、使用したケースの条件と結果が変わらなければ更新は不要です。
- **Broken Reference** は登録先の消失などで参照が解決できない状態、**Environment Mismatch** は計算時と Python・OS・WATCAD・ライブラリなどの版が異なる状態です。外部ファイル、ネットワーク、乱数など Python コードの全入力は追跡できません。自動再実行、他のスクリプトの結果参照、モデルへの書き戻しは行いません。

## 結果の保存

`wcad.publish(name, value, unit="", *, key=None)` で **Values** に一意な名前・有限のスカラー値・表示単位を追加できます。単位変換は呼び出し側で行います。**Keep Results** は初期状態でオフです。オンなら直近の正常な全文実行 1 回分を対象にします。選択実行、失敗、停止では保存済み結果を上書きしません。オフにして反映すると文書の保存対象から結果を除きます。スクリプトの複製では設定を残して結果を除外します。

`wcad.publish_image(image, *, name=None)` は高さ×幅×3 または 4 の NumPy 配列を受け付けます。RGB／RGBA の各成分は `uint8` または 0～1 の有限な浮動小数点数です。Matplotlib の `plt.show()` と同じ出力列・容量制限を使います。終了時に未表示の Figure を取り込み、既存の RGBA 形式で保存します。

[Markdown での参照](../manual/reports.md#python-の結果を参照する) には、スカラーの `key`（128 文字以内の識別子）と図の `name`（UTF-8 で 256 バイト以内）を使えます。キーは実行ごとに一意とし、図名は Matplotlib と NumPy の両方を通して一意にします。`wcad.publish_figure(fig, *, name=None)` は指定した Figure を描画後に閉じ、終了時の重複出力を防ぎます。

[レポートの描画と HTML 書き出し](report-rendering.md) は登録先の文書に保持された全文実行結果を参照します。**Global Update** や **Local Update** で Python を実行するには、別途 **Run Once** での承認が必要です。

[SQLite の保存処理](../../src/watcad/pyscript/persistence.py) は以下のデータを個別に検証します。新形式はコード以外のデータが必要なときだけ選びます。

| テーブル | 保持するもの |
|---|---|
| `python_references` | 参照別名、対象キー、文書識別情報、数値データの利用設定 |
| `python_results` | 出力、実行時刻・所要時間・環境、参照文書・実際の読取箇所・入力の検証値。新規実行では `run_id`、名前付き出力があれば `outputs` にキー・図名から各出力の 0 始まりの位置への対応も保持 |
| `python_values` | 名前、数値、単位、順序 |
| `python_plots`、`python_plot_chunks` | 画像寸法、SHA-256、1 MiB ごとに圧縮した RGBA データ |

### データ量の上限

| 対象 | 上限 |
|---|---|
| スクリプト 1 本 | コード 1 MiB、参照 1,024 件 |
| 数値配列の転送 | 1 配列 64 MiB、1 ケース合計 256 MiB |
| 実行 1 回の結果 | 数値 4,096 件、出力 1 MiB、メタデータ 4 MiB |
| 実行 1 回の図 | 10 枚、各辺 4,096 px、RGBA 合計 64 MiB |
| 文書内の参照・結果 | 文字情報 64 MiB、参照・結果・数値の合計 250,000 行、展開した画像 256 MiB |
| Part・Product | Part 形式 13・Product 形式 3 まではファイル全体で各 64 MiB。形式 14・4 はモデルなどの基本データが各 64 MiB まで。Python とレポートには独立した上限を適用 |

## 安全性とデータの受け渡し

> [!WARNING]
> プロセス分離と Python の `-I` はセキュリティサンドボックスではありません。Worker は利用者の OS 権限でファイルやネットワークにアクセスできます。作業フォルダの設定は相対パスの基準だけを決めます。

- [RunPolicy](../../src/watcad/pyscript/security.py) は手入力の初回に確認します。同じセッションで手入力して登録したものは、登録先のオブジェクト、ID、コード、参照設定が一致する範囲で区別します。再読込、コピー、取込、貼り付けを含むコードには毎回 **Run Once** を要求します。ファイルの内容を根拠に信頼を付与しません。
- 環境変数は必要な項目を選んで渡し、AI のトークンは渡しません。BLAS や OpenMP のスレッド数は初期値を 1 にします。Worker に Qt の画面や編集中の CAD オブジェクトを公開しません。
- 数値配列は選んだケースだけを `.npy` に書き、Worker から読み取り専用でメモリマップします。同一メッシュの幾何配列は可能な場合に共有します。要約値だけを使うときは FEM 配列の展開を省きます。
- 解析、作図、汎用 Python の実行経路を分けます。汎用 Python の戻り値には固定長の状態情報、公開値とアクセス記録の JSON、[Agg で生成した RGBA 画像](../../src/watcad/pyscript/figures.py) を使います。標準出力に書かれた命令や pickle を処理しません。
- 通信用ディレクトリと **Working Folder** を分け、親が決めたファイル名だけを読みます。リンク・通常ファイル以外の入力・長さの不一致を拒否します。画像は寸法、枚数、合計サイズを検証し、独立した QImage として保持します。
- Matplotlib は初めて図を作るときに Agg の描画処理を読み込みます。フォントキャッシュは実行ごとの通信用データとは分け、同じエディタの次回実行に利用します。

## 変更時の確認

[テスト方針](testing-policy.md#変更影響分析) に沿って次の中から選びます。テストには専用の一時フォルダと模擬データを使います。

| 対象 | 優先テスト | 確認内容 |
|---|---|---|
| 由来・確認 | `test_pyscript_security.py` | 手入力と外部コードの判定、確認の維持 |
| プロセス・実行 | `test_pyscript_worker.py`、`test_pyscript_runner.py` | NumPy／SciPy、例外行、無限ループと子プロセスの停止、異常終了と再開、出力制限 |
| 画像 | `test_pyscript_plots.py`、`test_pyscript_outputview.py` | NumPy 画像、複数 Figure、不正なデータの拒否、前回表示、拡大・パン・PNG 保存 |
| 編集とアプリ連携 | `test_pyscript_code.py`、`test_pyscript_editor.py`、`test_pyscript_tabs.py` | 同時実行の制限、ショートカット、選択範囲、貼り付け、作業フォルダ、親文書とタブの終了 |
| 文書とエディタ | `test_pyscript_library.py`、`test_pyscript_controller.py`、`test_pyscript_files.py` | 文書間のコピー、登録と再読込、保存時の反映と取消、実行確認、タブの切替 |
| ツリーの移動 | `test_pyscript_drag.py` | 3 文書のドラッグ操作、並べ替え、入れ子と循環防止、CAD 要素の配置境界 |
| 部品の保存と複製 | `test_pyscript_part.py` | 形状版の維持、旧形式、階層の複製と削除、解析用コピーからの除外 |
| 組立と解析 | `test_pyscript_product_sim.py`、`test_productfile.py`、`test_sim_storage.py`、`test_sim_pair.py` | 配置ごとの保存、共有 Mesh、Results、Undo／Redo、壊れた参照と不整合の拒否 |
| 設計情報・解析データ | `test_pyscript_models.py`、`test_pyscript_simulation.py` | 材料、配置と慣性、最新性、配列の転送と補間値の照合 |
| スクリプトの保存 | `test_pyscript_persistence.py` | 3 形式の再読込、複製、破損・容量超過の拒否 |
| 実行と更新の連携 | `test_pyscript_workflow.py` | 梁サンプルの閲覧・再実行、履歴による更新判定、参照再指定、一時コードからの結果登録 |
| 作図用 Console の回帰 | `test_cadscript.py`、`test_codehistory.py` | 作図命令の範囲、コードと加工の関連付け |

画像出力とタブの Qt テストは、実画面を使わずに `offscreen` を確認し、保存ダイアログを置き換えます。ほかの Qt テストは[画面を使うテストの実行条件](testing-policy.md#画面を使うテスト)を個別に確認してください。

[梁の比較スクリプト](../../tools/beam_deflection_comparison.py) は、同梱の 100 N・50 N の両ケースに対し、梁の中心線を外形から求めて FEM と理論値を比較します。既存の [梁の検証](../tutorials/analysis-cantilever.md) と同じ先端中央の Z 変位を照合します。
