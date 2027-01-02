# WATCAD Wheel の著作権表示

この文書は Wheel の `watcad/licenses/` に収録します。表中のパスは `.whl` を ZIP として開いたときの収録先です。各ライセンスの全文と著作権表示は、該当するファイルを参照してください。

## Wheel に含まれるもの

| 対象 | 版・ライセンス | 収録先 |
|---|---|---|
| WATCAD 本体 | MIT | `watcad-<version>.dist-info/licenses/LICENSE` |
| [NVIDIA USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep/tree/9701dd0cf4b8f4fe379290b3032e9407deb220df) の SMLib と SM_API | `9701dd0cf4b8f4fe379290b3032e9407deb220df` · Apache-2.0 | `watcad/licenses/USD-BRep-Apache-2.0.txt` |
| [pybind11](https://github.com/pybind/pybind11/tree/v3.1.0) のヘッダーから生成した Python 拡張 | 3.1.0 · BSD-3-Clause | `watcad/licenses/pybind11-LICENSE.txt` |
| [MathJax](https://github.com/mathjax/MathJax-src) と [TeX フォント](https://github.com/mathjax/MathJax-fonts) | 4.1.3 · Apache-2.0、フォントのアウトラインには SIL OFL 1.1 も付属 | `watcad/reports/mathjax/` の `LICENSE.txt`、`NOTICE.txt`、`OFL.txt` |

WATCAD は NVIDIA の固定版ソースから幾何カーネルをビルドし、2 つの共有ライブラリと `_watcad_native` を収録します。OpenUSD と oneTBB は同梱しません。上流の構成全体については [USD BRep の Third-Party Notices](https://github.com/NVIDIA-Omniverse/usd-brep/blob/9701dd0cf4b8f4fe379290b3032e9407deb220df/THIRD_PARTY_NOTICES.md) に記載があります。

ビルド時に WATCAD は `SmFilletStandardSolver.cpp` のコピーへ退化したノット区間の検査を追加します。Linux ではヘッダー名の大文字と小文字の違いを吸収する `smTol.h` を作成します。変更方法は [CMake の設定](https://github.com/watlablog/watcad/tree/main/tools/smlib-native/cmake) にあります。

数式の描画には MathJax の一部を選択し、SVG 変換用にまとめて圧縮した `renderer.js.gz` を使います。変更内容、再生成方法、原著作者の表示は同じディレクトリの `NOTICE.txt` にあります。

## 標準インストールで別途取得する主な依存パッケージ

以下は `pyproject.toml` と `uv.lock` に対応する依存先の整理です。各パッケージの配布物に付属するライセンス、追加の著作権表示、同梱ライブラリの条件も確認してください。

| 用途 | パッケージとライセンス表示 |
|---|---|
| 数値計算・グラフ | NumPy と SciPy は BSD-3-Clause を中心に複数のライセンスを含みます。Matplotlib には独自のライセンスと同梱フォント等の表示があります。 |
| 技術文書 | markdown-it-py、mdit-py-plugins、quickjs-ng は MIT、Pygments は BSD-2-Clause、Pillow は MIT-CMU。 |
| GUI・可視化 | PySide6 と shiboken6 のメタデータは LGPL-3.0-only、GPL-2.0-only、GPL-3.0-only の選択制。Qt 本体や各モジュールの条件は個別に確認します。VTK は BSD-3-Clause、PyVista と PyVistaQt は MIT。 |
| 動画出力 | PySide6 Addons の [Qt Multimedia](https://doc.qt.io/qt-6/qtmultimedia-index.html#licenses-and-attributions) と FFmpeg バックエンドを使用します。Qt 6.12.1 の macOS・Linux 検証環境では FFmpeg 9.0.2 が LGPL-2.1-or-later と表示されます。WATCAD の Wheel に FFmpeg の実行ファイルやライブラリを含めません。 |
| 認証 | PyJWT、pyobjc-framework-Security は MIT、Linux の SecretStorage は BSD-3-Clause、cryptography は Apache-2.0 または BSD-3-Clause。 |
| 静解析 | scikit-fem は BSD-3-Clause。Gmsh は GPL-2.0-or-later で、対象を限定した例外条項があります。Gmsh 4.15.2 の配布物では `share/doc/gmsh/LICENSE.txt` に全文があります。 |

## 配布形態を変更するとき

- ソースからのビルドでは、取得した固定版のライセンスとソース内の著作権表示を保持します。上流のソースを修正する場合は、変更箇所と内容を記録し、同梱する表示も見直します。
- 公開リポジトリの試験用 Artifact でも、保存前に Wheel の収録物、ネイティブ依存、ライセンス全文と表示を確認します。保管期間は 7 日間です。
- 依存先やランタイムを一体化する場合は、OS ごとの実ファイルを棚卸しします。特に Qt の各モジュール、Gmsh との連携と例外の適用範囲、対応するソースの提供、ライブラリの差し替え、BLAS やコンパイラのランタイムの条件は再確認事項です。
- 動画機能の配布時は [FFmpeg のビルド構成とライセンス](https://ffmpeg.org/legal.html) を確認します。H.264 などの動画圧縮規格には特許や使用料が関係する場合があり、[Qt のライセンスに使用料は含まれません](https://doc.qt.io/qt-6/qtmultimedia-index.html#licenses-and-attributions)。OS のエンコーダを利用する場合も、配布地域や利用形態に応じて適用条件を確認します。
- PyPI 公開の前に、修復後のバイナリと依存先を確認します。各配布経路について、最終的な Wheel やインストーラー単体で必要な表示・条件が揃うかをあらためて確認します。
