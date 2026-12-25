[← ビルドと更新](build.md) · [開発者向けガイド](README.md) · [検証記録 →](verification.md)

# テストと計測

[ビルド](build.md)の後、WATCAD のリポジトリ直下から実行します。出力は Git 管理外の `.local/` に置けます。

## 画像と計測レポートを作る

```sh
uv run --locked --extra gui watcad verify --output .local/m1
```

GUI の表示を伴わない検証です。GUI 依存を導入しない環境であれば `uv sync --locked` の後、`uv run --locked watcad verify --output .local/m1` だけでも実行できます。

最後に表示される `report.html` をブラウザで開きます。macOS では `open` の後に報告されたファイルのパスを渡せます。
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

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
.venv/bin/python -m pytest -q tests/test_sim_*.py
.venv/bin/watcad sim verify --output .local/verification
```

テストでは拘束不足、面の分割、空洞、材料変更、圧力の向き、重力、反力を調べます。[Simulation](../manual/simulation-workbench.md) のテストではケースの比較、計算の停止、共有面グループの編集、部品と解析の保存、再読込後の結果表示も確認します。検証コマンドの合否と数値は `verification.json`、画像と比較表は `report.html` で確認できます。[条件と合格基準](../manual/simulation.md)を参照してください。

[メッシュ設定](../manual/sim-mesh.md) のテストでは、4 穴プレートでの分割数、局所サイズ、曲面との偏差、直辺と曲辺の境界荷重、反力、旧形式の読込、共有メッシュの複製と再利用を確認します。ワークベンチと保存管理は、次のテストで画面の切替、保存先の競合、参照の維持と切替、書き込み失敗からの復旧まで確認できます。

```bash
.venv/bin/python -m pytest -q tests/test_workbench_documents.py tests/test_saveplan.py tests/test_save_management_gui.py tests/test_sim_files_gui.py
```

画面のない環境では `--extra gui` を省き、文書・保存・解析エンジンのテストに絞ります。

```sh
.venv/bin/python -m pytest -q tests/test_sim_{document,faces,storage,pair,pipeline,meshing,solver,specifications,mesh_controls,elements,convergence}.py
```

Gmsh の [4.15.2 配布版](https://pypi.org/project/gmsh/4.15.2/) は GPLv2+ です。Gmsh は `sim` で選択したときに外部依存として取得し、WATCAD の wheel には同梱しません。[Gmsh の配布条件](https://gmsh.info/doc/texinfo/gmsh.html#Copyright-and-credits)はバイナリ配布前にも確認してください。

## Python と GUI のテスト

GUI テストには実際に Qt ウィンドウと VTK の描画領域を作れる Mac のデスクトップを使います。テスト中はマウスやキー操作を控えてください。

```sh
uv run --locked --extra gui pytest -q
```

一部分だけ実行する場合はテストファイルを指定できます。1行目が起動引数と形状、2行目が複数文書と保存です。

```sh
uv run --locked --extra gui pytest -q tests/test_cli.py tests/test_geometry.py
uv run --locked --extra gui pytest -q tests/test_mdi.py tests/test_documents_gui.py tests/test_file_gui.py
```

画面での確認には [4穴プレートの作例](../manual/tutorial.md) を使います。
10 mm の板を保存し、閉じて開き直してから板厚を 12 mm に変更します。貫通穴が残り、体積が約 70,642.832 mm³、重心が (50, 30, 6) mm になれば期待どおりです。

## 組立の保存と更新を確認する

最初のコマンドで、ツリーの移動、組立ファイル、拘束計算を確認できます。2 番目のコマンドは Mac のデスクトップで [4 本のボルトを組み付ける作例](../manual/assembly.md) を作ります。更新待ちのまま保存し、開き直してから Update を実行する手順です。

```sh
uv run --locked --extra gui pytest -q tests/test_product_model.py tests/test_productfile.py tests/test_product_links.py tests/test_assembly.py
WATCAD_ASSEMBLY_ARTIFACTS=.local/assembly-artifacts uv run --locked --extra gui pytest -q tests/test_product_gui.py::test_fasten_four_bolts_save_pending_reopen_and_update
```

`.local/assembly-artifacts` に完成画面と `Assembly.watProduct`、`Plate.watPart`、`Bolt.watPart` が出力されます。実行ごとに文書 ID が変わるため、作例を更新するときは 3 ファイルをまとめて差し替えます。

## サンプルと円形パターンを確認する

```sh
uv run --locked --extra gui pytest -q tests/test_samples.py tests/test_samples_gui.py \
    tests/test_fan_samples.py tests/test_circular_pattern.py tests/test_pattern_gui.py
