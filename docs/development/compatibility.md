# 64 bit 識別子と Part の往復試験

[開発者向けガイド](README.md) · [対象 OS と検証状況](platform-support.md) · [GitHub Actions](github-actions.md)

**保存した図形の意味を再編集後まで保つこと**が合格条件です。例えば、穴の支持面が隣の板に変わっても、板の体積や面数は同じことがあります。そのため、ID の一致に加えて、面の位置、辺の両端、寸法変更への追従を確かめます。

## Windows の long と識別子

macOS arm64 と Linux x86_64 では `long` は 64 bit（LP64）、Windows x64 では 32 bit（LLP64）です。SMLib の `SmTagAttribute` は `long` を使います。例えば `7` と `4294967303` は下位 32 bit だけ見ると区別できません。

1. WATCAD は部品内の加工・面の役割などの識別子を C++ では `std::int64_t`、Python では整数として受け渡します。面は加工 ID と役割 ID の組で識別します。0 は未割当用に予約し、演算で表現範囲を超える値は拒否します。
2. SMLib へ渡すときだけ、`long` が狭い環境では [TagTable](../../tools/smlib-native/identifiers.h) で正の一時番号へ変換します。同じ評価中はブーリアンの両側を含む全 Body で一つの表を使います。64 bit の `long` では元の値を直接渡します。
3. [タグの読戻し](../../tools/smlib-native/tags.inc)では種類を確認し、一時番号は作成元の世代と照合してから元の ID に戻します。未知の番号、異なる世代、表の上限はエラーです。入れ子の評価から例外で戻った場合も外側の表を復元します。計測用に保持した形状は `MeasureContext` がその表も保持します。
4. [.watPart の履歴と形状検証値](../../src/watcad/partcodec.py)には復元後の ID を使います。[結果ソリッド](../../tools/smlib-native/solid.inc)では BRep 用の面番号を独立して割り当てます。Windows でテキストの BRep を書き出すときは改行を LF に統一します。

### 最初に実行する検査

[ビルドに必要な環境と固定版の USD BRep](build.md) を用意し、WATCAD の Git ルートで実行します。以下は Mac の例です。CMake 構成時には USD BRep を検査しますが、このターゲットだけなら SMLib 本体のコンパイルは不要です。

```sh
work=$(mktemp -d)
cmake -S tools/smlib-native -B "$work/tags" -DCMAKE_BUILD_TYPE=Release
cmake --build "$work/tags" --target watcad_tag_tests --parallel 2
ctest --test-dir "$work/tags" -R '^watcad_tags$' --no-tests=error --output-on-failure
```

[CTest の検査](../../tools/smlib-native/tag_tests.cpp)は `2^31`、`2^32`、`2^53` 付近と符号付き 64 bit の最大値を含みます。下位 32 bit が同じ複数の値、割り当て順、世代違い、容量超過も調べます。

次に、新しいネイティブ拡張と pytest を入れた検証専用の環境で実行します。`.venv` が通常作業用なら、以下の Python パスを検証用に置き換えてください。

```sh
.venv/bin/python -IB -m pytest -q -p no:cacheprovider \
  tests/test_native_portability.py tests/test_ci_compatibility.py
```

- [ネイティブ拡張の検査](../../tests/test_native_portability.py)は ID を `7`、`2^32 + 7`、`2^53 + 7` とした 3 個の Pad で、支持面、面と辺の色、端点、保存した検証値を照合します。さらに As Result、計測、再入時の例外、従来の円形パターンの役割 ID、日本語と空白を含むパスを検査します。
- Mac で `uv build --wheel` に `-Ccmake.define.WATCAD_FORCE_NARROW_TAGS=ON` を加えると、一時番号への変換を強制できます。通常版とファイル名が同じなので、別のビルド先、出力先、仮想環境を使います。これは変換処理の検査です。MSVC の ABI や Windows の DLL・ファイル操作は Windows で確認します。
- [転送手順の単体テスト](../../tests/test_ci_compatibility.py)は破損、誤った SHA、run、カーネル、重複や欠落を検出し、模擬データで全経路を数えます。OS 間の成功件数には算入しません。

## フィレット再構築時の境界検査

