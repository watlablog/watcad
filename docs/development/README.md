# 開発者向けガイド

[WATCAD トップ](../../README.md)　｜　[使い方](../README.md)　｜　[チュートリアル](../tutorials/README.md)

変更に着手するときは [共通の開発指示](../../AGENTS.md) を確認し、[変更影響分析（TIA）](testing-policy.md#変更影響分析) で検証範囲を決めます。Codex でクローンを開く場合は、`AGENTS.md` がある Git ルートを作業フォルダにします。

| 目的 | 読むページ |
|---|---|
| 開発中の変更を記録し、次版の時期・版番号を決める | [変更履歴](../../CHANGELOG.md) · [バージョン管理とリリース方針](release-policy.md) |
| 機能開発を続けながら次版の対応拡充に備える | [Python 3.12〜3.15・3 OS 対応と PyPI 公開計画（0.2.0 予定）](cross-platform-release.md) |
| 次版の公開可否を判断する | [初回公開からの移行](release-policy.md#初回公開からの移行) · [公開チェックリスト](release-checklist.md) |
| PyPI の初回公開の記録を確認する | [開発者の設定・承認・復旧](pypi-release.md) · [配布版の導入](../installation.md) |
| Mac に WATCAD を導入する | [初回ビルド](../../README.md#初回ビルド) · [静解析の作例](../../README.md#静解析を試す任意) |
| 指定版のソースを確認する、ネイティブ拡張を更新する、起動できない原因を調べる | [ビルドと更新](build.md) |
| macOS・Linux・Windows での検証範囲と残る課題を調べる | [プラットフォーム対応状況](platform-support.md) · [64 bit 識別子と Part の往復試験](compatibility.md) |
| 検証用ブランチでビルドし、失敗を調べ、試験用 Wheel を確認する | [GitHub Actions の初回登録と運用](github-actions.md) |
| 変更内容から必要なテストと合格条件を決める | [テスト戦略と品質保証方針](testing-policy.md) · [画面を使うテストの制限](testing-policy.md#画面を使うテスト) |
| 環境を準備し、テストや計測、マニュアル撮影を再現する | [テストと計測の実行方法](testing.md) · [画面を使わない日常の検証](testing.md#日常の変更を画面なしで確認する) |
| 解析をコマンドで再現する | [梁と 4 穴プレートの計算と 3D 表示](../manual/simulation.md#1-サンプルを計算する) · [Quick と Full の使い分け](../manual/verification.md#コマンドで再現する) |
| 剛体の運動を計算し、理論式と照合する（開発版） | [Mechanism Analysis の設計と検証](mechanism-analysis.md) · [Product と Python で試す](../manual/kinematics.md) |
| 線形静解析の精度、収束、未達の内訳を確認する | [構造解析の検証記録](structural-verification.md) · [全 72 条件の実測値](structural-verification.csv) |
| Python Console と AI が共有する作図関数、引数、寸法や制約の指定方法を調べる | [WATCAD Python API](python-api/README.md) |
| 汎用 Python の実行、停止、文書への保存、作図用 Console との境界を調べる | [Python Script Editor の設計と検証](python-scripts.md) · [操作例](../manual/python-scripts.md) |
| Markdown のプレビュー、数式、画像、HTML の扱いを調べる | [技術レポートの描画と検証](report-rendering.md) · [操作例](../manual/reports.md) |
| WATCAD AI の認証、送信内容、利用上限を確認する | [AI 連携の設計と検証手順](../../AI_INTEGRATION.md) · [利用設定](../manual/ai.md) |
| 仕様の経緯、手動確認の手順、画像や当時の制約を調べる | [M0〜M29 の検証索引](verification.md) |

## 設計資料

- [WATCAD の構想](../vision.md)
- [ファイル構成と参照関係](../file-structure.md)
- [ワークベンチと解析処理の設計](../architecture.md)
- [六面体メッシュと履歴駆動型メッシングの設計計画](hex-mesh-plan.md)
- [ロゴの設計とアプリアイコン](../brand/README.md)

## 変更箇所を探す

| 領域 | 主な入口 |
|---|---|
| CLI と依存 | [cli.py](../../src/watcad/cli.py) の `view` / `verify`、[pyproject.toml](../../pyproject.toml)、[uv.lock](../../uv.lock) |
| 形状計算 | [CMakeLists.txt](../../tools/smlib-native/CMakeLists.txt) が SMLib、SM_API、Python 拡張を構築。[worker.py](../../src/watcad/worker.py) が計算を別プロセスで実行 |
| 部品と加工 | [document.py](../../src/watcad/document.py) が部品・サンプル・再評価を定義。[dependencies.py](../../src/watcad/dependencies.py) が参照を管理し、[rebuild.py](../../src/watcad/rebuild.py) が再計算の診断を担当 |
| Body のコピーと修復 | [bodycopy.py](../../src/watcad/bodycopy.py) が履歴と参照を再構成。[pasteui.py](../../src/watcad/pasteui.py) と [repairui.py](../../src/watcad/repairui.py) が操作画面、[solid.inc](../../tools/smlib-native/solid.inc) が結果ソリッドの入出力を担当 |
| スケッチ | [sketch.py](../../src/watcad/sketch.py) の幾何と拘束、[sketchui.py](../../src/watcad/sketchui.py) の入力制御、[sketchcanvas.py](../../src/watcad/sketchcanvas.py) の注記 |
| 画面と表示 | [ui.py](../../src/watcad/ui.py) の Qt ウィンドウ、[chrome.py](../../src/watcad/chrome.py) のアイコン、[viewport.py](../../src/watcad/viewport.py) の VTK 表示・選択、[mdi.py](../../src/watcad/mdi.py) の複数文書表示 |
| 計測 | [measurepanel.py](../../src/watcad/measurepanel.py) の操作パネル、[measurement.py](../../src/watcad/measurement.py) の計測と再評価、[measuregeom.py](../../src/watcad/measuregeom.py) の距離計算、[measurecache.py](../../src/watcad/measurecache.py) の実形状の保持と復元、[measure.inc](../../tools/smlib-native/measure.inc) の実形状への問い合わせ |
| 保存 | [fileui.py](../../src/watcad/fileui.py) の操作、[partcodec.py](../../src/watcad/partcodec.py) の変換、[storage.py](../../src/watcad/storage.py) の SQLite 入出力。[初期形式](../m24-verification.md) · [結果ソリッドと修復待ちの履歴](../m26-verification.md) |
| 技術レポート | [reports/](../../src/watcad/reports/) の `library.py` と `persistence.py` が本文・画像を管理。`references.py` が保存済みの出力を解決し、`update.py` が更新を制御 |
| テスト | [テストコード](../../tests/) · [実装と優先テストの対応表](testing-policy.md#変更影響分析) · [結果の報告](testing-policy.md#結果の報告) |

## ドキュメントを更新する

ボタンやメニューにはアプリの英語表記を使い、操作を日本語で説明します。

- [操作マニュアル](../manual/)　機能ごとの使い方を説明します。
- [チュートリアル](../tutorials/README.md)　同梱サンプルを白紙から作る手順を示します。
- [アイコン一覧](../manual/icons.md) · [入門作例](../manual/tutorial.md)　画面を変更したときに操作手順を確認します。
- [画像と図](../assets/)　`icons`、`screenshots`、`tutorials`、`diagrams` に置き、相対パスで参照します。

検証記録は各時点の結果として残します。既存の画像を参照するときは、当時の画面と現在の画面に差がある場合に注記します。
