# WATCAD 変更履歴

利用者に影響する機能、変更、修正、互換性、再計算の注意点を版ごとに記録します。[リリース方針](docs/development/release-policy.md) · [導入方法](docs/installation.md)

## Unreleased

- [3D 剛体の運動学（Kinematics）](docs/manual/kinematics.md) を Python で計算できます。7 種類のジョイント、歯車・ラック・ねじの運動伝達、自由度と特異点の診断に対応しました。
- Product から **Start → Simulation → Insert → Mechanism Analysis → Kinematics** で、確定した配置にジョイントと駆動条件を設定できます。複数ケースでの機構の共有・複製、診断、計算、最大値の確認に対応しました。
- 機構と計算結果を Product 参照の `.watSim`（形式 7）に保存できます。再生、コマ送り、時刻ごとの数値確認と、Python Scripts でのグラフ作成、Markdown への引用に対応しました。従来の静解析の読込・保存形式は維持しています。
- `watcad verify kinematics --full` で標準 16 モデルを理論式と比較し、HTML・JSON・CSV を出力できます。
- **Help → Samples → Simulation** に計算済みの [Inclined Fan](docs/tutorials/simulation-inclined-fan.md) と [Slider Crank](docs/tutorials/simulation-slider-crank.md) を追加しました。回転数を変えて再計算し、解析・組立・部品を新しいフォルダにまとめて保存できます。
- 機構解析を開き直したとき、同じ参照面から得た位置や方向の丸め差だけで **Update Required** が付く問題を修正しました。

## 0.1.0 — 2027-01-01

[初回の PyPI 配布版](https://pypi.org/project/watcad/0.1.0/) · [公開元のソース](https://github.com/watlablog/watcad/commit/fb87069312a14784940cd1f711aec34996e1ca6d) · [検証結果と SHA-256](docs/development/pypi-release.md)

- **Part Design**　スケッチ、ソリッド加工、ShapeSet、計測、材料を使って部品を設計し、加工履歴を再編集できます。
- **Assembly Design**　部品や子組立を配置し、拘束で位置関係を定義できます。
- **Simulation**　単一 Part の PartBody に対する線形静解析を実行し、変位や応力を比較できます。
- **Python Scripts・Markdown**　計算コード、グラフ、数式、画像と設計判断を文書に残し、レポートを HTML に出力できます。

配布対象は CPython 3.12、macOS 14 以降の Apple Silicon と Linux x86_64（glibc 2.34 以降）です。Windows 向けの配布はありません。初版の公開検査では構造解析の Quick 16 件中 6 件が精度目標未達で、Full による正式判定は未実施です。