```

[Help > Samples](../manual/samples.md) の部品、組立、解析は [src/watcad/assets/samples](../../src/watcad/assets/samples/) に含まれます。テストでは、羽根車の回転、枚数の変更、Update、初回保存、再読込、フォルダの移動を確認します。片持ち梁は 2 ケースの比較と、編集・保存後も同梱ファイルが変わらないことを確認します。入門用の 3 ファイルは [従来の作例](../assets/parts/assembly/) と同じ内容です。

梁の部品や計算条件を更新した場合は、次の順で `Cantilever Bending.watSim` と一覧の画像を作り直します。画像だけを更新する場合は 2 行目を実行します。

```sh
uv run --locked --extra gui --extra sim python tools/beam_simulation_sample.py
uv run --locked --extra gui --extra sim python tools/sample_assets.py --simulation-only
```

拘束節点・荷重面の表示、断面の移動と回転、解析ケースの切替を確認し、マニュアルの画面を撮り直すには、次を実行します。画像は `.local/simulation-views/` で確認できます。

```sh
WATCAD_GUI_ARTIFACTS=.local/simulation-views .venv/bin/python -m pytest -q \
    tests/test_sim_{workbench,view_controls,scene_plot,conditions_display,section_controls,section_geometry}.py
```

冷却ファンの設計を変更する場合だけ、次の 1 行目で `fan/` の 5 ファイルをまとめて再生成します。文書 ID が更新されるため、組立と部品を一緒に反映してください。サムネイルと README の画面を撮り直すときは 2 行目だけを実行します。

```sh
uv run --locked --extra gui python tools/fan_samples.py
uv run --locked --extra gui python tools/sample_assets.py
```

## Extract・Join・Fill の応答時間を測る

Mac のデスクトップで次のコマンドを実行します。標準の 4 穴プレートと、フィレットを 4 回加えた [Plate R1](../m24/Plate%20R1.watPart) を使います。元ファイルには書き込みません。

```sh
uv run --locked --extra gui python tools/benchmark_shapes.py
```

各プレートの上面を **Extract** で取り出し、面積が元のソリッドの上面と一致することを確認します。Plate R1 では `Tangent continuity` で 35 面を抽出し、元の表面積とも照合します。抽出を取り消した後、100 × 60 mm の矩形の 4 辺を **Join** で結合し、**Fill** で面を作ります。周長の期待値は 320 mm、面積は 6,000 mm² です。

パネルが開いてから自動プレビューが出るまでと、`OK` を押してから確定するまでの時間を各 5 回の中央値で表示します。部品の読込時間と選択時間は含みません。

### 再計算の範囲を確認する

```sh
uv run --locked --extra gui pytest -q tests/test_shapeset_fast_paths.py tests/test_geometry_incremental.py tests/test_shape_operations_gui.py tests/test_feature_preview_gui.py
```

ShapeSet の 16 コマンドで既存ソリッドを再利用し、全履歴を再計算した場合と結果が一致するかを調べます。形状の編集時は、その要素と依存先を更新します。後続のソリッドやスケッチに影響し得る変更や、計算済みの形状がメモリに残っていない場合は全履歴を再計算します。古いネイティブ拡張を使っている場合は[再ビルド](build.md#ネイティブ拡張を再ビルドする)が必要です。

Pad・Pocket・Shaft・Groove・Edge Fillet・Chamfer のテストでは、入力を変えずに `Preview` から `OK` に進んだときの形状計算が 1 回で済むことも確認します。

## Measure Between の応答時間を測る

Mac のデスクトップで、標準サンプルと [Plate R1](../m24/Plate%20R1.watPart) の上下面を各10回選びます。次のスクリプトは板厚が正確に 10 mm になることを確認し、2面目を選んでから結果欄を描画するまでの中央値と範囲を出力します。

```sh
uv run --locked --extra gui python tools/benchmark_measure.py
```

計測範囲と実測値は [M29 の検証記録](../m29-verification.md) にあります。

## C++ だけでカーネルを検証する

`usd-brep` とビルドツールを準備した状態から、Python 拡張を含まない構成を作れます。
既存の `usd-brep/tests/prog_test/OutputFiles/` を保管したい場合は、テスト前に別の場所へコピーしてください。

```sh
cmake -S tools/smlib-native -B .local/m0-cmake/release \
    -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64
cmake --build .local/m0-cmake/release --parallel 4
ctest --test-dir .local/m0-cmake/release -V --output-on-failure
```

`primitives` と `boolean_bounds` の2件を確認します。前者は公式テストの基本形状、後者は境界ボックスの条件を変えたブーリアン演算の例です。
テストが使う共有ライブラリと期待値、公式のビルド手順との差は [M0](../m0-verification.md) に記録しています。

## マニュアルの図を更新する

[manual_assets.py](../../tools/manual_assets.py) は実際の Qt アイコンと GUI から、アイコン一覧、入門手順、README の完成画面に使う画像を出力します。GUI 付きの開発環境で実行してください。

```sh
uv run --locked --extra gui python tools/manual_assets.py --output .local/manual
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
WATCAD_GUI_ARTIFACTS=.local/manual/sketch uv run --locked --extra gui pytest -q \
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

[← ビルドと更新](build.md) · [開発者向けガイド](README.md) · [検証記録 →](verification.md)
