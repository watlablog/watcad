# watcad
An AI-native, cross-platform 3D CAD system powered by NVIDIA SMLib, featuring parametric and direct modeling, Python automation, and conversational design with LLM.

現在はmacOS Apple Silicon上で、SMLibのビルド・C++動作確認（M0）、Pythonによる形状検証と画像付きレポート（M1）、操作できる3Dビューア（M2）を実装しています。寸法・履歴の編集は後続段階です。

## 3Dビューアを開く

下記の「画像と計測レポートを作る」と同じ公式SMLibソースとビルド環境が必要です。GUIは追加オプションで導入します。

```sh
uv sync --locked --extra gui
uv run --locked --extra gui watcad view --holes 4
```

起動時にSMLibで穴なし・1穴・4穴の形状を生成・検証します。画面上部で切り替えられます。左のツリーと3Dの選択が連動し、右側に体積・重心・外形を表示します。面／稜線の選択モードを切り替えてクリックしてください。上面を選ぶと面全体が強調されます。

| 入力 | 動作 |
|---|---|
| 左クリック／背景クリック | 選択／選択解除 |
| 中クリック／中ドラッグ | 指定した回転中心を画面中央へ移動／パン |
| 左ドラッグ | 回転（ドラッグせずクリックすると選択） |
| 中を保持＋左または右を押してドラッグ | 回転 |
| 中を保持→右または左を1回クリックして離す→上下ドラッグ | ズーム |
| Ctrl＋中ドラッグ | ズーム（MacではControlキー） |
| ホイール | ズーム |
| Option＋左ドラッグ | 回転 |
| トラックパッドの2本指スクロール／ピンチ | パン／ズーム |
| Esc／F3 | 選択解除・操作取消／ツリー表示切替 |

「全体表示」でカメラを合わせ直せます。斜視・上・正面・右側面は平行投影です。真上から4穴の空所を確認でき、回転すると穴の内壁を選択できます。ドラッグで形状自体は変わりません。面と稜線の番号は表示中の形状だけの番号で、形状切替時に選択を解除します。

中クリックした点が3Dビューの中央へ移動し、その点を中心に回転します。表示の向きと倍率は保ちます。背景をクリックした場合は、現在の回転中心と同じ奥行きの点を使います。3Dビュー右上にはグローバル座標のXYZ軸を常時表示し、ビューの回転に合わせて向きが変わります。

実際のMacのデスクトップ上でGUIテストを実行する場合：

```sh
uv run --locked --extra gui pytest -q
```

Qtイベントによる操作テストとApple M3での実描画を確認済みです。実物のマウス・トラックパッドを使う手動確認の手順と未確認事項は [M2の記録](docs/m2-verification.md) に記載しています。

## 画像と計測レポートを作る

前提：macOS arm64、XcodeのClang、Git、CMake 3.25以上、uv、Python 3.12。検証済み環境はmacOS 14.5、Clang 16、CMake 3.30.5、Python 3.12.4です。

リポジトリ直下に公式SMLibソースを用意します。既存コピーがある場合は未コミット変更を確認し、上書きしないでください。

```sh
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
```

次にプロジェクト専用の仮想環境を構築します。初回は依存取得の通信と、ネイティブ拡張のコンパイルが必要です。premake・Packman・OpenUSDは使用しません。

```sh
uv sync --locked
uv run --locked watcad verify --output .local/m1
```

最後に表示される `report.html` をブラウザで開いてください。macOSでは `open <表示されたreport.htmlのパス>` でも開けます。

- 穴なし・1穴・4穴の100×60×10 mmの板を、同じ視点と縮尺で比較します。
- 各形状の斜視図・上面図・Z=5 mm断面図、体積・重心・外形・合否を確認できます。
- HTMLには9枚の画像を埋め込んでおり、サーバーやネット接続なしで開けます。
- 同じ出力フォルダにPNG、`measurements.json`、ネイティブBRep（`.smb`）、メッシュ（`.npz`）も保存します。
- 1穴は(10,10)、4穴は四辺から10 mm、穴径は6 mm。1穴の重心は板中央から移動します。
- 実行ごとに新しい出力フォルダを作ります。必須検査に不合格があれば理由を記録し、終了コード1を返します。

`.smb` はSMLibの実形状の保存復元を調べる検証ファイルです。WATCADの履歴付き文書形式ではありません。現在のコマンドは固定した3ケースの検証専用で、任意形状の編集APIではありません。

## テストとビルド

```sh
uv run --locked pytest -q
```

M0のC++だけのビルド・テストも引き続き実行できます。Python拡張は追加しません。

```sh
cmake -S tools/smlib-native -B .local/m0-cmake/release \
    -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64
cmake --build .local/m0-cmake/release --parallel 4
ctest --test-dir .local/m0-cmake/release -V --output-on-failure
```

公式ソースは指定コミットの追跡ファイルが未変更であることを構成時に確認します。別配置の場合はCMakeの `WATCAD_USD_BREP_SOURCE_DIR` で指定できます。
Python拡張はscikit-build-coreとpybind11でビルドし、SMLib・SM_APIの共有ライブラリと一緒に仮想環境へ配置します。カーネル呼出しは直列で、Pythonへはコピーした座標と計測値だけを返します。

C++接続やCMake定義を変更した場合は、`uv sync --locked --reinstall-package watcad` で拡張を再ビルドしてください。

生成物・外部ソース・仮想環境・キャッシュはGit管理対象外です。依存バージョンは `uv.lock` と `pyproject.toml` で固定しています。

検証の詳細：[M0の記録](docs/m0-verification.md) / [M1の記録](docs/m1-verification.md) / [M2の記録](docs/m2-verification.md)
