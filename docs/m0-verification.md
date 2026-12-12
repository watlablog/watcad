# M0：SMLibビルド・動作検証記録

検証日：2026-12-12（Asia/Tokyo）

## 判定

**CMake経由のM0完了。SMLibをmacOS arm64でビルドし、公式C++テストとサンプルの動作を確認した。**
NVIDIA公式ソースの追跡ファイルは変更していない。指定版premakeを要求する公式Packman経路は依存取得で停止したままだが、ユーザーが選択した最小CMake構成でコンパイル・リンク・実行まで成功した。Python接続・GUI・全テストスイートの成功を意味しない。

| 項目 | 結果 | 根拠 |
|---|---|---|
| Mac環境確認 | 一部未確認 | Darwin / arm64。sysctlの2項目はサンドボックスで拒否 |
| 公式ソース取得・コミット固定 | 成功 | Release 1.0.2、下記コミット。検証後も追跡ファイルの差分なし |
| 公式Packman経路 | 失敗 | premakeの配布物が見つからずprebuild終了コード1。初回の記録として保持 |
| CMake構成生成 | 成功 | AppleClang、Release、arm64。終了コード0 |
| SMLib / SM_API / prog_testのコンパイル・リンク | 成功 | 共有ライブラリ3個と実行ファイル2個を生成。終了コード0 |
| arm64生成物・実際のライブラリ読込 | 成功 | 5生成物すべてarm64。実行時も今回の生成物を読込 |
| primitives | 成功 | 終了コード0、6.20秒。直方体を含むケースとlongログを確認 |
| boolean_bounds | 成功 | 終了コード0、1.44秒。3モードすべて `checks passed` |

## 環境と対象ソース

| 項目 | 値 |
|---|---|
| OS | macOS 14.5、build 23F79 |
| ホストアーキテクチャ | arm64 |
| コンパイラ | Apple clang 16.0.0、clang-1600.0.26.6 |
| ターゲット表示 | arm64-apple-darwin23.5.0 |
| Developer directory | /Applications/Xcode.app/Contents/Developer |
| macOS SDK | 15.2 |
| CMake | 3.30.5、Unix Makefiles generator |
| Git | 2.50.1 |
| システムPython | 3.13.5。ローカルのログ記録に使用。CMakeのビルド依存ではない |
| uv | 0.12.5。今回のカーネルビルドには直接使用していない |
| 開始時の空き容量 | 約140 GiB |
| ソース | https://github.com/NVIDIA-Omniverse/usd-brep.git |
| 固定コミット | `9701dd0cf4b8f4fe379290b3032e9407deb220df`、detached HEAD |
| VERSION | 1.0.2 |
| 構成 | CMake Release、arm64のみ。OpenUSD・Python・TBBを含めない |

`sysctl -n hw.optional.arm64` と `sysctl -n sysctl.proc_translated` はどちらも終了コード1、`Operation not permitted`。
取得できた事実は `uname -m` のarm64とClangのarm64ターゲットであり、sysctlによる補助確認は未完了。

## 初回：公式Packman経路の実行と停止

WATCADリポジトリ直下から公式ソースを取得し、対象コミットを固定した。

```sh
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git usd-brep
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
```

最初のクローンはサンドボックスの名前解決制限で終了コード128。ネットワークアクセスの承認後は終了コード0で成功した。
取得したコミットのAGENTS.md、README.md、BUILDING.md、KNOWN_ISSUES.md、依存定義、公式テストとサンプルの説明を確認した。

公式経路のビルド準備は次の環境変数を子プロセスだけに設定して1回実行した。開始15:59:44、終了16:00:02（JST）、終了コード1。この時点ではコンパイル・リンク・実行に到達していなかった。

```sh
# watcad直下で実行。設定はこのサブシェル内だけで有効。
(
    export PM_PACKAGES_ROOT="$PWD/.local/packman-cache"
    export SMLIB_PYTHON_ROOT="$PM_PACKAGES_ROOT/python/3.12.14-macos-aarch64"
    cd usd-brep || exit
    ./prebuild.sh -p macos-universal
)
```

`SMLIB_PYTHON_ROOT` は公式の上書き機構。取得コミットのbootstrapが提供するPython 3.12.14を指定した。
repoman側の既定パスはホーム配下の3.12.13なので、プロジェクト内キャッシュを使う今回の配置に合わせて指定した。ソースの書換えは行っていない。
`_build/target-deps/python` が指定した3.12.14へのシンボリックリンクになったことと、実行時の `Python 3.12.14` を確認した。

標準出力・標準エラーは `.local/m0/` のログに保存し、実行引数、作業ディレクトリ、時刻、終了コードは同名JSONに保存した。
補助の `run.py` はローカル専用で、親シェルやシステム設定を変更しない。

### 公式経路の停止原因と切り分け

prebuildの出力：

```text
Package 'premake' at version '5.0.0-beta1+nv1-macos-universal' is missing from local storage.
Package not found on specified remote servers! (name: premake, version: 5.0.0-beta1+nv1-macos-universal)
```

