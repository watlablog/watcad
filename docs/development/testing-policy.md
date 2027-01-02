# WATCAD のテスト戦略と品質保証方針

[開発者向けガイド](README.md) · [テストの実行方法](testing.md) · [AI エージェント向け指示](../../AGENTS.md)

開発者と AI エージェントが、変更ごとに検証範囲を選び、どこまで確認できたかを共有するための基準です。設計データの保全、数値の信頼性、作業中の PC への影響を重視します。

> [!IMPORTANT]
> **ユーザーのデスクトップで実画面を使うテストには、本人の明示的な許可が必要です。**
> 画面を表示する可能性があり、対象のテストと環境で画面を使わずに実行できると確認できない場合も同じです。許可がなければ実行可能な範囲を先に検証し、残りを未実施として報告します。

- [変更からテストを選ぶ](#変更影響分析) · [GUI の実行可否を決める](#画面を使うテスト)
- [開発段階ごとの合格条件](#開発段階と合格条件) · [数値解析の信頼性](#数値解析の信頼性)
- [バージョン管理とリリース方針](release-policy.md) · [公開チェックリスト](release-checklist.md)
- [結果の報告](#結果の報告) · [今後の自動化](#今後の自動化)

## 実行判断の流れ

作業を始める前に、変更で壊れ得る動作と合格条件を決めます。修正中は小さなテストで早く確認し、統合前に依存先まで広げます。文書だけの変更は、差分と記載内容の静的な確認で完結できます。

```mermaid
flowchart TD
    A["差分と依存関係を確認"] --> B{"変更リスク"}
    B -->|Low| C["関連箇所の確認"]
    B -->|Medium| D["関連する単体・結合テスト"]
    B -->|High または不明| E["依存先まで回帰テストを拡大"]
    C --> F{"数値計算に影響するか"}
    D --> F
    E --> F
    F -->|はい| G["数値検証を追加"]
    F -->|いいえ| H{"各項目を画面なしで確認できるか"}
    G --> H
    H -->|はい| I["静的確認・画面不要・確認済み Offscreen を実施"]
    H -->|いいえ・不明| J{"実画面を使えるか"}
    J -->|専用環境または明示許可あり| K["Native GUI を実施"]
    J -->|許可なし| L["未実施と理由を記録"]
    I --> M["合格条件を照合し残存リスクを報告"]
    K --> M
    L --> M
```

## テストの階層

**Test Pyramid（テストピラミッド）** に沿って、独立して再現できる検査を下の層に集めます。たとえば、ドラッグ中の状態遷移は単体で、実際にウィンドウを切り替えたときのフォーカスは実画面で確認します。件数の固定比率は設けません。

| 層 | 確認すること | WATCAD の例 |
|---|---|---|
| 単体テスト（Unit） | 関数や状態の入出力を小さく独立して確認 | 幾何・座標変換、材料、要素定式化、理論解、保存計画、AI 命令の入力検証 |
| 結合テスト（Integration） | 複数モジュール間の受け渡しを可能な限り画面なしで確認 | Python API と履歴、SMLib、Part と Product／Simulation の参照、保存復元、メッシュと FEM |
| システムテスト（System） | 複数機能をまたぐ状態と整合性を確認 | 複数文書、ワークベンチ、組立更新、履歴再構築、形状変更後の再解析、複数 Study の保存 |
| 一連の操作のテスト（End-to-End / E2E） | 主要な利用手順を起動から最終結果まで確認 | 4 穴プレートを作図して再読込、ボルトを拘束して Update、梁の条件設定から結果表示まで |

仕様や不具合の再現条件が決まった時点で、最小の検査を設計します（Shift-Left Testing）。修正時は可能なら失敗を再現し、同じ条件で修正後の結果を確認します。組み合わせや実画面でしか判別できない部分に上位の検査を加えます。[Google によるテスト階層とフィードバックの解説](https://testing.googleblog.com/2015/04/just-say-no-to-more-end-to-end-tests.html)

## リスクによる選択

**Risk-Based Testing** では、変更行数にかかわらず、誤りが及ぶ範囲と失敗時の影響から判定します。複数領域に及ぶ場合は高い方を採用します。

| リスク | 典型的な変更 | 選択基準 |
|---|---|---|
| Low | 文書、コメント、文言、軽微な配置 | 関連箇所の差分、リンク、表示内容などを確認。操作に影響する配置は Medium へ |
| Medium | GUI ロジック、新規コマンド、局所的な機能、表示、Python API | 関連する単体テストと結合テスト、主要な正常系・異常系の選択的回帰 |
| High | カーネル、トポロジー、履歴、保存形式、文書 ID、保存管理、メッシュ、ソルバー、構成則、荷重・拘束、AI によるモデル変更 | 依存先まで回帰を拡大。該当する数値検証、旧版読込、失敗時の復旧・データ保護を追加 |

影響を限定できないときは High 相当で範囲を広げます。例えば表示色だけを変える処理でも、保存形式を変えるなら互換性を調べます。

## 変更影響分析

**Test Impact Analysis（TIA）** は現在、開発者またはエージェントが手動で行います。

1. `git status --short`、`git diff`、`git diff --cached` で新規・未ステージ・ステージ済みの内容を確認します。統合前には対象ブランチとの分岐点からのコミット済み差分も含めます。
2. 呼び出し元、共有データ、保存形式、参照する文書、生成物をたどり、壊れ得る操作を列挙します。新規ファイルは中身も読みます。
3. 下表を出発点に、各テストの関数、fixture、共通ヘルパー、サブプロセスと出力先を確認します。該当ファイルに別用途のテストが混在すれば `ファイル名::関数名` で選びます。
4. リスク、選んだ理由、実行できない範囲を整理します。失敗や予期しない依存が見つかったら対象を広げます。

実装欄は [src/watcad/](../../src/watcad/) から、テスト欄は [tests/](../../tests/) からの相対パスです。先頭が `tools/` または `docs/` の項目はリポジトリ直下からのパスです。下表は候補一覧です。実行前に [GUI の扱い](#画面を使うテスト) と [実行手順](testing.md) を確認してください。

| 変更対象と実装例 | リスクと検証の目安 | 優先テスト | 追加確認の目安 |
|---|---|---|---|
| スケッチ幾何・拘束　`sketch.py`、`smartpick.py` | Medium・単体・結合 | `test_sketch.py`、`test_smartpick.py` | 自由度、対称、吸着、寸法編集。拘束解法の変更は数値も照合 |
| 投影・操作状態　`sketchprojection.py`、`navigation.py` | Medium・単体 | `test_sketchprojection.py`、`test_navigation.py` | 傾斜時の座標、クリックとドラッグの境界。実操作は別途 GUI |
| CAD カーネル　`geometry.py`、`tools/smlib-native/modeler.inc` | High・結合 | `test_geometry.py`、`test_solid_native.py`、`test_multibody_native.py` | 実 SMLib で形状、体積、面識別、別プロセスでの復元 |
| [OS 間の互換性](compatibility.md)　`tools/smlib-native/identifiers.h`、`tags.inc`、`tools/ci/compatibility.py` | High・単体・結合 | CTest `watcad_tags`、`test_native_portability.py`、`test_ci_compatibility.py` | 下位 32 bit が同じ ID、保存値、再構築後の面・辺。実 OS 間で 4 モデルを往復 |
| [PyPI 初回公開](pypi-release.md)　`tools/ci/release_*`、`.github/workflows/publish.yml`、`pyproject.toml`、Linux の認証保管 | High・単体・結合 | `test_ci_release.py`、`test_ci_release_wheel.py`、`test_ci_release_smoke.py`、`test_ai_credentials.py`、`test_cli.py`、下記の試験用 Wheel 検査 | 本人承認、再実行、配布物の照合、pip・uv のクリーン導入、両 OS での実機確認。モックと本番を区別 |
| [試験用 Wheel と検証フロー](github-actions.md)　`tools/ci/check_wheel.py`、`tools/ci/lineage.py`、`tools/ci/artifact_io.py`、`tools/ci/run_status.py`、`.github/workflows/build.yml` | High・単体・結合 | `test_ci_wheel.py`、`test_ci_candidate.py`、`test_ci_run_status.py`、`test_ci_lineage.py`、`test_ci_artifact_io.py`、`ci_workflow.test.cjs` | 同梱物、読込先、SHA・run の対応、修正上限、実行権限。実行前にブランチと公開範囲を確認 |
| 加工履歴　`document.py`、`dependencies.py`、`references.py`、`rebuild.py` | High・結合 | `test_document.py`、`test_dependencies.py`、`test_references.py`、`test_rebuild_references.py` | 後続加工、参照消失、循環、再計算失敗時の復旧 |
| ShapeSet　`geohistory.py` | High・結合 | `test_geohistory.py`、`test_geometry_incremental.py`、`test_shapeset_fast_paths.py` | 部分更新と全履歴再計算の一致 |
| 組立　`assembly.py`、`product.py`、`productlinks.py` | High・結合 | `test_assembly.py`、`test_product_model.py`、`test_product_links.py`、`test_productfile.py` | 同一部品の複数配置、参照切れ、Update 前後 |
| 保存管理　`saveplan.py`、`saveexec.py` | High・結合 | `test_saveplan.py`、`test_sim_pair.py` | 自動保存先、別名保存、競合、部分失敗時の復旧 |
| 永続化　`storage.py`、`partcodec.py`、`session.py` | High・結合 | `test_storage_io.py`、`test_partcodec.py`、`test_partfile.py`、`test_session.py` | 旧版、文書 ID・版、破損入力、元ファイルの保全 |
| 文書と Workbench　`workbenches.py`、`workspace.py` | Medium・システム・実画面 | `test_workbench_documents.py`、`test_documents_gui.py`、`test_workbench.py` | **Native GUI**。切替、編集中のロック、保存・終了 |
| 材料　`materials.py` | High・単体・結合 | `test_materials.py`、`test_material_file.py`、`test_measurement.py` | 密度、単位、質量、Study への反映 |
| Part と解析文書　`sim/document.py`、`sim/storage.py`、`sim/pair.py` | High・結合 | `test_sim_document.py`、`test_sim_storage.py`、`test_sim_pair.py`、`test_sim_faces.py` | 形状変更、再計算要否、保存済み結果、面の再対応 |
| メッシュ生成　`sim/meshing.py`、`sim/mesh_boundary.py`、`sim/specification.py` | High・結合・数値 | `test_sim_meshing.py`、`test_sim_mesh_controls.py`、`test_sim_specifications.py` | 局所サイズ、曲辺、品質と境界対応。必要に応じて `test_sim_convergence.py` |
| 四面体の履歴　`sim/mesh_history/tetra.py`、`sim/document.py`、`sim/worker.py` | High・結合・非表示 Qt | `test_sim_tet_history.py`、`test_sim_tet_history_conditions.py`、`test_sim_tet_history_tree.py`、`test_sim_compute.py` | 旧形式、局所条件の順序・参照、再利用、更新範囲、頂点拘束と分布表面力、失敗時の結果保持 |
| 3D 剛体運動学　`sim/mechanism/`、`verification/mechanism/` | High・単体・数値 | `test_mechanism_model.py`、`test_mechanism_solver.py`、`test_mechanism_oracles.py`、`test_mechanism_verification.py` | 参照・駆動・切断位置・異常停止・結果保護と [KIN 全 16 件](testing.md#機構解析の数値検証) |
| Product と機構解析の連携　`productworkspace.py`、`sim/mechanism/` | High・結合・非表示 Qt | `test_mechanism_product.py`、`test_mechanism_session.py`、`test_mechanism_dialogs.py`、`test_mechanism_setup.py`、`test_mechanism_workbench.py` | 配置・参照切れ、専用複製、入力単位、計算の停止、履歴の分離。実画面での選択と描画は別途確認 |
| FEM　`sim/solver.py`、`sim/elements.py`、`sim/traction.py` | High・単体・数値 | `test_sim_solver.py`、`test_sim_elements.py`、`test_sim_spatial_loads.py` | パッチ試験、剛体変位、反力、モーメントと標準問題 |
| 後処理　`sim/probe.py`、`sim/interpolation.py`、`sim/evaluations.py` | Medium〜High・単体・結合 | `test_sim_probe.py`、`test_sim_evaluations.py::test_annotations_round_trip` | 補間、範囲外、Probe・Path の復元。表示系は別途判定 |
| 標準問題　`verification/analytical.py`、`verification/api.py` | High・単体・数値 | `test_structural_verification.py` | 理論式の関数を先に選択。実計算・収束系列は負荷を見積もる |
| AI 会話・利用状況　`ai/session.py`、`ai/usage.py` | Medium・単体 | `test_ai_session.py`、`test_ai_usage.py` | 模擬データで履歴、上限、停止を確認。認証・パネルは別途判定 |
| AI 操作・Python API　`cadscript.py`、`scriptmodel.py`、`scriptfeatures.py` | High・結合 | `test_cadscript.py`、`test_script_model.py`、`test_scriptfeatures.py` | 禁止入力、加工結果の検証、失敗時の原本維持 |
| [Python Script Editor](python-scripts.md)　`pyscript/`、`codeconsole.py` | High・単体・結合 | `test_pyscript_security.py`、`test_pyscript_worker.py`、`test_pyscript_runner.py`、`test_pyscript_plots.py`、`test_pyscript_outputview.py`、`test_pyscript_code.py`、`test_pyscript_editor.py`、`test_pyscript_tabs.py` | 入力経路と実行許可、複数タブと停止・再実行、画像の出力上限、保存先と終了処理。共有エディタは作図用 Console も確認。Qt の検査は下記の実行条件に従う |
| [Python Scripts の文書連携](python-scripts.md#文書連携)　`pyscript/library.py`、`pyscript/binding.py`、`session.py`、`productfile.py`、`sim/storage.py` | High・単体・結合 | `test_pyscript_library.py`、`test_pyscript_files.py`、`test_pyscript_part.py`、`test_pyscript_product_sim.py`、`test_pyscript_security.py`。保存経路に応じて `test_productfile.py`、`test_sim_pair.py`、`test_saveplan.py` も選択 | 自動実行の防止、実行許可の非永続化、旧版読込、保存先、親要素削除と Undo、コピー先の独立性、形状版・結果の維持 |
| Python Scripts のツリー　`pyscript/tree.py`、`pyscript/drag.py`、`pyscript/controller.py` | Medium・結合 | `test_pyscript_controller.py`、`test_pyscript_drag.py`、`test_pyscript_editor.py` | 階層、並び、ドロップ可否、既存の CAD 要素との境界。Qt の検査は下記の実行条件に従う |
| Python Scripts の参照・結果　`pyscript/api.py`、`models.py`、`simulation.py`、`snapshot.py`、`references.py`、`persistence.py` | High・単体・結合 | `test_pyscript_models.py`、`test_pyscript_simulation.py`、`test_pyscript_persistence.py`、`test_pyscript_workflow.py` | 配置の識別、結果の鮮度、配列の選択、保存と復元、コピー、別名保存。Qt はオフスクリーンで確認 |
| レポートの文書連携　`reports/library.py`、`reports/persistence.py`、`reports/references.py` | High・単体・結合 | `test_report_storage.py`、`test_report_references.py`、`test_report_asset_workflow.py` | 3 文書の保存・復元、旧形式、破損データ、参照 ID、コピーと Undo。Python の公開キーや図名を変えた場合も確認 |
| [技術レポートの描画](report-rendering.md)　`reports/render.py`、`equations.py`、`preview.py`、`editor.py`、`export.py` | High・単体・結合 | `test_report_render.py`、`test_report_preview.py`、`test_report_controller.py`、`report_webengine.py` | 数式、参照、HTML の無害化、外部読込とコード実行の防止。通常はオフスクリーンで確認。CAD との画面合成を調べる `report_display.py` は許可のある実画面限定 |
| 画像と更新　`reports/images.py`、`asset_manager.py`、`capture.py`、`update.py` | High・単体・結合 | `test_report_images.py`、`test_report_asset_manager.py`、`test_report_captures.py`、`test_report_update.py` | 画像容量、置換範囲、更新判定、実行確認。画面を使う検査は下記の条件に従う |
| 文書と作例　`docs/development/`、`docs/assets/parts/assembly/` | Low・静的確認 | Markdown は差分・相対リンク・コマンドを静的に照合。組立データ変更時は `test_samples.py::test_basics_match_manual` | 同梱品と教材の整合、画像の欠落、機密情報 |

**選択例**　Pad の終端計算を変える場合は、カーネルと加工履歴を High とします。保存するパラメータも変わる場合は、旧版読込、再編集、コピー、パターン、参照面を使う後続加工まで広げます。GUI での面選択が未確認なら、その操作と理由を別に報告します。

## 画面を使うテスト

テストの階層とは独立に、デスクトップへの影響で分類します。

| 区分 | 実行判断 |
|---|---|
| GUI Logic Testing | 可能な限りウィンドウを作らず、状態・選択・入力を検査します。例は `test_navigation.py`。必要に応じて Mock や Test Double を使います。 |
| Headless GUI / Offscreen Testing | 対象テスト・OS・描画環境で画面を使わず正常に検査できた根拠があるときに限り、Qt Offscreen、PyVista、VTK のオフスクリーン描画を利用します。 |
| Native GUI Testing | 実画面、OS のフォーカス、マウス・キー、実ドラッグ、ネイティブダイアログ、OpenGL 表示などを検査します。専用環境、対応する CI、または本人が許可した時間帯・範囲で実行します。 |

- [共通ヘルパー](../../tests/gui_helpers.py) の `activate_window` は実際にフォーカスを取得します。`test_workbench_documents.py` のように別モジュールの fixture からウィンドウを作ることもあります。
- ファイル名の `native` は SMLib を意味する場合があります。逆に `gui` の文字がないファイルでも画面を使う場合があります。無指定の pytest、`tests/test_sim_*.py`、`-k 'not gui'` では実行の安全性を判断できません。
- Qt の環境変数や PyVista の `off_screen=True` だけではフォーカス取得や描画の成否は保証されません。[MDI テスト](../../tests/test_mdi.py) には Offscreen でスキップされる項目があります。未確認の設定は専用環境で検証し、対象・環境・結果を記録します。
- 画面撮影、サンプル生成、性能計測にも同じ判定を適用します。実行中に予期しない表示や干渉が発生したら、起動した検証処理だけを止め、状況を報告します。

## 開発段階と合格条件

継続的テスト（Continuous Testing / CT）の各段階で、必要な検証と合格条件（Quality Gates）を決めます。現在は手動で選択・判定します。目標時間は範囲を考える目安です。

| 段階 | 実施範囲 | 次に進める条件 |
|---|---|---|
| Local Development | 数秒〜1分程度を目安に、関連する単体・必要な結合・軽量なスモークテスト（Smoke Test）。原則画面なし | 関連する単体テストが成功。文書だけなら静的確認を完了 |
| Presubmit | コミット・PR・マージ前に関連回帰、結合、スモーク、必要な数値検証。静的解析・Lint は導入済みの範囲で実行 | 変更範囲の必須検証が成功し、未確認の範囲を明示 |
| Postsubmit | main 統合後に広範な回帰、結合、システム、確認済み Headless GUI、ファイル互換性、主要サンプル | 広範囲の自動回帰テストが成功し、結果を確認 |
| Nightly | 作業に影響しない時間帯に全回帰、大規模モデル、メッシュ収束、数値検証、性能、メモリ、長時間動作、対応環境での GUI | 総合結果と数値・性能の変化を確認し、失敗や劣化を調査 |
| Release Candidate（RC） | 全回帰、System、E2E、Native GUI、数値、性能、後方互換性、インストール、主要シナリオを対象 OS で検証 | 候補版のリリース必須項目がすべて完了し、基準を満たす |
| Release | 配布物の導入・削除、初回起動、同梱品、マニュアル、既知不具合、互換性、精度の記録、Release Notes を照合 | 配布する実物で最終確認を完了。RC 後の差分は影響範囲を再検証 |

対象 OS はリリースごとの正式な対応状況で決めます。現在の[開発環境](build.md)は Apple Silicon 搭載 Mac です。[Phase 0〜3 の検証](platform-support.md)では Windows・Linux も対象に含め、ネイティブビルド、インストール、Part の往復、実機での GUI 確認を区別します。必須項目の未実行、スキップ、失敗があれば当該条件は未達です。次に検証する環境や時期を残します。

次期機能版（0.2.0 予定）の [RC 検証計画](cross-platform-release.md#リリース候補の検証)では、全 12 環境の重点回帰・構造解析 Quick・機構解析 Full に加えて、各 OS の 3.12 と 3.15 で全回帰と構造解析 Full を行います。日常開発では引き続き変更影響分析でテストを選びます。

### 機能追加から公開までの例

| 変更例 | 実装中と PR 前 | リリース候補で追加する確認 |
|---|---|---|
| スケッチの輪郭を追加 | 作図・拘束、無効入力、削除と Undo、Pad／Pocket、保存・再読込。形状と参照の変更が後続加工へ及ぶ場合は回帰を拡大 | 旧版の部品からの再編集、組立の Update、実機での選択、OS 間の往復 |
| FEM の要素・求解を変更 | 単体の再現例、理論解、釣り合い、Quick。正式判定に影響する変更は PR 前にも Full を実施 | 標準 Full の判定と前版との差、旧 watSim の再計算、対象 OS 間の数値差 |
| 配布・承認処理を変更 | 模擬 API で誤った版、承認、生成元、ハッシュを拒否できることを確認 | 実際の配布対象で予行・本番の各 Wheel を検査し、公開後に pip・uv で再導入 |

上の表は変更に応じた重点項目です。RC 全体の必須項目は[公開チェックリスト](release-checklist.md)で確認します。通常の機能 PR には公開処理を含めません。

## 回帰テストと不安定なテスト

- **選択的回帰（Selective Regression Testing）** を日常開発の標準とします。毎回の小さな変更で全件を実行しません。
- **全回帰（Full Regression Testing）** は Nightly、RC、大規模な構成変更、明示的な全件実行依頼を基本とします。全件指定でも実画面の利用規則を守ります。対象の一部を実行できなければ、実行した範囲を示し、全回帰完了とは報告しません。
- テストを通すための削除、無条件の skip、assertion の弱体化、根拠のない許容誤差の緩和は禁止します。仕様変更で基準を更新するときは、その根拠と影響を残します。
- 不安定なテスト（Flaky Test）は初回失敗を残し、環境、順序、入力、発生頻度、再現条件、調査した原因または未特定の点、次の対応を記録します。再実行結果を併記し、原因を追跡します。

## 数値解析の信頼性

CAD・CAE の Verification and Validation（V&V）では、次の三つを区別します。[NASA の V&V 解説](https://www.grc.nasa.gov/www/wind/valid/tutorial/overview.html) と [WATCAD の検証条件](../manual/verification.md) を参照してください。

| 評価 | 問い | 根拠 |
|---|---|---|
| コード検証（Code Verification） | 数学モデルを正しく実装したか | FEM パッチ試験、剛体変位、一様ひずみ、梁・Kirsch の独立した理論解、荷重と反力・モーメントの釣り合い |
| 解の検証（Solution Verification） | この解析にどれだけ数値誤差があるか | メッシュ収束（Mesh Convergence Study）、離散化誤差、要素品質、反復解法の収束性、数値積分精度。過渡解析導入時には時間刻み依存性も確認 |
| 妥当性確認（Validation） | 実際の物理現象を対象条件で表せるか | 強度試験、実験モード解析、温度や流れの実測との比較。試験条件、測定の不確かさ、適用範囲を記録 |

数値アルゴリズム、要素、メッシュ、荷重・拘束、材料構成則を変更した場合は、影響する数値検証を選びます。事前に決めた評価位置・次数・許容誤差と結果を照合し、未達や計算失敗も記録します。理論値との比較は Verification に含めます。実測データとの照合がない範囲を Validation 済みと表現しません。

**判定の読み方**　構造解析の Quick は正式判定が `NOT RUN` です。標準 Full は 72 条件のうち指定した最細 TET10 を正式判定に使います。[過去の測定](structural-verification.md)では正式判定の 4 件が合格した一方、全系列には精度未達 14 件とエラー 5 件がありました。正式判定、各条件の精度、ソフトウェア全体の回帰結果は別々に報告します。

## 性能とリソース管理

- 個人の PC ではテストを必要な範囲に絞り、特に重い解析は直列を基本とします。全 CPU コアを無条件に占有せず、ワーカー数、BLAS・OpenMP の内部並列、空きメモリを確認します。
- 現行の Gmsh の 1 スレッド設定と [FEM の 180,000 自由度上限](../../src/watcad/sim/solver.py) を尊重します。上限を無断で解除せず、超過や打ち切りは報告します。
- 高負荷の性能計測（Performance Benchmark）は必要な結合検証、Nightly、RC などにまとめます。比較には同じ入力・設定を使い、環境、所要時間、メモリ、実行回数を残します。
- 実行中の WATCAD と共有する環境を不用意に再構築しません。テストには専用の一時ディレクトリ、独立したコピー、実行ごとに分けた出力先を使用します。ユーザーの作業ファイルや同梱原本を上書きしません。
- 実アカウント、通信、認証情報を使う処理は模擬検証と分けます。ログ、画像、レポートに秘密情報や個人データを残しません。

## 結果の報告

完了時に、必要な粒度で以下を報告します。小規模な変更は短文にまとめられます。以下は記入用のひな型です。

| 項目 | 記録する内容 |
|---|---|
| 対象・リスク（Test Scope / Risk Level） | 変更箇所、Low・Medium・High、選んだ理由 |
| 実行内容（Executed Tests） | 対象ファイル・関数・コマンド、環境、選択実行か全件か |
| 成功・失敗・スキップ（Passed / Failed / Skipped） | 実測件数、エラーと理由。依存不足や途中終了も明示 |
| 未実行（Not Executed） | Native GUI、全回帰、数値検証などの未実施範囲と理由 |
| 所要時間（Execution Time） | 実測時間。計測していなければ未計測 |
| 残存リスク（Remaining Risks） | 未確認の動作、再現条件、次の検証環境・時期 |

未実行の項目に成功件数を付けません。再試行を含むときは最初の結果と再試行の範囲を区別し、同じテストを重複集計しません。

## 今後の自動化

**現在使える手段** は [pytest の明示指定、既存の CLI、CTest と個別の計測手順](testing.md) です。OS 間の検証には、初回登録後に手動で起動する [GitHub Actions のワークフロー](github-actions.md)を用意しています。以下はその先の CI/CD 構想です。常時実行の PR 検査や Nightly は未導入です。

1. pytest marker で階層、GUI 要件、計算負荷を分類し、実行時間を計測します（Test Execution Time Profiling）。fixture の初期化を見直し、確認済みの Headless 対象を記録します。
2. 差分と依存関係による TIA を自動化し、選択理由を出力します。pytest-xdist などの並列実行は CPU・メモリに応じて割り当て、内部並列との競合を避けます（Resource-aware Scheduling）。
3. GitHub Actions による継続的インテグレーション（Continuous Integration / CI）を整備し、Pull Request Checks と Postsubmit を分けます。テスト成果物（Test Artifacts）、コードカバレッジ（Code Coverage）、数値検証レポート（Numerical Verification Report）を保存します。
4. Nightly Build and Testing、RC、複数 OS での検証（Cross-Platform Testing）へ展開し、性能低下を継続監視します（Performance Regression Monitoring）。

**将来のコマンド案・現在は実行不可**　以下は `tools/run_tests.py` のインターフェース案です。

```text
uv run python tools/run_tests.py unit
uv run python tools/run_tests.py affected
uv run python tools/run_tests.py smoke
uv run python tools/run_tests.py presubmit
uv run python tools/run_tests.py integration
uv run python tools/run_tests.py headless
uv run python tools/run_tests.py native-gui
uv run python tools/run_tests.py verification
uv run python tools/run_tests.py regression
uv run python tools/run_tests.py nightly
uv run python tools/run_tests.py release
```

[開発者向けガイド](README.md) · [テストの実行方法 →](testing.md)
