# WATCAD をインストールする

[WATCAD トップ](../README.md) ・ [操作マニュアル](README.md) ・ [チュートリアル](tutorials/README.md)

[WATCAD 0.1.0](https://pypi.org/project/watcad/0.1.0/) を PyPI から導入し、サンプルを開くまでの手順です。ソースから開発する場合は [Mac での初回ビルド](../README.md#初回ビルド) を参照してください。

## 必要な環境

| 項目 | 初回の配布対象 |
|---|---|
| Python | 64 bit CPython 3.12、標準の ABI |
| macOS | 14 以降、Apple Silicon の arm64 ネイティブ環境 |
| Linux | x86_64、glibc 2.34 以降。実機確認の基準は Ubuntu 24.04 Desktop |
| 画面 | Qt 6 と OpenGL を利用できるデスクトップ。NVIDIA GPU は不要 |

GUI・解析・グラフ・文書表示の依存パッケージも入ります。ダウンロードは数百 MB、展開とキャッシュを含め数 GB の空き容量を用意してください。コンパイラ、USD BRep の取得、AI アカウントは通常の導入には不要です。0.1.0 には Windows、Intel Mac、Linux ARM、musl 環境向けの配布ファイルはありません。

### Linux の準備

`uname -m` が `x86_64`、`ldd --version` で glibc の版を確認します。Ubuntu 24.04 の例です。必要なシステムパッケージが足りない場合に管理者が実行します。

```sh
sudo apt update
sudo apt install python3.12-venv libgl1 libglu1-mesa libegl1 libxkbcommon-x11-0 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-shape0 libxcb-xinerama0 \
  libxcb-render-util0 libxrender1 libsm6 libdbus-1-3
```

通常のデスクトップ利用者で起動します。AI のログインを保存する場合はセッションの D-Bus と Secret Service、ロック解除済みの既定キーリングを用意します。利用できない場合の一時ログインは [AI の使い方](manual/ai.md) を参照してください。

## 新しい仮想環境に導入する

空の作業フォルダで次のどちらかを実行します。旧試験用 Wheel にも同じ版番号のものがあるので、新しい環境を使ってください。

### pip

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install watcad
python -m pip check
watcad view
```

### uv

```sh
uv venv --python 3.12
uv pip install watcad
uv pip check
.venv/bin/watcad view
```

次回からは同じフォルダで `.venv/bin/watcad view` を実行します。白紙の画面から **Help → Samples → Parts → Four-Hole Plate** で、穴が 4 つあるプレートを開いてみましょう。**Simulation → Cantilever Bending** で静解析の計算と結果表示も試せます。

- [GUI の使い方](README.md)
- [Python Scripts の計算例](tutorials/python-cantilever.md)
- [Markdown で設計理由を記録する](tutorials/cantilever-report.md)
- [コマンドで解析する](manual/simulation.md)

## うまく起動しないとき

| 症状 | 確認すること |
|---|---|
| `No matching distribution found` | 公開済みの版、`.venv/bin/python -V`、OS と CPU の組合せを確認。Mac は `uname -m` が `arm64` か確認 |
| `watcad: command not found` | 仮想環境を有効にするか `.venv/bin/watcad view` を実行 |
| `libGLU.so.1` や `xcb` が見つからない | Linux のシステムライブラリとデスクトップセッションを確認。描画やサンドボックスを無効化する環境変数は不要 |
| 導入済みの依存が競合する | `.venv/bin/python -m pip check` または `uv pip check` で対象を確認し、新しい環境でやり直す |

Matplotlib のキャッシュは macOS の `~/Library/Caches/WATCAD/matplotlib`、Linux の `$XDG_CACHE_HOME/watcad/matplotlib`（既定は `~/.cache/watcad/matplotlib`）です。`MPLCONFIGDIR` の指定を優先します。形状エラーのログは macOS の `~/Library/Logs/WATCAD`、Linux の `$XDG_STATE_HOME/watcad`（既定は `~/.local/state/watcad`）です。解析の出力先やユーザー文書の保存先は別に指定できます。
