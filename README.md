# WATCAD

WATCAD は、スケッチと加工履歴から機械部品を作る 3D CAD です。
Python で操作画面と履歴を管理し、NVIDIA USD BRep の SMLib でソリッドを生成します。
寸法や拘束を編集して後続の加工を更新でき、複数の部品を並べて比較できます。

現在は Apple Silicon 搭載 Mac で動く開発版です。将来は Python による設計の自動化や
AI との対話による編集に加え、部品を組み合わせる Product と、形状に解析結果を紐付ける Analysis を構想しています。

![WATCADで開いた4穴プレート。左のツリーに押し出し、穴加工、4段階のフィレットが並ぶ](docs/assets/screenshots/plate.png)

**[操作マニュアル](docs/README.md)** · [4穴プレートを作る](docs/manual/tutorial.md) · [開発者向けガイド](docs/development/README.md)

## 初回ビルド

macOS のターミナルで、次の環境を用意してください。

- Apple Silicon のネイティブ環境（`uname -m` が `arm64`）
- Xcode の Clang、Git、CMake 3.25 以上
- uv、Python 3.12（プロジェクト用の仮想環境は uv が作成）

### 1. WATCAD と形状カーネルを取得する

```sh
git clone https://github.com/watlablog/watcad.git
cd watcad
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git usd-brep
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
```

`usd-brep` は WATCAD とは別のリポジトリです。すでに取得済みなら、
[コミットと変更の有無を確認](docs/development/build.md)してから進めてください。

### 2. ビルドして起動する

```sh
uv sync --locked --extra gui
uv run --locked --extra gui watcad view
```

初回の `sync` で依存パッケージを取得し、SMLib、SM_API、Python 拡張をコンパイルします。
WATCAD 側の CMake 設定を使うため、premake、Packman、OpenUSD の準備は不要です。
次回からは `watcad` フォルダで 2 行目だけを実行します。

[環境の確認・再ビルド・エラー対処](docs/development/build.md) · [動作テスト・計測レポート](docs/development/testing.md)

## 最初の操作

起動時は白紙です。画面上部の `File` メニューから部品を開くとツールが使えるようになります。

| 試したいこと | 操作 |
|---|---|
| サンプルを回してみる | `File > Open Four-Hole Sample` を選び、3D 画面を左ドラッグ。ホイールで拡大・縮小 |
| 板の厚さを変える | ツリーの `Pad.1` をダブルクリックし、`Length` を `12` mm に変更。`Preview` で確認して `OK` |
| 部品を一から作る | `File > New Part` で `XY plane` を選んで `Sketch` を開始。[図解付きの作例](docs/manual/tutorial.md)へ |
| 履歴ごと保存する | `File > Save As…` で `.watPart` を作成。再編集は `File > Open…` から |

標準サンプルを開いた状態で起動するには、次のコマンドを使います。

```sh
uv run --locked --extra gui watcad view --holes 4
```

冒頭の画像は、標準サンプルに丸みを加えた [Plate R1.watPart](docs/m24/Plate%20R1.watPart) です。
`File > Open…` から開けます。黄色い `Warning` は指定半径を保って再計算できたことを示します。
変更を残すときは `Save As…` で自分用の部品を作成してください。

## ドキュメント

- [マウスとトラックパッド](docs/manual/navigation.md) · [アイコン一覧](docs/manual/icons.md) · [ショートカット](docs/manual/shortcuts.md)
- [スケッチの作図](docs/manual/sketcher.md) · [押し出しと切削](docs/manual/pad-pocket.md) · [複数部品の表示](docs/manual/windows.md)
- [操作で困ったとき](docs/manual/troubleshooting.md) · [開発・検証記録](docs/development/verification.md)

## ライセンス

WATCAD 本体は [MIT License](LICENSE) で提供します。
[USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep) などの外部依存にはそれぞれのライセンスが適用されます。
