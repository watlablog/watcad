# WATCAD 変更履歴

利用者に影響する機能、変更、修正、互換性、再計算の注意点を版ごとに記録します。[リリース方針](docs/development/release-policy.md) · [導入方法](docs/installation.md)

## Unreleased

現在、次版向けに記録された変更はありません。

## 0.1.0 — 2027-01-01

[初回の PyPI 配布版](https://pypi.org/project/watcad/0.1.0/) · [公開元のソース](https://github.com/watlablog/watcad/commit/fb87069312a14784940cd1f711aec34996e1ca6d) · [検証結果と SHA-256](docs/development/pypi-release.md)

- **Part Design**　スケッチ、ソリッド加工、ShapeSet、計測、材料を使って部品を設計し、加工履歴を再編集できます。
- **Assembly Design**　部品や子組立を配置し、拘束で位置関係を定義できます。
- **Simulation**　単一 Part の PartBody に対する線形静解析を実行し、変位や応力を比較できます。
- **Python Scripts・Markdown**　計算コード、グラフ、数式、画像と設計判断を文書に残し、レポートを HTML に出力できます。

配布対象は CPython 3.12、macOS 14 以降の Apple Silicon と Linux x86_64（glibc 2.34 以降）です。Windows 向けの配布はありません。初版の公開検査では構造解析の Quick 16 件中 6 件が精度目標未達で、Full による正式判定は未実施です。
