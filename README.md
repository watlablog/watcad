<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/watcad-dark.svg">
    <img src="docs/brand/watcad.svg" width="360" alt="WATCAD">
  </picture>
</p>

<p align="center"><strong>設計・組立から静解析、技術レポートまでをひとつの 3D CAD で。</strong></p>

![WATCADの白紙画面と冷却ファン。ハブの左側は組立の3Dモデル、右側は羽根車単体のミーゼス応力分布とメッシュ](docs/assets/watcad-fan.png)

# WATCAD をはじめる

1. [構想](docs/vision.md)　今できることと今後の計画
2. [ファイル構成](docs/file-structure.md)　部品・組立・解析の関係
3. [導入](#初回ビルド)　Mac でのビルドと起動
4. [使い方](docs/README.md)　マウス操作とツールの解説
5. [チュートリアル](docs/tutorials/README.md)　白紙から作る 14 作例と、Python 計算・レポートの応用例

## 初回ビルド

現在は **Apple Silicon 搭載 Mac 向けの開発版**です。Xcode の Clang、Git、CMake 3.25 以上、uv、Python 3.12 を用意します。

ターミナルで保存先のフォルダに移動し、次のコマンドを順に実行してください。

```sh
git clone https://github.com/watlablog/watcad.git
cd watcad
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git usd-brep
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
uv sync --locked --extra gui
uv run --locked --extra gui watcad view
```

白紙の画面が開いたら **Help > Samples > Products > Cooling Fan Unit** を選びます。左ドラッグで回転、ホイールで拡大・縮小できます。

次回からは `watcad` フォルダで `.venv/bin/watcad view` を実行します。

- [環境の確認・以前のバージョンからの更新・エラーへの対処](docs/development/build.md)

### 静解析を試す（任意）

**Help > Samples > Analysis > Cantilever Bending** で、片持ち梁の計算済みの結果を表示できます。

- [梁の解析レポートを開き、数式とグラフを HTML に書き出す](docs/tutorials/cantilever-report.md)

<details>
<summary>自分で解析するためのパッケージを追加する</summary>

WATCAD を閉じ、`watcad` フォルダで次のコマンドを実行します。

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
.venv/bin/watcad view
```

- [片持ち梁を作図して、たわみを理論値と比較する](docs/tutorials/analysis-cantilever.md)
- [Simulation で材料・固定面・荷重を設定する](docs/manual/simulation-workbench.md)

</details>

← [ファイル構成](docs/file-structure.md)　｜　[目次](#watcad-をはじめる)　｜　[使い方](docs/README.md) →

## 開発者向け情報・ライセンス

- [開発者向けガイド](docs/development/README.md)
- [WATCAD 本体の MIT License](LICENSE)
- [同梱の MathJax・TeX フォントとレポート用ライブラリのライセンス](docs/development/report-rendering.md#依存関係)
- [NVIDIA USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep) などの外部依存には、それぞれのライセンスが適用されます。
