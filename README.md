<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/watcad-dark.svg">
    <img src="docs/brand/watcad.svg" width="360" alt="WATCAD">
  </picture>
</p>

<p align="center"><strong>シミュレーションを軸に、CAD を再定義する。</strong></p>

WATCAD は、**シミュレーション駆動設計**（Simulation-Driven **Design**）を目指す 3D CAD です。

求める性能から形を考え、シミュレーションで設計案を比べ、寸法や材料を決める。WATCAD は、この一連のプロセスを CAD（Computer-Aided **Design**）における「設計」と捉えています。

部品・組立・解析のそれぞれに、Python の計算コードと、数式や図を添えた Markdown 文書を残せます。なぜその形を選んだのか、どの計算を根拠に仕様を決めたのかを、モデルからたどれます。

**設計理由が CAD に紐づく。** それが WATCAD の目指す設計環境です。

![WATCADの白紙画面と冷却ファン。ハブの左側は組立の3Dモデル、右側は羽根車単体のミーゼス応力分布とメッシュ](docs/assets/watcad-fan.png)

# WATCAD をはじめる

1. [構想](docs/vision.md)　今できることと今後の計画
2. [ファイル構成](docs/file-structure.md)　部品・組立・解析の関係
3. [導入](#インストール)　対応環境と起動方法
4. [使い方](docs/README.md)　マウス操作とツールの解説
5. [チュートリアル](docs/tutorials/README.md)　公開版の 16 作例と開発版の機構解析 2 作例

## インストール

**WATCAD 0.1.0** は PyPI からインストールできます。GUI、静解析、Python Scripts、Markdown が標準で使えます。

**CPython 3.12** と、Apple Silicon 搭載 Mac（macOS 14 以降）または Linux x86_64（glibc 2.34 以降）が必要です。Linux では先に [描画用ライブラリを確認](docs/installation.md#linux-の準備)してください。

空の作業フォルダで次のコマンドを実行します。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install watcad
watcad view
```

起動したら **Help > Samples > Products > Cooling Fan Unit** でファンを開きます。左ドラッグで回転、ホイールでズームできます。

- [pip・uv による導入と Linux の準備](docs/installation.md)
- [PyPI の配布ファイル](https://pypi.org/project/watcad/0.1.0/#files) · [対応環境と検証記録](docs/development/platform-support.md)
- [静解析を試す](#静解析を試す任意)

## 初回ビルド

ソースから開発する場合の手順です。PyPI から導入した方はこの節を飛ばせます。Apple Silicon 搭載 Mac に Xcode の Clang、Git、CMake 3.25 以上、uv、Python 3.12 を用意します。

ターミナルで保存先のフォルダに移動し、次のコマンドを順に実行してください。

```sh
git clone https://github.com/watlablog/watcad.git
cd watcad
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git usd-brep
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
uv sync --locked
uv run --locked watcad view
```

次回からは `watcad` フォルダで `.venv/bin/watcad view` を実行します。

- [環境の確認・以前のバージョンからの更新・エラーへの対処](docs/development/build.md)

## 静解析を試す（任意）

**Help > Samples** で片持ち梁の作例を開けます。各段階の完成品があるので、計算済みの結果を使って途中から始められます。

1. [Simulation ｜ 100 N と 50 N で梁のたわみを比較する](docs/tutorials/analysis-cantilever.md)
2. [Python Scripts ｜ 解析値と理論値をグラフに重ねる](docs/tutorials/python-cantilever.md)
3. [Markdown ｜ たわみの上限から梁の高さを検討し、採否の理由を残す](docs/tutorials/cantilever-report.md)

静解析の実行に必要な Python パッケージも標準で入ります。

- [Simulation で材料・固定面・荷重を設定する](docs/manual/simulation-workbench.md)

← [ファイル構成](docs/file-structure.md)　｜　[目次](#watcad-をはじめる)　｜　[使い方](docs/README.md) →

## 開発者向け情報・ライセンス

- [開発者向けガイド](docs/development/README.md)
- [Wheel の同梱物とライセンス](THIRD_PARTY_NOTICES.md)
- [WATCAD 本体の MIT License](LICENSE)
- [同梱の MathJax・TeX フォントとレポート用ライブラリのライセンス](docs/development/report-rendering.md#依存関係)
- [NVIDIA USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep) などの外部依存には、それぞれのライセンスが適用されます。
