# プラットフォーム対応状況

[開発者向けガイド](README.md) · [Mac での開発](build.md) · [GitHub Actions](github-actions.md) · [Part の互換性](compatibility.md)

WATCAD の主な開発環境は Apple Silicon 搭載 Mac です。Phase 0〜3 では同じソースから各 OS 用の試験用 Wheel を作り、画面を使わずに設計履歴を再編集できるところまで確認します。最初の技術課題は **Windows でも 64 bit の加工 ID と面の役割 ID を正確に保持できるか** です。

## 対象と判定

**[PyPI 版 0.1.0](pypi-release.md#010-の公開記録)** は CPython 3.12、macOS 14 以降の Apple Silicon と Linux x86_64（glibc 2.34 以降）向けです。両 OS で pip・uv による再導入、実機操作、ファイルの相互読込を確認しました。[配布版の導入手順](../installation.md) を参照してください。Windows は試験用ビルドまでです。

### Phase 3 の試験用ビルド

| 項目 | macOS arm64 | Ubuntu 24.04 x86_64 | Windows x64 |
|---|---|---|---|
| 試験用 Wheel のビルド・導入・読込 | Build Verified | Build Verified | Build Verified |
| 4 モデルの同一 OS 内での再編集 | 検証済み | 検証済み | 検証済み |
| 実 OS 間の Part 往復 | 8 件 | 8 件 | 8 件 |
| ユーザーによる実機確認 | Linux 保存後の解析文書を再読込 | マウス操作・解析・保存・uv 導入 | 未確認 |

[Phase 3 の verify](https://github.com/watlablog/watcad/actions/runs/52988449028/attempts/2) と [試験用 candidate](https://github.com/watlablog/watcad/actions/runs/52996936700/attempts/2) は `c5032e0` の記録です。3 OS 間の 24 件は作成元ごとに 2 OS × 4 モデル。PyPI 版では `fb87069` から別の Wheel を作り、macOS と Linux の 8 件を検証しました。

**Untested** は実行結果が未確認、**Build Verified** はビルドと明記した検査に合格した段階です。成果物は **Experimental**（試験用）とします。正式対応（**Supported**）の判断には対象機での受入試験が必要です。既知の不具合（**Known Issues**）や対象外（**Unsupported**）は個別に記録します。Windows の最終目標は Windows 11 x64 です。Actions の Windows Server 上で確認できる範囲と区別してください。

### Phase ごとの完了条件と初回記録

| Phase | 完了条件 | 初回の状況 |
|---|---|---|
| 0　調査 | 依存箇所・ライセンス・リスクを整理し、移植前の Mac で比較基準を測定 | Mac の選択回帰 158 件成功、401.67 秒。比較基準は `7c5e8a5` |
| 1　共通基盤 | Mac のビルドと既存動作を維持。識別子検査、3 OS のランナー情報の取得、手動起動の対応確認 | ローカルで通常版・狭幅タグ版の Wheel を作成。CTest 1 件成功。初回登録・Actions 上の確認待ち |
| 2　Linux | Ubuntu 上でビルド、隔離環境からの読込、スモークテスト、選択回帰、Mac との 8 件の往復が成功 | Linux と Mac の実行待ち |
| 3　Windows と 3 OS の総合確認 | Windows で同じ検査を実施し、同じ SHA で 3 OS の全 24 件が成功。開発者が指定した版の試験用 Wheel 3 個と検証結果を確認 | Windows と 3 OS 間の実行、管理者による候補版の確認待ち |

Phase 1 の後、Linux と Windows の単独ビルドは並行して切り分けられます。最終判定は全 OS が揃った回で行います。**この区切りでいったん結果をレビュー**し、後続の移植範囲を決めます。

初回の手元の環境は Apple Silicon、Xcode 16.2、Apple Clang 16、CMake 3.30.5、uv 0.12.5、CPython 3.12.4、SQLite 3.43.2 です。変更後の通常版で範囲を広げた選択回帰は 244 件成功、482.41 秒でした。Mac で狭幅タグに切り替えたネイティブ拡張の専用試験も 5 件成功しました。両構成で `check_wheel.py`、穴数 0・1・4 の CLI、同一 OS の 4 モデルの保存・再編集を確認しました。対象の重なる実行は合計しません。実行した OS、対象件数、成功・失敗・スキップ、所要時間、未確認の項目は以後も SHA と run の URL とともに記録します。

続いて Git ルート外の空の作業ディレクトリで、ビルドから 4 モデルの再編集までを一括実行しました。通常版の選択回帰は 259 件成功（406.29 秒）、狭幅タグ版の専用試験は 5 件成功（13.19 秒）、ビルドを含む全工程は 855.12 秒でした。その後に追加した成果物の検査は別途実行しました。通常版と狭幅タグ版で互いのファイルを編集して元の版に返す 8 件も成功しました。これらはすべて同じ Mac 上での測定です。

## OS 別のビルド条件

全 OS で 64 bit の CPython 3.12、Git、uv、CMake 3.25 以上、C++17、単一構成の Release を使います。Git で取得した [固定版 USD BRep の配置](build.md#usd-brep-の配置) は共通です。通常の開発環境で使用中の `.venv` と検証先を分けます。

| OS と Actions ランナー | 用意するもの | ネイティブ拡張とライブラリの解決 |
|---|---|---|
| macOS arm64　`macos-15` | Xcode と Apple Clang。CI の基準は Xcode 16.4。Rosetta を通さない | `.so` と `.dylib`、`@loader_path`、`otool` |
| Linux x86_64　`ubuntu-24.04` | GCC 13（`gcc-13`・`g++-13`）、binutils | `.so`、`$ORIGIN`、`readelf` |
| Windows x64　`windows-2025` | Visual Studio 2022 または 2026 の C++ によるデスクトップ開発、MSVC x64、Windows SDK、Ninja。実行には対応する VC ランタイム | `.pyd` と同じ場所の `SM_API.dll`・`SMLib.dll`、`dumpbin` |

試験用 CI は Ninja と uv 0.12.5 を使います。Ubuntu 24.04 は最初の GCC 13 環境に絞って検証するために選びました。試験用の `linux_x86_64` Wheel の対象は検証した環境です。PyPI 向けには別途 `manylinux_2_34_x86_64` の要件を検査します。Ubuntu 22.04、他のディストリビューション、Intel Mac、Linux・Windows の ARM 版での動作は未検証です。

### ローカルでの確認

[build.py](../../tools/ci/build.py) を Git ルートから使います。`diagnostics` は出力先の `build-info.json` にソースの版、実際の OS、コンパイラ、Python、SQLite などを記録します。`create` は最初に同じ情報を取得し、ビルドとテストまで進めます。どちらも実行ごとにリポジトリ外の空のディレクトリを指定します。

**macOS と Ubuntu のシェル**　診断だけなら 1 行目の Python コマンドまでで止めます。Ubuntu では両行の `macos` を `linux` に置き換えます。出力を読み直せるよう、作業先を変数に残します。

```sh
diagnostics=$(mktemp -d)
python3.12 tools/ci/build.py diagnostics --platform macos --work "$diagnostics"
build=$(mktemp -d)
python3.12 tools/ci/build.py create --platform macos --work "$build"
```

**Windows PowerShell**　`python` は CPython 3.12 x64 を指定します。x64 用の開発環境が初期化されていない場合は、スクリプトが `vswhere.exe` と `VsDevCmd.bat` でビルド用プロセスの環境を設定します。

```powershell
$diagnostics = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
python tools/ci/build.py diagnostics --platform windows --work $diagnostics
$build = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
python tools/ci/build.py create --platform windows --work $build
```

`create` は次の順序で進みます。前段で失敗したときは、残る段階を未実施として扱います。

1. `watcad_tags` で一時番号の割り当てと復元を確認します。
2. `uv.lock` からハッシュ付きの依存一覧を作り、Wheel をビルドします。依存パッケージと Wheel は新しい仮想環境へインストールし、`uv pip check` を実行します。
3. [Wheel の監査](../../tools/ci/check_wheel.py)で CPython の ABI、ファイル一覧、同梱ライセンス、バイナリ依存、実プロセスが読み込んだライブラリの場所を確認します。
4. [スモークテスト](../../tools/ci/smoke_test.py)、明示した画面不要の pytest、[4 モデルの往復](compatibility.md)を実施します。Mac では狭幅タグでの検査を追加します。結果は `test-summary.json`、pytest の内訳は `regression.xml` にあります。

OS をまたぐ実行は [GitHub Actions の手順](github-actions.md) を使います。ローカルのビルドではリモートへの登録や公開を行いません。

## 依存箇所とリスク

[固定版の公式ビルド手順](https://github.com/NVIDIA-Omniverse/usd-brep/blob/9701dd0cf4b8f4fe379290b3032e9407deb220df/BUILDING.md) は Packman と repo ツールを使います。WATCAD は [M0 で検証した単独の構成](../m0-verification.md)を継続し、[共通 CMake と OS 別設定](../../tools/smlib-native/cmake/) で SMLib・SM_API の共有ライブラリをビルドして pybind11 で接続します。OpenUSD、TBB、CUDA、NVIDIA GPU は要求しません。`usd-brep` の追跡ソースを保持します。上流の不具合に直面した場合はビルド用コピーに限定した最小差分、再現試験、上流への報告案を用意します。

以下で `tools/` 以外のパスは [src/watcad/](../../src/watcad/) からの相対パスです。

| 主なファイル | 既存の依存 | Windows | Linux | リスクと対処 |
|---|---|---|---|---|
| `tools/smlib-native/tags.inc` | `SmTagAttribute` の `long` | LLP64 | LP64 | 高。変換表、世代確認、保存・復元の検査 |
| `tools/smlib-native/cmake/` | 共有ライブラリの配置とヘッダー名 | MSVC のエクスポートと DLL | `smTol.h` と `SmTol.h` の差 | 高。Windows は SM_API のビルド時だけ `SM_API_EXPORTS`、Linux はビルド先に転送ヘッダーを生成 |
| `tools/smlib-native/solid.inc` | 一時ファイルと改行 | ワイド文字・排他作成、LF に統一 | `mkstemp` | 高。日本語パスと結果ソリッドを検査 |
| `storage.py`、`saveexec.py` | SQLite、ロックと置換 | 置換前にファイルを閉じ、別の一時ロックで保護 | `flock` | 高。保存競合と復旧を検査。ネットワーク共有は対象外 |
| `productfile.py` | 配置先の相対パス | 書出し区切りを `/` に統一 | POSIX パス | 高。Product 一式の OS 間受入試験は後続 |
| `worker.py`、`pyscript/runner.py` | spawn と QProcess | 子孫プロセスの停止要検証 | POSIX のプロセスグループ | 高。後続で停止・終了・作業フォルダを検証 |
| `viewport.py`、`cadview.py`、`panels.py` | Qt、VTK、Mac 固有の入力とフォーカス | DPI、マウス、ショートカット | OpenGL、X11・Wayland | 高。後続で実機の描画・選択を検証 |
| `reports/preview.py`、`reports/render.py` | WebEngine、ローカルの数式・画像 | パス、フォント | 描画環境、フォント | 中。後続でプレビュー・画像・HTML 出力を検証 |
| `sim/meshing.py`、`sim/worker.py` | Gmsh、scikit-fem、使用量の計測 | `resource` の計測対象外 | RSS 単位の差 | 高。後続で梁・Kirsch の数値検証を比較 |
| `ai/credentials.py`、`ai/auth.py` | macOS Keychain | 資格情報ストアが必要 | Secret Service または一時利用 | 高。未提供時に本人が選んだときだけメモリ内でログイン。ロック中は解除後に再試行 |

## 次の区切り

- Phase 4〜5 で GUI、ワークベンチ、Scripts、レポート、文書間の参照、数値解析の検証を進めます。実画面に関する [テスト方針](testing-policy.md#画面を使うテスト)を守ります。
- Phase 6〜8 のうち Linux の認証保管、標準インストールへの GUI・静解析の統合、両 OS の Wheel 監査と手動承認を先行しました。実機・本番の合格状況は公開する版ごとに記録します。
- Windows は実機での確認と資格情報保管を終えてから配布対象を再検討します。従来の 3 OS の試験用 Workflow は継続します。

[ビルドと更新](build.md) · [GitHub Actions の初回登録へ →](github-actions.md)
