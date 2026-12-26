# 開発者向けガイド

[WATCAD](../../README.md) · [操作マニュアル](../README.md)

新しい Mac での最短手順は [README の初回ビルド](../../README.md#初回ビルド) にあります。
すでに手元にソースがある場合は、次の目的から選んでください。

| 目的 | 読むページ |
|---|---|
| 指定版のソースを確認する、ネイティブ拡張を更新する、起動できない原因を調べる | [ビルドと更新](build.md) |
| GUI を起動する前に実形状と計測値を確かめる、テストやマニュアル用の撮影を再現する | [検証の実行方法](testing.md) |
| 線形静解析の精度、収束、未達の内訳を確認する | [構造解析の検証記録](structural-verification.md) · [全 72 条件の実測値](structural-verification.csv) |
| Python Console と AI が共有する作図関数、引数、寸法や制約の指定方法を調べる | [WATCAD Python API](python-api/README.md) |
| 仕様の経緯、手動確認の手順、画像や当時の制約を調べる | [M0〜M29 の検証索引](verification.md) |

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
| テスト | [tests](../../tests/) の単体テストと Mac デスクトップ上の統合テスト |

## ドキュメントを更新する

現行の操作は [docs/manual](../manual/) に日本語で記載し、ボタンやメニューにはアプリの英語表記を使います。
画面を変更したときは [アイコン一覧](../manual/icons.md) と [入門作例](../manual/tutorial.md) の動線も確認してください。
図は [assets](../assets/) の `icons`、`screenshots`、`tutorials`、`diagrams` に置き、相対パスで参照します。
検証記録は各時点の結果として残します。既存の画像を参照するときは、当時の画面と現在の画面に差がある場合に注記します。
