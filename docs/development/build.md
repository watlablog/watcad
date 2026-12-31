# ビルドと更新

[開発者向けガイド](README.md) · [テスト方針](testing-policy.md) · [テストと計測](testing.md) · [操作マニュアル](../README.md)

- [初回ビルド](../../README.md#初回ビルド)　WATCAD と USD BRep を取得して起動する
- [静解析の導入](../../README.md#静解析を試す任意)　解析条件を変えて再計算する
- [ネイティブ拡張の再ビルド](#ネイティブ拡張を再ビルドする)　以前のバージョンから更新する
- [OS 別のビルド条件](platform-support.md) · [GitHub Actions の手順](github-actions.md) · [Part の互換性試験](compatibility.md)
- [エラーへの対処](#つまずいたとき)

## Mac の環境を確かめる

```sh
uname -s
uname -m
sw_vers
xcode-select -p
xcrun --find clang++
clang++ --version
git --version
cmake --version
uv --version
uv python find 3.12
```

対象は `Darwin` / `arm64`、Clang、Git、CMake 3.25 以上、uv と Python 3.12 です。
`.python-version` と [pyproject.toml](../../pyproject.toml) の指定を使います。
macOS 14.5、Apple Clang 16、CMake 3.30.5、Python 3.12 系で動作を確認しています。
`x86_64` と表示されたら、Apple Silicon 上でターミナルが Rosetta を経由していないか確認してください。

## USD BRep の配置

以降のコマンドは WATCAD のリポジトリ直下で実行してください。
`usd-brep` は別の Git リポジトリです。初回ビルドでは WATCAD と USD BRep をそれぞれ取得します。取得済みのコピーを使う場合は、配置とコミットを確認してください。

```sh
git -C usd-brep rev-parse --show-toplevel
git -C usd-brep rev-parse HEAD
git -C usd-brep status --short
git -C usd-brep diff --stat HEAD
```

最初の出力が `watcad/usd-brep` を指し、HEAD が
`9701dd0cf4b8f4fe379290b3032e9407deb220df`（Release 1.0.2）で、
最後のコマンドが空なら構成時のコミット・差分検査に適合します。
さらに、`source/SMLib` と `source/SM_API` の `inc`・`src` に未追跡ファイルがあると構成が止まります。無視対象ファイルも含め、ビルドに別の入力が混じることを防ぐためです。対象外のディレクトリにある `??` の生成物はこの検査に影響しません。
追跡ファイルに変更があるときはその作業を保全し、別の場所に新しいコピーを用意します。
CMake の単体構成では `-DWATCAD_USD_BREP_SOURCE_DIR=/absolute/path/to/usd-brep` で場所を指定できます。

## CADワークベンチを開く

この手順はアプリを実際に起動する場合に使います。起動せずに検証する場合は [テスト環境の準備](testing.md#環境を準備する) に進みます。

```sh
uv sync --locked --extra gui
uv run --locked --extra gui watcad view
```

初回の `sync` で依存パッケージを取得し、SMLib、SM_API、Python 拡張をコンパイルします。WATCAD 側の CMake 設定を使うため、premake、Packman、OpenUSD の準備は不要です。

GUI には PySide6、PyVista、PyVistaQt、VTK を使います。白紙で起動したら **File > New Part** を選ぶか、**Help > Samples > Parts** で **Four-Hole Plate** をクリックします。
最初からサンプルを開く場合のコマンドは次のとおりです。

```sh
uv run --locked --extra gui watcad view --holes 4
```

`uv run --locked --extra gui python -m watcad.cli view` でも同じ画面が開きます。
`.venv` を準備済みなら `.venv/bin/python -m watcad.cli view` でも起動できます。

## ネイティブ拡張を再ビルドする

C++ 接続や CMake 設定に変更があるときは、WATCAD を閉じてソースを更新し、利用する機能に合わせて次のどちらかを実行します。以前のバージョンでビルドした環境では、円形パターンの不等ピッチや Body 全体の反復、3D スプライン、サーフェス、計測、ブーリアン演算、複数ソリッドへの対応を初めて取り込むときも再ビルドしてください。

**CAD と計算済みの解析結果の閲覧**

```sh
uv sync --locked --extra gui --reinstall-package watcad
```

**CAD と静解析の実行**

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
```

どちらも `.venv/bin/watcad view` で起動できます。

scikit-build-core が [WATCAD の CMake 定義](../../tools/smlib-native/CMakeLists.txt) を読み、
Release / arm64 で pybind11 の `_watcad_native` と共有ライブラリをビルドします。
作業ディレクトリは `.local/m1-build/`、インストール先はプロジェクト内の `.venv` です。
アプリの通常起動に C++ 単体テストのビルドは不要です。
公式 Packman で指定の premake を取得できなかった経緯と、対象を限定した CMake 構成の根拠は [M0](../m0-verification.md) にあります。

## つまずいたとき

| 症状 | 確認と対処 |
|---|---|
| `Expected USD BRep commit …` | WATCAD 本体と `usd-brep` の両方を Git で取得したか確認。上記の HEAD と配置を照合する |
| `unmodified tracked USD BRep source files` | `git -C usd-brep diff HEAD` で追跡ファイルの変更を確認。変更を残して別コピーを用意する |
| `missing … native sources` / `missing … fixtures` | 公式コピーの `source/SMLib`、`source/SM_API`、`tests/prog_test`、`TestFiles/pt_TestFiles` の有無を確認する |
| `single-configuration Release` | 単体構成では [指定の CMake コマンド](testing.md) で、別の空の出力先に構成する |
| `No module named PySide6` など | GUI 付きの `sync` と `run` の両方に `--extra gui` を付ける。仮想環境と実行中の Python が同じか確認する |
| `_watcad_native` が読み込めない | 上記の再ビルド後に [計測レポート](testing.md) を試し、GUI とカーネルの問題を切り分ける |
| 起動後に画面が白い | 初期状態。`File` メニューで部品を開くと 3D 表示が有効になる |

[開発者向けガイド](README.md) · [テスト方針 →](testing-policy.md)