- 要求元：`usd-brep/deps/host-deps.packman.xml`。
- 公式設定のダウンロード先：`d4i3qtqj3r0z5.cloudfront.net/${name}@${version}`。
- Packman 8.6.3、Python、repoツールの取得は成功。最後の例外は `PackmanErrorFileNotFound`。Gitクローン時の名前解決制限とは別の失敗。
- `~/config.packman.xml` は存在せず、追加の配布先設定はない。`PM_REMOTE_*` と `PM_PACKAGES_READ_CACHE` の指定もない。
- プロジェクト内キャッシュにpremakeはなく、macOS標準キャッシュと `~/.cache/packman` は存在しない。PATH上の `premake5` もなし。
- 公式BUILDING.mdにも、この指定版のmacOSパッケージが公開Packmanサーバーにないことが明記されている。

以上から、現在設定された配布先と確認した既存キャッシュでは、必要な指定版premakeを確保できないと判断した。
当初ユーザーが選択した「公式設定・既存キャッシュで解決を試み、入手不能なら原因を記録して中断」に従って、この経路を停止した。その後の調査拡大と方針選択により、正確な指定版premakeの確保をM0全体の再開条件から外し、以下のCMake経路へ進んだ。
代替版への置換、premakeのソースビルド、カーネル改造、OpenUSD導入は行っていない。

確認した依存バージョンはPackman 8.6.3、bootstrap Python 3.12.14、repo_man 2.9.3、repo_build 1.34.6。
pybind11 2.11.1-0は依存定義で確認した要求バージョンであり、prebuild全体の依存取得完了を意味しない。

## CMake経路：再現手順と結果

WATCAD側の `tools/smlib-native/CMakeLists.txt` だけで、取得済みの公式ソースを直接ビルドする。
この経路ではpremake、Packman、Python、OpenUSD、TBBをビルド依存にしない。初回取得済みのPackmanキャッシュを削除する必要もない。

WATCADリポジトリ直下で、各段階の終了コード0を確認してから次へ進む。

```sh
cmake -S tools/smlib-native -B .local/m0-cmake/release \
    -G "Unix Makefiles" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_OSX_ARCHITECTURES=arm64

cmake --build .local/m0-cmake/release --parallel 4

ctest --test-dir .local/m0-cmake/release -V --output-on-failure
```

初回の再現では、先に上記の公式ソース取得・コミット固定を行う。別配置を使う場合は構成生成に `-DWATCAD_USD_BREP_SOURCE_DIR=/absolute/path/to/usd-brep` を追加する。
CMake 3.25以上、macOSのClang、Gitを必要とする。CMakeは対象コミットと追跡ソースの未変更を確認し、macOS arm64以外・Release以外では停止する。

| 段階 | 開始〜終了（JST） | 終了コード | 結果 |
|---|---|---|---|
| CMake構成生成 | 16:31:07〜16:31:09 | 0 | AppleClang 16、macOS SDK 15.2 |
| コンパイル・リンク | 16:31:18〜16:32:50 | 0 | 約92秒、254 C++コンパイル単位、同時実行数4 |
| CTest | 16:32:54〜16:33:02 | 0 | 2/2件成功、テスト時間7.64秒 |

### ビルド設定と生成物

公式premakeのソース選択とmacOS設定を基準に、SMLib 224ソース、SM_API 13ソース、prog_test共有ライブラリ15ソース、テスト起動用1ソース、公式サンプル1ソースをビルドした。

C++17（拡張無効）、Release（`-O2 -g`）、例外・RTTI有効、`-ffp-contract=off`、`-Wall -Werror`、公式macOSと同じ警告抑制を採用した。
`NDEBUG`・`NOMINMAX`・`SM_GRAPHICS_CALLBACKS=1` を関連ターゲットで統一し、`SM_API_EXPORTS` はSM_APIのビルド時だけ定義した。`SM_USE_TBB` とそのアロケータのマクロは定義していない。
生成された `compile_commands.json` で全254単位のarm64・浮動小数点設定とTBBマクロの不在も確認した。

以下を `.local/m0-cmake/release/bin/` に生成した。

| 生成物 | file / lipoの結果 |
|---|---|
| libSMLib.dylib | Mach-O 64-bit shared library、arm64 |
| libSM_API.dylib | Mach-O 64-bit shared library、arm64 |
| libprog_test.dylib | Mach-O 64-bit shared library、arm64 |
| prog_test_app | Mach-O 64-bit executable、arm64 |
| sm_api_boolean_bounds_example | Mach-O 64-bit executable、arm64 |

`otool -L` で依存先を確認した。SMLib自体はmacOS標準のlibc++とlibSystemにリンクし、SM_API・prog_test・サンプルは今回のSMLibなどへ `@rpath` でリンクする。
共有ライブラリと実行ファイルを同じbinに置き、`@loader_path` を探索パスに追加した。

### 実際に実行した検証

