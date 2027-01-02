[← テスト方針](testing-policy.md) · [開発者向けガイド](README.md) · [検証記録 →](verification.md)

# テストと計測

[テスト方針](testing-policy.md)の[変更影響分析（TIA）](testing-policy.md#変更影響分析)で対象を選びます。以下はリポジトリ直下で使うコマンドの例です。必要な行だけ実行します。

- [環境を準備する](#環境を準備する)
- [日常の変更を画面なしで確認する](#日常の変更を画面なしで確認する)
- [PyPI 公開時の検査と記録](pypi-release.md)
- [識別子と Part の往復試験](compatibility.md) · [各 OS での検証](github-actions.md)
- [CAD の画像と計測レポートを作る](#画像と計測レポートを作る)
- [静解析の対象を絞る](#静解析の回帰テスト)
- [オフスクリーンで確認する](#オフスクリーンで確認する)
- [数値検証とカーネルの検証](#数値検証とカーネルの検証)
- [実画面を使うテスト](#実画面を使うテスト)
- [サンプルと画像の再生成](#サンプルと画像の再生成)
- [つまずいたとき](#つまずいたとき)

> [!IMPORTANT]
> ユーザーの Mac で実画面を使うテスト、ベンチマーク、撮影を行うには、ユーザーの明示的な許可が必要です。画面が開く可能性があり、オフスクリーン動作を確認できていない場合も同じ扱いです。実行中の WATCAD や作業中のファイルには触れません。

## 環境を準備する

[ビルドと更新](build.md)に従い、Apple Silicon Mac、Python 3.12、uv、CMake、指定版の USD BRep を準備します。標準構成で GUI・静解析・テスト用の依存を用意します。`uv sync` はプロジェクトの `.venv` を変更します。使用中の環境を切り替える場合は別の作業コピーを使います。

```sh
uv sync --locked
```

[pyproject.toml](../../pyproject.toml) の開発用依存に pytest が含まれます。準備済みの環境では `.venv/bin/python -m pytest` と `.venv/bin/watcad` を直接使います。C++ や CMake を変更した場合は[ネイティブ拡張を再ビルド](build.md#ネイティブ拡張を再ビルドする)します。

## 日常の変更を画面なしで確認する

まず `git status --short`、`git diff`、`git diff --cached` で変更を確認し、未追跡のファイルは中身も読みます。文書だけなら、次の項目を静的に確認します。

- 変更したページからの相対リンク、見出し、画像が存在し、新しい読者も Git で取得できるか。
- コマンドの引数、実装ファイル、テスト名が現行のソースと一致するか。将来の機能にその旨が明記されているか。
- `git diff --check` と `git diff --cached --check` が空白の問題を報告していないか。未追跡のファイルは別途確認する。

コード変更時は、対象モジュールと参照先からテストファイルまたは `ファイル名::テスト名` を選びます。例えば、起動引数を変えたときの軽量なスモークテストには下記の `test_cli.py` を使えます。実際のウィンドウ表示はこの検査の範囲外です。

### 画面操作のロジックと理論式

```sh
# CLI の引数と起動先。画面起動はテスト用の関数に差し替える
.venv/bin/python -m pytest -q tests/test_cli.py
# マウス操作の状態遷移
.venv/bin/python -m pytest -q tests/test_navigation.py
# AI の会話履歴・利用状況の集計。実アカウントへの接続は不要
.venv/bin/python -m pytest -q tests/test_ai_session.py tests/test_ai_usage.py
# 梁と円孔板の理論解だけを確認する。FEM の求解は行わない
.venv/bin/python -m pytest -q tests/test_structural_verification.py::test_cantilever_reference tests/test_structural_verification.py::test_kirsch_free_hole_edge_and_far_field
```

### 実カーネル・文書の結合テスト

```sh
# SMLib による形状生成と別プロセスでの再読込
.venv/bin/python -m pytest -q tests/test_geometry.py
# スケッチの拘束、画面投影、吸着とモデルへの反映
.venv/bin/python -m pytest -q tests/test_sketch.py tests/test_sketchprojection.py tests/test_smartpick.py
# 複数文書の保存計画と SQLite の読み書き
.venv/bin/python -m pytest -q tests/test_saveplan.py tests/test_storage_io.py
# Part の保存と履歴の復元
.venv/bin/python -m pytest -q tests/test_partfile.py
# 組立ツリー、ファイル、参照先の解決、拘束計算
.venv/bin/python -m pytest -q tests/test_product_model.py tests/test_productfile.py tests/test_product_links.py tests/test_assembly.py
# 同梱部品と組立の独立コピー、羽根車、円形パターン
.venv/bin/python -m pytest -q tests/test_samples.py tests/test_fan_samples.py tests/test_circular_pattern.py
# ShapeSet の再計算範囲
.venv/bin/python -m pytest -q tests/test_shapeset_fast_paths.py tests/test_geometry_incremental.py
# Python 作図コマンドとコード履歴
.venv/bin/python -m pytest -q tests/test_cadscript.py tests/test_codehistory.py
```

ShapeSet の 16 コマンドでは既存ソリッドを再利用し、全履歴を再計算した場合と結果が一致するかを調べます。形状の編集時は、その要素と依存先を更新します。後続のソリッドやスケッチに影響し得る変更や、計算済みの形状がメモリに残っていない場合は全履歴を再計算します。

pytest の一時ファイルには `tmp_path` などを使います。レポートやキャプチャは Git 管理外の `.local/` 以下で実行ごとに専用の出力先を用意し、既存の成果物を保護します。

## 画像と計測レポートを作る

```sh
.venv/bin/watcad verify --output .local/m1
```

問題名を省略した `watcad verify` は CAD の 3 形状を検査します。画像は Matplotlib の Agg バックエンドで生成します。GUI 依存は不要です。

最後に表示される `report.html` は、必要なときに手元のブラウザで閲覧できます。
レポートには斜視図・上面図・高さ 5 mm の断面図が各3枚、計9枚埋め込まれ、オフラインで比較できます。

| 対象 | 穴の中心 (mm) | 理論体積 (mm³) |
|---|---|---:|
| 100 × 60 × 10 mm の板 | 穴なし | 60,000 |
| 直径 6 mm の貫通穴1個 | (10, 10) | 約 59,717.257 |
| 直径 6 mm の貫通穴4個 | X = 10, 90 と Y = 10, 50 の組み合わせ | 約 58,869.027 |

- 各ケースが `PASS` となり、終了コードが 0 なら全ケースに合格です。1穴だけ重心が板の中央からずれます。体積、重心、外形、形状の妥当性、保存復元の詳細は [M1](../m1-verification.md) を参照してください。
- 実行ごとに出力先に日時付きのサブフォルダができます。失敗時は終了コード 1 と `measurements.json` で対象を特定します。比較用の PNG、メッシュの `.npz`、SMLib の実形状の `.smb` も同じ場所に保存します。
- `verify` の対象は上の3例です。自作の部品は GUI の [Properties](../manual/history.md) で計測します。加工履歴の編集には [`.watPart`](../manual/files.md) を使用します。

## 静解析の回帰テスト

対象に応じて次の行を選びます。条件や結果の保存・読込と数値処理を先に調べ、実際にメッシュ生成や求解が必要なときに範囲を広げます。

```sh
# Part と Simulation の対応、面の追従、解析文書の保存
.venv/bin/python -m pytest -q tests/test_sim_document.py tests/test_sim_faces.py tests/test_sim_storage.py tests/test_sim_pair.py
# 解析結果の Probe・Path と設定の保存
.venv/bin/python -m pytest -q tests/test_sim_probe.py tests/test_sim_evaluations.py::test_annotations_round_trip
# 梁の 3 段階の同梱データ、別名保存、教材とコード・文例の一致
.venv/bin/python -m pytest -q tests/test_sim_beam_samples.py
# CLI・Python API、解析プロセスとの受け渡し
.venv/bin/python -m pytest -q tests/test_sim_pipeline.py
# メッシュの仕様、生成、局所サイズと品質
.venv/bin/python -m pytest -q tests/test_sim_specifications.py tests/test_sim_meshing.py tests/test_sim_mesh_controls.py
# 四面体の履歴復元、保存済みの円孔板の再求解、非表示ツリー、計算キュー
QT_QPA_PLATFORM=offscreen OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 \
  .venv/bin/python -m pytest -q tests/test_sim_tet_history.py tests/test_sim_tet_history_conditions.py \
  tests/test_sim_tet_history_tree.py tests/test_sim_compute.py
# 特定のパッチテスト
.venv/bin/python -m pytest -q tests/test_sim_solver.py::test_displacement_patch_and_stress_tensor
# ソルバー、要素、位置依存の荷重に変更が及ぶ場合
.venv/bin/python -m pytest -q tests/test_sim_solver.py tests/test_sim_elements.py tests/test_sim_spatial_loads.py
```

ソルバーのテストは拘束不足、圧力の向き、重力、反力などを扱います。[メッシュ設定](../manual/sim-mesh.md)では 4 穴プレートでの分割数、局所サイズ、曲面との偏差、直辺と曲辺の境界荷重、旧形式の読込、共有メッシュの複製と再利用を確認します。

Gmsh の [4.15.2 配布版](https://pypi.org/project/gmsh/4.15.2/) は GPLv2+ です。Gmsh は標準インストール時に外部依存として取得し、WATCAD の wheel には同梱しません。[Gmsh の配布条件](https://gmsh.info/doc/texinfo/gmsh.html#Copyright-and-credits)はバイナリ配布前にも確認してください。

## オフスクリーンで確認する

[既存の測定記録](../../AI_INTEGRATION.md#送信本文のサイズをオフラインで比較する)がある Model パネルの 1 件を指定します。Qt の設定はこのコマンドの実行中だけに限定します。OS や描画環境が変わり画面非表示を保証できない場合は、専用環境で再確認します。

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -s tests/test_ai_model.py::test_compact_reference_reduces_rendered_request_bytes
```

このテストは認証と通信を模擬し、命令説明の違いによる送信本文のバイト数を比較します。ほかのテストへの適用は[画面を使うテストの方針](testing-policy.md#画面を使うテスト)に従います。`tests/test_sim_scene_plot.py` は PyVista に `off_screen=True` を指定していますが、対象環境で画面非表示を確認するまでは実画面扱いです。`tests/test_mdi.py` の実 OpenGL 検証は Qt の offscreen / minimal でスキップされます。

### 動画の出力と経路の保存

コーデックの検査では Qt のイベントループを単独で使います。後の Qt ウィジェットの検査とはプロセスを分けます。実行環境に `ffprobe` があれば MP4 の復号とコマ数も照合します。

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_video_encoder.py
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_video_timeline.py tests/test_video_storage.py tests/test_video_tree.py tests/test_video_panel.py
```

## 数値検証とカーネルの検証

### 目的に合わせてコマンドを選ぶ

| コマンド | 対象と判定 | 主な出力 |
|---|---|---|
| `watcad verify` | CAD の板 3 形状。体積、重心、保存復元など | `measurements.json`、`report.html` |
| `watcad sim verify` | [梁と 4 穴プレートの静解析](../manual/simulation.md)。従来の回帰検証 | `verification.json`、`report.html` |
| `watcad verify all --quick` | 梁と円孔板の小規模な実計算。成功時は `QUICK OK` | `summary.json`、`report.html`、各種 CSV |
| `watcad verify all --full` | 同じ標準問題でメッシュ収束と正式な精度基準を確認 | 同上 |
| `watcad verify kinematics --quick` / `--full` | [剛体運動学](mechanism-analysis.md) 16 件。Full で 3 条件を正式判定 | HTML、入力と結果の JSON、比較と履歴の CSV |
| `python -m pytest -q` | GUI を含む pytest の全収集対象。実画面の許可が必要 | pytest の実行結果 |

構造解析の Full は標準問題の数値検証です。全回帰の完了を報告する際は、pytest の対象外を含む必要な検証と未実行項目を[方針](testing-policy.md)に沿って確認します。

### 機構解析の数値検証

開発版の [Kinematics](../manual/kinematics.md) の数値検証は GUI とメッシュ生成を使いません。日常の変更では関連するファイルを選び、数値計算の変更では Full も実行します。`verify all` は従来どおり構造解析の標準問題を扱います。

```sh
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m pytest -q tests/test_mechanism_model.py tests/test_mechanism_solver.py tests/test_mechanism_oracles.py tests/test_mechanism_verification.py
.venv/bin/watcad verify kinematics --quick
.venv/bin/watcad verify kinematics --full
```

Full は全例の理論値、共通時刻の変化、内部ステップの拘束を検査します。KIN-016 は死点での駆動特異性を検出して合格します。終了コードは成功 0、計算・判定失敗 1、キャンセルファイルによる停止 130 です。Quick や途中で止めた試験の正式判定は `NOT RUN` です。

変更箇所に応じて、Product 連携とケース編集、時刻歴の保存・再読込と別名保存も確認します。後半の 2 行は GUI 依存を導入した環境で Qt を非表示にして実行します。再生中の姿勢と停止後の復元、Python Scripts から Markdown への出力を確認できます。実画面でのマウス選択、OpenGL 描画やダイアログ配置の確認は含みません。

```sh
.venv/bin/python -m pytest -q tests/test_mechanism_product.py tests/test_mechanism_session.py
.venv/bin/python -m pytest -q tests/test_mechanism_codec.py tests/test_mechanism_storage.py
QT_QPA_PLATFORM=offscreen PYVISTA_OFF_SCREEN=true .venv/bin/python -m pytest -q tests/test_mechanism_dialogs.py tests/test_mechanism_setup.py tests/test_mechanism_workbench.py
QT_QPA_PLATFORM=offscreen PYVISTA_OFF_SCREEN=true MPLBACKEND=Agg .venv/bin/python -m pytest -q tests/test_mechanism_playback.py tests/test_mechanism_scripts.py
```

同梱の機構解析は、保存した全コマと回転数を半分にした再計算結果を理論式に照らします。2 行目は実際のサンプルを一時ディレクトリにコピーし、Qt を非表示にしてカードからの読込、コマ送り、原本の保護、初回保存と移動後の再読込を検査します。3D ビューはテスト用の代替を使います。

```sh
.venv/bin/python -m pytest -q tests/test_mechanism_samples.py tests/test_rendering.py
QT_QPA_PLATFORM=offscreen PYVISTA_OFF_SCREEN=true .venv/bin/python -m pytest -q tests/test_mechanism_sample_open.py
```

### 実計算と収束比較

負荷の高い処理は 1 件ずつ実行し、自由度の上限 180,000 を維持します。以下の環境変数は各コマンドでの BLAS・OpenMP の並列数を抑える例です。

```sh
# 梁と 4 穴プレート
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/watcad sim verify --output .local/verification/static
# 梁と円孔板の Quick。対象を限定する場合は all を cantilever または kirsch に変更
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/watcad verify all --quick --output .local/verification/structural-quick
```

次の 2 行は、収束処理に関わる変更や Nightly、リリース候補など、計算時間とメモリを確保できる場面で必要に応じて使います。

```sh
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python -m pytest -q tests/test_sim_convergence.py tests/test_structural_verification.py
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/watcad verify all --full --output .local/verification/structural-full
```

端末に表示された出力先で、各ケースの合否、スキップ理由、反力、メッシュ条件を確認します。Quick / Full の終了コードは成功が 0、未達・未完了が 1、実行中の取消が 130 です。[判定基準](../manual/verification.md)と[構造解析の検証記録](structural-verification.md)も参照してください。

### C++ だけでカーネルを検証する

`usd-brep` とビルドツールを準備した状態から、Python 拡張を含まない構成を作れます。`primitives` は `usd-brep/tests/prog_test/OutputFiles/` に書き込みます。以下はリポジトリ直下の `usd-brep` がテスト用の場合の例です。既存の出力を保護する場合は、最初のコマンドに `-DWATCAD_USD_BREP_SOURCE_DIR=/absolute/path/to/usd-brep` を追加し、[別のテスト用コピー](build.md#usd-brep-の配置)を指定してください。

```sh
cmake -S tools/smlib-native -B .local/m0-cmake/release \
    -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64
cmake --build .local/m0-cmake/release --parallel 2
ctest --test-dir .local/m0-cmake/release -V --output-on-failure
```

構成生成、ビルド、実行の成否を分けて記録します。M0 を再現する際は次の点も確認します。

- `bin/` 内の生成物が arm64 であることと、CTest のライブラリ読込ログが今回ビルドした実体を指すことを確かめます。
- `primitives` は公式テストの基本形状を扱います。一部の内部エラーが終了コードに反映されないため、実行したケースと詳細ログを照合します。
- `boolean_bounds` はブーリアン演算で穴を開けた板の立体の妥当性、体積、境界ボックス、計測前後の不変性を調べます。
- `watcad_tags` は M0 以後に追加した、カーネルを呼ばずに 64 bit ID の変換と世代管理を検査するテストです。[単独での実行手順](compatibility.md)もあります。

テストを直列で実行し、ログを次回の実行前に退避します。生成物、数値の許容差、公式ビルド手順との違いは [M0 の検証記録](../m0-verification.md) を参照してください。

## 実画面を使うテスト

> [!WARNING]
> 以降の GUI 操作は専用のデスクトップ環境か、ユーザーから実行を明示的に許可された時間帯に限ります。Qt のウィンドウを前面に出し、フォーカスやマウス操作に影響することがあります。実画面の許可がない場合は未実行の項目を報告します。

### 文書・ワークベンチと保存

Qt と VTK の描画領域を作れる Mac を使います。

```sh
.venv/bin/python -m pytest -q tests/test_mdi.py tests/test_documents_gui.py tests/test_file_gui.py
.venv/bin/python -m pytest -q tests/test_workbench_documents.py tests/test_save_management_gui.py tests/test_sim_files_gui.py
.venv/bin/python -m pytest -q tests/test_shape_operations_gui.py tests/test_feature_preview_gui.py
```

画面の切替、保存先の競合、参照の維持と切替、書き込み失敗からの復旧を確認します。Pad・Pocket・Shaft・Groove・Edge Fillet・Chamfer では、入力を変えずに `Preview` から `OK` に進んだときの形状計算が 1 回で済むことも確認します。

手動で [4 穴プレートの作例](../manual/tutorial.md)を確認するときはテスト用の部品を使います。10 mm の板を保存し、閉じて開き直してから板厚を 12 mm に変更します。貫通穴が残り、体積が約 70,642.832 mm³、重心が (50, 30, 6) mm になれば期待どおりです。

### 組立・サンプル・解析画面の確認と撮影

以下の撮影ではテスト専用の出力先を指定します。同名の画像や文書がある場合は新しい出力先に変えてください。

```sh
WATCAD_ASSEMBLY_ARTIFACTS=.local/assembly-artifacts .venv/bin/python -m pytest -q \
    tests/test_product_gui.py::test_fasten_four_bolts_save_pending_reopen_and_update
.venv/bin/python -m pytest -q tests/test_samples_gui.py tests/test_pattern_gui.py
WATCAD_GUI_ARTIFACTS=.local/simulation-views .venv/bin/python -m pytest -q \
    tests/test_sim_workbench.py tests/test_sim_view_controls.py tests/test_sim_scene_plot.py \
    tests/test_sim_conditions_display.py tests/test_sim_section_controls.py tests/test_sim_section_geometry.py
```

- [4 本のボルトの組立](../manual/assembly.md)は更新待ちのまま保存し、再読込後に Update を実行します。`.local/assembly-artifacts` に完成画面と `Assembly.watProduct`、`Plate.watPart`、`Bolt.watPart` が出力されます。文書 ID が変わるため、作例を更新するときは 3 ファイルをまとめて差し替えます。
- [Help > Samples](../manual/samples.md) では羽根車の回転、枚数の変更、Update、初回保存、再読込、フォルダの移動を確認します。片持ち梁は 2 ケースの比較と、編集・保存後も同梱ファイルが変わらないことを確認します。
- [Simulation](../manual/simulation-workbench.md) ではケース比較、計算の停止、共有面グループの編集、拘束節点・荷重面の表示、断面の移動と回転、解析ケースの切替を確認します。画像は `.local/simulation-views/` に出力されます。

### 録画パネルと確認動画

実画面テストは独立したウィンドウで同梱作例のコピーを開きます。手動録画、タブ切替、再生中の操作、カメラ経路、静解析の各表示、保存先の保護を確認します。画像が必要な場合だけ、空のディレクトリを作って `WATCAD_VIDEO_ARTIFACTS` に指定します。

オフスクリーンでも VTK には描画可能な OpenGL 環境が必要です。macOS の制限された実行環境で `test_video_scene.py` が最初の `Plotter.screenshot` で異常終了した例があります。実画面の許可と描画環境を確認してから、描画を伴うテストを個別に実行してください。

録画と保存の選択回帰をまとめて実行した際、`test_sample_save_open_playback_and_relink` が 6 文書の一括保存で一度だけ 15 秒の待機上限を超えました。同じ検査を先頭にした再実行では合格し、原因は未確定です。再発時は `--durations=5` と実行順を記録し、単独実行と比較してください。

```sh
.venv/bin/python -m pytest -q tests/test_video_gui.py
QT_QPA_PLATFORM=offscreen PYVISTA_OFF_SCREEN=true .venv/bin/python -m pytest -q tests/test_video_scene.py
```

[V01](../tutorials/camera-work.md) の確認動画には、同梱の解析済みデータとアプリの MP4 出力処理を使います。コマンドの第 1 引数には `fan`、`crank`、`setup`、`mesh`、`beam` を指定できます。既存ファイルは上書きしません。H.264 に対応しない環境では `--codec MPEG-4` を指定できます。

```sh
.venv/bin/python tools/video_samples.py fan .local/fan.mp4
```

### pytest を広く実行する場合

デスクトップの使用と実行時間を確保でき、対象全体の検証が必要な場合だけ使います。スキップ理由も確認します。1 行目は Simulation 関連の GUI と実計算を含む一括指定、2 行目は pytest 全体です。

```sh
.venv/bin/python -m pytest -q -rs tests/test_sim_*.py
.venv/bin/python -m pytest -q -rs
```

### Extract・Join・Fill の応答時間を測る

このベンチマークと次の Measure Between は、実画面の使用許可と計測時間を確保したときに実行します。標準の 4 穴プレートと、フィレットを 4 回加えた [Plate R1](../m24/Plate%20R1.watPart) を使います。元ファイルには書き込みません。

```sh
.venv/bin/python tools/benchmark_shapes.py
```

各プレートの上面を **Extract** で取り出し、面積が元のソリッドの上面と一致することを確認します。Plate R1 では `Tangent continuity` で 35 面を抽出し、元の表面積とも照合します。抽出を取り消した後、100 × 60 mm の矩形の 4 辺を **Join** で結合し、**Fill** で面を作ります。周長の期待値は 320 mm、面積は 6,000 mm² です。

パネルが開いてから自動プレビューが出るまでと、`OK` を押してから確定するまでの時間を各 5 回の中央値で表示します。部品の読込時間と選択時間は含みません。

### Measure Between の応答時間を測る

Mac のデスクトップで、標準サンプルと [Plate R1](../m24/Plate%20R1.watPart) の上下面を各10回選びます。次のスクリプトは板厚が正確に 10 mm になることを確認し、2面目を選んでから結果欄を描画するまでの中央値と範囲を出力します。

```sh
.venv/bin/python tools/benchmark_measure.py
```

計測範囲と実測値は [M29 の検証記録](../m29-verification.md) にあります。

## サンプルと画像の再生成

> [!WARNING]
> 以下は成果物を更新するための作業です。サンプルの生成は Git 管理下の部品や解析ファイルを書き換えます。撮影は実画面を使うため、ユーザーの Mac では明示的な許可が必要です。

### 同梱サンプルを更新する

[同梱ファイル](../../src/watcad/assets/samples/)の更新を依頼された場合に限り、対応する行を選びます。入門用の 3 ファイルは [従来の作例](../assets/parts/assembly/) と同じ内容です。

梁の部品や計算条件を変更した場合は、次の 1 行目を実行します。`Cantilever Beam.watPart` を参照し、解析だけの `Cantilever Bending.watSim`、計算コードと結果を加えた `Beam Deflection Comparison.watSim`、文書とキャプチャも含む `Cantilever Beam Report.watSim`、教材のグラフ PNG を生成します。部品と解析条件を変えずに教材を作り直す場合は 1 行目に `--reuse-solution` を付け、既存の 2 ケースの FEM 結果を再利用します。コードはリポジトリ内の `tools/beam_deflection_comparison.py` を実行します。

2 行目は実画面で静解析 3 件のサムネイルと一覧を撮影します。Python Scripts と Markdown のカードは、グラフとレポートの出力から用意した同名の PNG を使用します。

```sh
.venv/bin/python tools/beam_simulation_sample.py
.venv/bin/python tools/sample_assets.py --simulation-only
```

冷却ファンの設計を変更する場合だけ、次の 1 行目で `fan/` の 5 ファイルをまとめて再生成します。文書 ID が更新されるため、組立と部品を一緒に反映してください。サムネイルと README の画面を撮り直すときは 2 行目だけを実行します。

```sh
.venv/bin/python tools/fan_samples.py
.venv/bin/python tools/sample_assets.py
```

`sample_assets.py` は実際のウィンドウを開き、サンプルのサムネイルや [マニュアル素材](../assets/) を直接更新します。作業後に差分を確認してください。

### 機構解析のサンプルを更新する

以下は Git 管理中の作例を上書きします。[完成例](../manual/kinematics.md#計算済みの例から始める) の更新時に必要な工程だけを実行してください。

1. 組立を再生成する場合、ファンは上記の `tools/fan_samples.py`、スライダークランクは下の 1 行目を使います。どちらも部品と組立の ID が変わるため、続けて対象の解析も再生成します。
2. 2 行目は組立から機構を作って解き、保存した `.watSim` を開き直して結果の状態を確認します。ファンは傾けた組立もこの段階で作ります。片方だけ更新するには `--only "Inclined Fan"` または `--only "Slider Crank"` を付けます。
3. 3 行目は両方のサムネイルと選択位置を示す教材図を実際の形状から生成します。実画面の撮影は不要です。更新後は上記の機構解析サンプルのテストを実行します。

```sh
.venv/bin/python tools/slider_crank.py
.venv/bin/python tools/mechanism_samples.py
MPLBACKEND=Agg .venv/bin/python tools/mechanism_figures.py
```

### Utilities のカメラ経路を更新する

[V01 カメラワーク](../tutorials/camera-work.md) の完成例は練習用の組立と解析から作ります。元の作例を更新したら、組立は 1 行目、機構と梁は 2 行目で再生成します。元の文書は上書きせず、解析には保存済みの結果を使います。

```sh
.venv/bin/python tools/video_product_sample.py
.venv/bin/python tools/video_sample_documents.py --write
```

- 解析の 3 作例を検査するだけなら `--write` を外します。参照先、視点、経路、各コマと解析時刻の対応を確認します。
- 初回保存と再読込は [組立・梁](../../tests/test_video_samples.py) と [機構](../../tests/test_mechanism_sample_open.py) のテストで確認します。
- **実画面の利用許可がある場合**は `.venv/bin/python tools/sample_assets.py --utilities-only` で 4 枚のサムネイルと教材用の画面を更新します。`.venv/bin/python -m pytest -q tests/test_video_gui.py::test_gallery_reveals_and_previews_each_saved_path` でツリーの展開、先頭経路の選択、全経路のプレビュー開始を確認します。

### マニュアルの図を更新する

[manual_assets.py](../../tools/manual_assets.py) は実際の Qt アイコンと GUI から、アイコン一覧、入門手順、README の完成画面に使う画像を出力します。GUI 付きの開発環境で実行してください。

```sh
.venv/bin/python tools/manual_assets.py --output .local/manual
```

- `--icons-only` を追加すればアイコンだけを書き出せます。`chrome.tool_icon`、組立用の `assemblyicons.icon`、基準要素用の `geometryicons.geometry_icon`、計測用の `measurepanel.measure_icon`、ウィンドウ整列用の `mdi._layout_icon` を使います。
- `--geometry-only` を付けるとアイコンと[Plane、Spline、Extrude の設定画面](../manual/geometry.md)を出力します。
- `--shapeset-only` ではアイコンと [PartBody 内にまとめた ShapeSet のツリー](../manual/geometry.md#shapeset-で整理する)を出力します。ツリーの親子関係を確認してから撮影します。
- `--operations-only` では [ShapeSet での投影・交線・分割・トリム](../manual/shape-operations.md)の作例 4 枚とアイコンを出力します。
- `--materials-only` で [材料の選択と計測](../manual/materials.md)を撮影します。4 穴プレートの仮密度と SS400 の質量を確認し、計測を保存したツリーも出力します。
- `--measures-only` を付けるとアイコンと[計測の画面](../manual/measure.md)を出力します。4穴プレートで距離、半径、面積、質量を検算し、保存して開き直した後も3件の計測が残ることを確認します。出力先に `Measures.watPart` がなければ、この作例も出力します。
- 通常実行では新規 Part を作り、実際のスケッチ、加工、保存、再読込、板厚変更、Undo を実行します。保存ダイアログの返り値を一時ファイル名に置き換え、再読込にはそのパスを渡します。穴の中心と半径、外形、体積、重心、支持面の高さを照合します。最後に [Plate R1.watPart](../m24/Plate%20R1.watPart) を開き、黄色い通知を閉じて撮影します。
- 出力した `icons/`、`tutorials/`、`screenshots/plate.png` を見比べ、変更が必要なファイルを [docs/assets](../assets/) の同じ相対位置に反映します。数値欄・ポップアップが欠けていないか、個人のパスが映り込んでいないか確認してください。

一部の GUI テストも `WATCAD_GUI_ARTIFACTS` の指定でキャプチャを出力します。

```sh
mkdir -p .local/manual/sketch
WATCAD_GUI_ARTIFACTS=.local/manual/sketch .venv/bin/python -m pytest -q \
    tests/test_constraints_ui.py tests/test_sketch_feedback.py \
    tests/test_sketchpalette.py::test_direct_command_and_duplicate_remember_last_pick_across_sketches \
    tests/test_workbench.py::test_live_trim_and_camera_alignment
```

| 画像 | 再撮影の手がかり |
|---|---|
| `sk-*` | 上記コマンドの出力から採用した画像です。元の名前の先頭に `sketch-` があれば取り除き、`sk-` を付けます。 |
| `ui-*` | [選択](../../tests/test_preselection.py)と[文書表示](../../tests/test_documents_gui.py)の手順で、1100 × 700 または 1080 × 720 のウィンドウや対象ウィジェットを `grab()` します。 |
| `solid-*` | 1180 × 740 のウィンドウで各章の寸法を入力します。[ツリー](../../tests/test_part_tree.py)・[加工](../../tests/test_workbench.py)・[再計算](../../tests/test_rebuild_gui.py)の操作例を参照してください。別ウィンドウの設定パネルは [撮影例](../../tests/test_dressup_gui.py) と同様に QPainter で画面と合わせます。 |
| 既存の比較画像 | [表示比較](../m18-verification.md)と[ウィンドウ配置](../m25-verification.md)は元のファイルも参照しています。 |
| [技術図](../assets/diagrams/) | SVG に寸法や操作の順番を記載しています。ブラウザで文字と線が重ならないか確認します。 |

## つまずいたとき

| 症状 | 確認と対処 |
|---|---|
| `_watcad_native` を読み込めない、C++ 変更が反映されない | [ビルドと更新](build.md#つまずいたとき)で USD BRep、Mac のアーキテクチャ、仮想環境を照合し、必要な拡張を再ビルドする |
| テストがスキップされた | 選択済みのコマンドに `-rs` を加え、`pytest.importorskip` の依存不足や環境条件を調べる。`PySide6`・`pyvistaqt`・`gmsh`・`scikit-fem` は標準の依存に含まれる。未確認の項目を報告に残す |
| 画面を開くか判断できない | テスト本体、取り込む fixture、ヘルパーまで読む。`test_workbench_documents.py` は GUI fixture を使い、`test_dimensions.py` は Qt のテストも含む。`-k 'not gui'` やファイル名の絞り込みだけでは画面起動を防げない |
| Qt や OpenGL の初期化に失敗した | 影響する検証を止め、環境と未確認範囲を記録する。実画面への切替は専用環境かユーザーの許可がある場合に限る |
| 求解が失敗した、自由度上限を超えた | ログとレポートでメッシュ品質、拘束、自由度、判定対象を確認する。条件を変更した試行は別に記録し、元の失敗や未実行を残す |

終了時に選定理由、実行対象、成功・失敗・スキップ、所要時間、未実行の項目と残るリスクを[テスト方針](testing-policy.md)に従って報告します。

[← ビルドと更新](build.md) · [テスト方針](testing-policy.md) · [開発者向けガイド](README.md) · [検証記録 →](verification.md)