[Windows の実行記録](https://github.com/watlablog/watcad/actions/runs/52888873719/job/163735779939)では、旧版の `Plate R1.watPart` を再構築する際に、SMLib の `SmFilletStandardSolver.cpp` 3328 行でアクセス違反が起きました。面の識別子とは別に、曲線の区間を指す添字にも OS 間の型幅の違いが影響します。

フィレットの境界曲線で、許容差内のノットをまとめた後に正の長さの区間がないと、最長区間の終点 `lMaxSpan` は 0 のままです。`ULONG` の減算 `lMaxSpan - 1` は Windows では 4,294,967,295 になり、配列の範囲を外れます。他の OS でも無効な添字です。

[ビルド時の差分](../../tools/smlib-native/cmake/FilletSpan.cmake)は固定版のソースを照合し、円弧断面とブレンド断面の両方で、区間がなければ添字計算の前に既存の `SM_ERR` を返します。変更対象はビルド先のコピーだけです。上流への修正提案は、両箇所にこの境界検査を追加し、[縮退した曲線の最小再現例](../../tools/smlib-native/fillet_tests.cpp)を回帰試験に加えることです。上流版を更新する際は、この試験と旧版プレートの読み込みを再確認し、修正済みならコピー処理を外します。

CI は各 Wheel のビルド時に `watcad_fillet_span` を実行します。単独で検査する場合は、ビルド用の空のディレクトリで次の手順を使います。

```sh
work=$(mktemp -d)
cmake -S tools/smlib-native -B "$work" -DCMAKE_BUILD_TYPE=Release -DWATCAD_TEST_FILLET=ON
cmake --build "$work" --target watcad_fillet_tests --parallel 2
ctest --test-dir "$work" -R '^watcad_fillet_span$' --no-tests=error --output-on-failure
```

## 4 モデルの再編集

[compatibility.py](../../tools/ci/compatibility.py) が各 OS 上で新しい試験用 Part を生成します。数値の単位は mm と度です。

| 試験 | 相手側で変更する値 | 重点的に照合する対象 |
|---|---|---|
| `plate` | 4 穴プレートの厚さ 10 → 14 | スケッチ支持面、4 穴の中心と半径、外側の縦辺 |
| `fillet` | 同じ板の厚さ 10 → 14、上面の R1 → R1.25 | フィレット面の識別と色、短くなる縦辺 |
| `boolean` | Remove の工具の手前側を Y=25 → 23、奥側は Y=35 | 除去後の内壁を支持するスケッチの位置・向き、開口の辺 |
| `pattern` | 厚さ 3 → 5、4 個 → 5 個、最初の間隔 60° → 70° | 反復先の面、回転後の辺、後続 Pocket、増えた配置の役割 ID |

全モデルで、移植前の Mac 版（`7c5e8a5`）を基準にした整数トポロジーの SHA-256 と面の色を照合します。要素数が変わる円形パターンには編集後の基準値もあります。座標・方向は距離 `1e-5` 以下、体積は相対許容差 `1e-6` で比較します。ID とハッシュの比較は完全一致です。差が出たら、対象面の取り違え、順序、形状、演算精度を切り分け、基準値の上書きで通さないでください。

## OS 間の経路と合格条件

| ジョブ | 行うこと | 渡すもの |
|---|---|---|
| `create` | 作成元で保存し、開き直して設計・表示・版・形状を照合 | 4 ファイルと `manifest.json` |
| `edit` | 他 OS の原本からコピーを作り、読込・変更・上書き・再読込。文書 ID が同じで、形状版・保存版・定義・ファイルのハッシュが変わったことを検査 | 編集した Part と変更前後の記録を含む `manifest.json` |
| `check` | 作成元で返却分を読み、再構築後の参照と寸法を検査。さらにメモリ上で元の寸法に編集して再検査 | `compatibility-summary.json` の `passed` と `count` |

[部分再実行時の生成元と依存関係](github-actions.md#部分再実行)を確認します。Artifact 受領時はコミット SHA、Run ID と生成時の Attempt、対象 OS 一覧、工程、カーネル版、必要な全経路、部品ごとの SHA-256 を確認します。OS 名は作成元と編集先を分けます。例えば Mac → Windows → Mac と Windows → Mac → Windows は別経路です。

- **1 OS** は同じ環境で 4 モデルの保存・編集・戻しを試します。
- **2 OS** は 2 方向 × 4 モデルの 8 件です。
- **3 OS** は各作成元で他の 2 OS × 4 モデルの 8 件、合計 24 件が必要です。途中で省略した経路がある場合は未達です。

手元で同一 OS の往復だけを再現する例です。検証用 Python には監査対象の Wheel をインストールしておきます。SHA はローカルの基準を表すので、未コミットの差分がある試行は別途記録します。

```sh
work=$(mktemp -d)
.venv/bin/python -IB tools/ci/compatibility.py create \
  --platform macos --platforms macos --sha "$(git rev-parse HEAD)" \
  --run-id local-mac --output "$work/created"
```

[旧版読込と CLI の検査](../../tools/ci/smoke_test.py)では、別に `Plate R1.watPart`（schema 1）、`Fan Bracket.watPart`・`Socket Screw.watPart`（schema 6）のコピーを再構築します。これらのファイルとユーザーの文書は往復試験に使いません。

[対象 OS と検証状況](platform-support.md) · [GitHub Actions で実行する →](github-actions.md)
