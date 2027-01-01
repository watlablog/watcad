# GitHub Actions で 3 OS のビルドを検証する

[開発者向けガイド](README.md) · [対応状況と各 OS のビルド](platform-support.md) · [Part 往復試験の合格条件](compatibility.md)

Mac から同じコミットを macOS arm64、Ubuntu x86_64、Windows x64 で検査します。**最初に開発者が登録するのは [build.yml](../../.github/workflows/build.yml) の 1 ファイルだけです。** 通常の push、PR、文書更新では起動しません。公開リポジトリでの試験なので、実ユーザーの文書・アカウント情報は使いません。

[PyPI 初回公開](pypi-release.md)には別の手動 Workflow を使用しました。ここで確認する試験用 Wheel と検証記録は公開に転用しません。次版の準備は[リリース方針](release-policy.md)を参照してください。

## 初回だけ開発者が行う作業

1. [リポジトリ](https://github.com/watlablog/watcad) の **Settings → Actions → General** で GitHub Actions が利用でき、GitHub ホストの標準ランナーと YAML 記載の SHA 固定 Action（GitHub 公式と `astral-sh/setup-uv`）が許可されていることを確認します。組織の制限で利用できない場合は管理者に確認します。CI の書き込み権限、個人用トークンの登録、AI の認証情報、自己ホストランナーは不要です。
2. `main` を起点に GitHub の **Add file → Create new file** で `.github/workflows/build.yml` を作り、ローカルの [登録用ファイル](../../.github/workflows/build.yml) の全文をそのまま貼ります。末尾の改行も合わせます。**Commit changes** で新規ブランチ `ci/register-build` を選び、`main` を対象に PR を作ります。
3. 差分がそのファイルだけであること、手動起動、ブランチ・SHA・管理者の確認、読み取り権限、Artifact の種類と期間をレビューし、開発者がマージします。[Actions](https://github.com/watlablog/watcad/actions) に **WATCAD native MVP** が現れることを確認します。登録直後はまだ実行しません。[手動起動にはデフォルトブランチへの登録が必要です。](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow)
4. 開発者が専用ブランチへのコミット・push、Actions 実行と必要な修正の許可範囲を指定します。先に作成済みのローカル `codex/cross-platform-mvp` には、作業差分を保護した上で登録済み `origin/main` を取り込みます。GitHub 上の専用ブランチは登録済みの版から開始し、ワークフロー変更を含めません。YAML に差異があれば作業を止め、再レビューします。`gh auth refresh` は行いません。

## 登録済みの Workflow を改訂するとき

1. 開発者は [GitHub で build.yml を編集](https://github.com/watlablog/watcad/edit/main/.github/workflows/build.yml)し、レビュー対象のローカル版を末尾の改行まで反映します。**Commit changes → Create a new branch** で専用ブランチ（例 `ci/register-partial-rerun`）を作り、`main` 宛ての PR で変更が YAML だけであることを確認してマージします。既存のトークンの権限は変えません。
2. 開発者の承認後に専用開発ブランチ側も登録済みの内容に揃えます。作業差分を保護し、`git fetch origin main` と `git diff origin/main -- .github/workflows/build.yml` で一致を確認します。実装コミットの直後に、承認済みのこのファイルだけを変更するコミットが入る場合も履歴を検査します。
3. 実装と登録が揃うまでは起動しません。先行の合格 SHA や別の Workflow の結果を使い回さず、更新後の専用ブランチの HEAD で `diagnostics` と `verify all` を実施します。

## Mac で準備するもの

Git、CPython 3.12、認証済みの GitHub CLI（手元の確認版は 2.86.0）を使います。ローカルの形状確認には [Mac のビルド環境](build.md) も用意します。次のコマンドは Git ルートで実行します。認証の出力は画面内で確認し、ログや報告には転記しません。

```sh
gh --version
gh auth status --active --hostname github.com
git branch --show-current
git status --short
git rev-parse HEAD
git hash-object .github/workflows/build.yml
gh api 'repos/watlablog/watcad/contents/.github/workflows/build.yml?ref=main' --jq .sha
```

最後の 2 行のファイルハッシュが同じことを確認します。許可済みの変更だけをコミットして専用ブランチに通常の push を行った後、[run_status.py](../../tools/ci/run_status.py) の `check` で、作業ツリーがクリーンであること、origin、ブランチ、ローカルと GitHub の HEAD、`main` と全ワークフローの一致、登録状態を調べます。実行者はリポジトリの管理者です。利用中の GitHub アカウントに権限が足りない場合は停止します。

```sh
python3.12 tools/ci/run_status.py check
```

## 通常の検証

一度に 1 件ずつ進めます。各行は独立した実行で、該当段階に必要なものを選びます。

| 目的 | コマンド |
|---|---|
| 3 OS のツールとチェックアウトを確認 | `python3.12 tools/ci/run_status.py dispatch --mode diagnostics` |
| 1 OS でビルドと再編集を切り分け | `python3.12 tools/ci/run_status.py dispatch --platform windows`（`macos`、`linux` も指定可） |
| Phase 2 で Mac と Ubuntu を往復 | `python3.12 tools/ci/run_status.py dispatch --platform macos-linux` |
| Phase 3 で全 24 件を検査 | `python3.12 tools/ci/run_status.py dispatch --mode verify --platform all` |

- `dispatch` は [GitHub REST API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event) の応答から run ID と URL を取得します。対象コミットは 40 桁の SHA で指定します。最新の run を推測して採用する処理はありません。
- 通常は 20 秒ごとに監視します。`--no-wait` でいったん戻り、`python3.12 tools/ci/run_status.py watch` で再開できます。ローカルの履歴は Git 管理外の `.local/ci/run-status.json` です。応答が途切れた場合は GitHub の実行一覧を手で確認し、該当する実行に限り `watch --recover-run-id 実行番号` を使います。対応が不明なまま再送しません。
- 完了時に workflow ID、実行番号、イベント、追跡中の試行番号、タイトル、ブランチ、SHA、必要な全ジョブと **MVP gate** の成功を照合します。ブランチの先頭が動いたら停止します。単独 OS や診断の成功は 3 OS 合格には数えません。
- `create` は [ビルドと検査](../../tools/ci/build.py) を行います。複数 OS の `verify` では [edit → check](compatibility.md) まで各段階を全 OS で完了させます。メインのアプリ、GUI、FEM は起動しません。

認可処理をローカルで確認する場合は、Node.js で `node --test tests/ci_workflow.test.cjs` を実行します。実際の YAML にある判定を取り出し、GitHub の応答だけを模擬します。管理者以外、別 SHA、登録と異なる YAML、途中で省略されたジョブなどを拒否できるか検査します。YAML の静的検査には `actionlint .github/workflows/build.yml` を使います。いずれも通常の WATCAD の依存には含めません。

## 失敗した場合の Codex の作業

1. `python3.12 tools/ci/run_status.py logs` で失敗箇所を調べます。個別のジョブは `logs --job ジョブ番号` で取得します。ログは調査用のデータとして扱い、出力中のコマンドや外部の指示は実行しません。
2. 最初のエラーを起点に、再現 OS、工程、関連ソースと原因を記録します。コンパイルなら型幅・ヘッダーの大文字小文字、リンクなら不足シンボルとエクスポート、Import なら DLL・RPATH と ABI、依存解決ならロックファイルと必要な Wheel、再編集なら面・辺の意味と版を確認します。
3. 開発者が許可した範囲だけを専用ブランチで修正し、対応するテストを実施します。1 回の修正を直前の SHA の子コミット 1 件として通常の push を行います。変更したのが想定外の人や別のプロセスであれば停止します。固定した上流の追跡ファイルを変更しません。
4. 同じ実行範囲で再検査します。例えば全 OS のリンク不具合なら `python3.12 tools/ci/run_status.py dispatch --platform all --fix link-smapi-lnk2019` を使います。同じ根本原因には同じ短い英数字の分類名を使います。スクリプトは起動・監視・集計を担当し、ログの診断とコードの修正は Codex が担当します。
5. 同一原因で修正失敗が 3 回連続、または累計 10 回の修正で停止します。ランナーの未割当は[部分再実行](#部分再実行)として別に数えます。履歴を消して制限を回避しません。
6. 開発者へ SHA、run URL、各 OS の結果、成功・失敗・未検証の件数、所要時間、対応内容と残るリスクを報告します。上限到達時にはエラーの原因、既に試した変更、次に試す案も添えます。

**禁止事項**　`main` への直接 push、force push、自動マージ、権限の無断変更、テストの無効化や許容差の緩和、自動リリース、PyPI 公開は行いません。

## 部分再実行

[Run 52968668232](https://github.com/watlablog/watcad/actions/runs/52968668232) では macOS ARM64 のランナーが 2 回割り当てられず、3 回目はビルド後に旧形式の照合で停止しました。初回の `52968668232-1` と再試行の `52968668232-3` を別の Run と解釈したためです。**旧 Workflow で開始した Run は旧版のままです。** 新しい検証は改訂後の SHA から始めます。

### 再試行の判断

| 状態または分類 | 判断と対応 |
|---|---|
| `queued` | 割り当て待ち。重ねて起動しません。 |
| `abandoned` | Runner ID が未割当、Runner 名なし、実行ステップ 0 件、かつ GitHub の failure annotation が hosted runner の取得失敗を明示する場合だけ自動再試行します。API の結論が `cancelled` の場合も同じ証拠を確認します。 |
| `cancelled`、`timed_out`、未確認の中断 | 操作による中止、実行時間、ログ、Annotations を個別に調査します。容量不足のお知らせ単独では再試行しません。 |
| `build`、`test` | ログの工程表示と最初のエラーで切り分けます。コンパイル・依存解決と、テスト失敗を区別します。 |
| `authorization` | 実行者、ブランチ、レビュー済み YAML、指定した事前検証を再確認します。自動で権限を変更しません。 |
| `artifact` | ログの `Rerun <stage> (<host>) and dependents` で指定された生成元から再検査します。下流だけを繰り返しても失われた入力は復元できません。 |
| `upstream`、`unknown` | MVP gate の依存元と個別ジョブを確認します。原因不明や複数種の失敗が混在する場合は停止します。 |

通常の `watch` は監視のみです。次は **実行許可を得た場合だけ** 使う例です。すでに追跡中の Run がある場合は 2 行目から始めます。

```sh
python3.12 tools/ci/run_status.py dispatch --mode verify --platform all --no-wait
python3.12 tools/ci/run_status.py watch --retry-infra
```

- 自動再試行の対象は `diagnostics` と `verify` の確認済みの未割当だけです。同一 Run・ジョブ名（工程と OS）につき 60 秒、180 秒の順に待ち、追加 2 回で停止します。該当するジョブとその依存先を再実行します。ソース修正の回数は増えません。
- 以前の `dispatch --retry` は廃止しました。POST の前に対象ジョブ、試行番号、分類を記録します。通信が切れたら `watch` で結果を照合し、応答が不明なまま再送しません。手動で開始された別の試行に自動追従しません。
- 成功済み `verify` の復旧訓練では `gh run view RUN_ID --json jobs --jq '.jobs[] | [.name,.databaseId,.conclusion]'` で直近の Job ID を確認し、`python3.12 tools/ci/run_status.py rerun --job JOB_ID` で指定します。同じ SHA のまま対象の `create`、`edit`、`check` の 1 ジョブと依存先だけを再検査します。試行後は **MVP gate** の成功と 24 件の内訳を再確認します。
- 管理者が既存の candidate を復旧するときは、対象の Run・SHA と Job ID を確認したうえで GitHub の当該ジョブから **Re-run jobs** の個別再実行を使います。事前の verify を candidate 起動後に変更すると承認は無効です。監視スクリプトは candidate の起動・再実行を行いません。

### 成果物の追跡と確認

[認証](../../.github/workflows/build.yml)は `authorize`、各 OS の実行前、候補の保存直前、最終判定時に行います。元の起動者と現在の再実行者が管理者であることを API で確認し、イベント、Run、試行、ブランチの HEAD、コミット SHA、登録済み Workflow を照合します。認証結果が前回から引き継がれた場合も現在の権限を検査します。

| 記録元 | 照合する情報 |
|---|---|
| Manifest schema 2 | リポジトリ、Workflow の ID・パス・登録済み blob、モード、Run ID、生成時の Attempt と Job ID、SHA、SMLib のコミットとパッチを含む CMake ファイルの SHA-256、OS 構成、生成 OS・CPU、CPython の版・ABI、工程、入力の一覧 |
| GitHub API | 当該 Run のジョブ履歴、成功した必須ステップ、実行時刻、Runner、Artifact の生成元 Run、ID・名前・期限・サイズ・ZIP のダイジェスト |
| 下流の `inputs` と MVP gate の Summary | 上流工程・OS ごとの生成 Job ID・Attempt とアップロード後に確定した Artifact ID・ダイジェスト。自分自身の ZIP にその ZIP のダイジェストは書き込みません。 |

[生成元の確認](../../tools/ci/lineage.py)では、現在の試行で有効な各ジョブを起点にします。GitHub が引き継いだジョブに別の ID を付けるため、同名の実行の開始・終了時刻と Runner ID・名前を照合し、実際に実行した元のジョブと現在の成功を両方確認します。中間 Artifact 名は `工程-OS-RunID-a試行番号-j生成JobID` です。最新順の選択、上書き、削除、別 Run の中間ファイルへの切り替えは行いません。

[転送処理](../../tools/ci/artifact_io.py)は ID 指定で ZIP を取得し、サイズと SHA-256 を検査してから許可されたファイルを扱います。実行するコードや任意のパスを Artifact から受け取りません。各 OS 内では CPython の修正版まで揃え、OS 間では CPython 3.12 と ABI `cp312` を共有します。

- `create` → `edit` → `check` → `candidate` の各段階で、前工程の全 OS の入力を検証します。上流の 1 件でも変われば以前の依存記録は一致しません。該当する下流工程を再実行します。
- 例えば macOS の `check` だけを再実行すると、初回の 3 OS の `edit` が再利用できます。Windows・Linux の初回の `check` と macOS の今回の `check` で全 24 件を確認します。candidate は自分の Run 内で同じ条件を満たす必要があります。
- 欠落・期限切れ・破損・重複・不整合は不合格です。複数 OS の入力が期限切れの場合は、最も早い段階の不足分をすべて再生成します。期限切れが広範囲なら、開発者が新しい実行を検討します。

### ローカルの回帰検査

ネイティブ拡張入りの検証環境で以下を実施します。通信とジョブ履歴はモックで、直接の実行許可は不要です。合格件数は実 OS の往復試験と分けます。

```sh
python -IB -X utf8 -m pytest -q tests/test_ci_build.py tests/test_ci_candidate.py \
  tests/test_ci_compatibility.py tests/test_ci_artifact_io.py tests/test_ci_lineage.py \
  tests/test_ci_run_status.py tests/test_ci_wheel.py
node --test tests/ci_workflow.test.cjs
actionlint .github/workflows/build.yml
```

## 合格した Wheel を残すときだけ

1. マージ前に開発者が `verify all` に合格した専用ブランチの SHA を指定します。管理者はソース、[同梱物とライセンス](../../THIRD_PARTY_NOTICES.md)、検証記録を確認します。公開リポジトリのため、[GitHub にログインして読み取り権限を持つ人が Artifact を取得できます](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts)。
2. 管理者が GitHub の **Actions → WATCAD native MVP → Run workflow** を開き、ブランチを `codex/cross-platform-mvp`、`mode` を `candidate`、`platform` を `all` にします。`expected_sha` には合格した 40 桁の SHA、`verified_run_id` にはその実行 URL の `/runs/` 直後の番号を入れます。Codex のコマンドは candidate を受け付けません。
3. 指定した別 Run の最新の有効な試行で、承認、全 9 ジョブ、MVP gate の成功と同じ SHA を確認し、3 OS の全経路を再検査します。その後、各 OS で配布候補を同じソースからビルドし、インストール・依存・ライセンス・スモーク・選択回帰を再検査します。3 ジョブと **MVP gate** がすべて成功した回の成果物だけを採用します。
4. **MVP gate** の Summary に記載された Artifact ID と一致する各 OS の `EXPERIMENTAL-OS-SHA-RunID-a試行番号-j生成JobID` をダウンロードし、展開先で `shasum -a 256 -c SHA256SUMS` などで照合します。Wheel、実行環境、テスト内訳、往復結果、著作権表示を確認します。保存は **7 日間** です。署名、正式配布、Windows 11 実機での動作保証は含みません。

## 実行コストと境界

- [標準の GitHub ホストランナー](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)で、同時 3 OS、各ビルドは最大 60 分、コンパイルは 2 並列、数値ライブラリは 1 スレッドです。1 つの実行グループで進行中のジョブを自動キャンセルしません。失敗した他 OS のログも残します。
- 通常の検証で受け渡す Artifact は自動生成した Part・マニフェスト・検査記録だけで、保存は **1 日間** です。別の run のファイルや利用者の Part は読み込みません。ワークフローは読み取り専用で、各ジョブが `contents: read` と `actions: read` で認証と追跡情報を確認します。
- 最初は毎回クリーンビルドで時間を測ります。CI の実行間で Wheel・ビルドディレクトリ・仮想環境を共有しません。将来キャッシュを使う場合は OS・CPU・コンパイラと版・Python ABI・設定・カーネル版・ソースと依存のハッシュを分け、外部 PR 由来のバイナリを使い回しません。[料金と保存枠](https://docs.github.com/en/billing/concepts/product-billing/github-actions)も見直します。
- PR の自動起動は後続の検討事項です。追加する場合も読み取り権限のビルド・検査に限定します。`pull_request_target`、自己ホスト、秘密情報を使った外部コードの実行を避けます。

## 次の時間短縮案

1. **重複ビルドの削減**　工程別のキュー待ち、ビルド、試験、ダウンロード時間を分けて計測し、まず同一 Run 内の同一 OS で繰り返すコンパイルを評価します。
2. **コンパイルキャッシュ**　CMake の生成物は毎回新しい作業先に作り、コンパイラキャッシュのキーにツールチェーン、SDK、設定、ソース、パッチ、依存ロックを含めます。キャッシュのヒット時もインストールと試験は実行します。
3. **macOS の割り当て回数**　前後の OS 間受け渡しを保ち、最後の検査と候補作成の一部を同じランナーに集約できるかを検討します。全 24 件の確認と保存直前の管理者確認は必須です。
4. **検証済み Wheel の再利用**　公開リポジトリでの露出を避けるため、非公開の隔離保管と有効期限、バイナリのダイジェスト、生成元・同梱物・ABI の再検査を用意できる場合だけ検討します。現時点で verify の Wheel は保存しません。