**primitives：** CTestが公式の `prog_test_app --suite primitives` を実行し、作業ディレクトリを公式 `tests/prog_test` に設定した。
同梱データのパスを変更せず、longログで8つのprimitive demo、`Test 1: solid with 2 blocks`、直方体のcount出力 `[6, 12, 8, 0, 0, 12, 2, 2]`、`my_test_cylindrical_box_full_turn`、最後の `PROG_TEST SUCCESS` を確認した。
longログ内にFAILED・ERROR・assertion・invalid・failureの診断は見つからなかった。
ただし、古いハーネスの一部は内部失敗を戻り値に伝播しないため、これだけで全幾何演算の正しさを証明したとは扱わない。

**boolean_bounds：** 公式サンプルが12×12×1.5の板に半径0.75の貫通穴を16個作成した。
理論体積は `12 * 12 * 1.5 - 16 * pi * 0.75^2 * 1.5 = 173.588499176538`（モデル単位³）。
サンプル内部でmanifold solid、体積の相対誤差1e-6以内、tight bounds `(0,0,0)`〜`(12,12,1.5)` の許容差1e-4、計測前後で体積・面数・稜線数が不変であることを検査する。

```text
no per-cut bounds: 16 differences, 0 bounds calls; ... volume 173.588; checks passed
ordinary bounds: 16 differences, 16 bounds calls; ... volume 173.588; checks passed
tight bounds: 16 differences, 16 bounds calls; ... volume 173.588; checks passed
100% tests passed, 0 tests failed out of 2
```

体積の表示はサンプルの出力精度による丸め値で、許容誤差判定はサンプル内部の値で行われる。性能の比較や保証は今回の判定に含めない。

両テストは直列実行し、外部の `DYLD_LIBRARY_PATH` と `DYLD_FALLBACK_LIBRARY_PATH` を外した。
`DYLD_PRINT_LIBRARIES=1` のログで、テストが今回のbinの `libprog_test.dylib`・`libSMLib.dylib` を、サンプルが同じbinの `libSM_API.dylib`・`libSMLib.dylib` を読み込んだことを確認した。

## 成果物とログ

- `.gitignore`：`/usd-brep/` と `/.local/` を追加。
- `tools/smlib-native/CMakeLists.txt`：WATCAD側の最小CMake定義。Git管理対象。
- `AGENTS.md`：M0の主経路をCMakeに更新。M0完了で止める手順を明記。
- `.local/m0-cmake/release/`：CMakeキャッシュ、生成Makefile、オブジェクト、arm64生成物。Git管理対象外。
- `usd-brep/`：固定コミットの公式ソース、生成途中の `_repo/`・`_build/`。WATCADのGit管理対象外。
- `.local/packman-cache/`：取得済みビルドツール。Git管理対象外。
- `.local/m0/01-environment.log`：環境確認。各コマンドの終了コードを記録。
- `.local/m0/02-clone-sandbox.log` / `03-clone.log`：クローン失敗と承認後の成功。
- `.local/m0/04-pin-source.log` / `05-source-state.log`：コミット固定と依存定義。
- `.local/m0/06-prebuild.log` / `06-prebuild.json`：prebuildの出力と終了コード。
- `.local/m0/08-dependency-diagnosis.log`：公式追加設定・キャッシュ・生成物の確認。07の試行は入力を子プロセスへ渡せず空ログになったため、08で実際に実行し直した。
- `.local/m0/repo-prebuild.log`：公式ツールの例外スタックを含むログのコピー。
- `.local/m0/config.packman.xml`：今回使用した公式配布先設定のコピー。
- `.local/m0/09-cmake-configure.log` / `10-cmake-build.log` / `11-cmake-ctest.log`：CMake経路のコマンド出力。各同名JSONに引数・時刻・終了コードを記録。
- `.local/m0/12-artifact-inspection.log`：5生成物のfile・lipo・otoolの結果。
- `.local/m0/13-result-audit.log`：ソース不変、実行結果、コンパイル設定の確認。
- `.local/m0/13-prog-test-output/`：公式テストのthin・longログを保管。次回の同名ログ上書きに備えたコピー。
- `.local/m0/13-ctest-last.log`：CTestのLastTest.logのコピー。
- `.local/m0/13-artifact-sha256.json`：今回の5生成物のSHA-256。

検証後も `git -C usd-brep diff --exit-code HEAD` は終了コード0。公式ソースの追跡ファイルは差分なし。`DESIGN.md` は変更せず、WATCAD側の開発指示と検証記録を更新した。
管理者権限、システム全体へのインストール、ホームの設定変更、既存ディレクトリの削除、コミット・pushは行っていない。
この作業の追加環境変数はプロセス終了で無効になり、ロールバックのためのシェル設定修正は不要。

## 未確認事項と次の段階

今回の合格は固定コミット・macOS arm64・Release・対象2件の範囲に限る。
全公式スイート、Debug構成、Intel Mac、Windows/Linux、Pythonバインディング、OpenUSD、GUIは未検証。公式Packman経路のpremake不足は解消していない。

指定版premakeの確保を待たずに、CMake経由の生成物を次段階の基準にできる。
次の候補はDESIGN.mdのM1にある直方体・穴の生成、体積・重心・形状妥当性、Python公開範囲の調査。今回はM0で停止し、M1へは移行していない。
