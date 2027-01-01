# PyPI 初回公開の手順と判定基準

[開発者向けガイド](README.md) ・ [3 OS の試験用ビルド](github-actions.md) ・ [利用者向けの導入手順](../installation.md)

## 0.1.0 の公開記録

2027 年 1 月 1 日に [watcad 0.1.0](https://pypi.org/project/watcad/0.1.0/) を公開しました。対象は `watlablog/watcad` の [`fb87069312a14784940cd1f711aec34996e1ca6d`](https://github.com/watlablog/watcad/commit/fb87069312a14784940cd1f711aec34996e1ca6d)、CPython 3.12 です。公開後に開発者が PyPI の Owner と Trusted Publisher を確認しました。

| 工程 | 結果 |
|---|---|
| [予行 53096585215 / 1](https://github.com/watlablog/watcad/actions/runs/53096585215/attempts/1) | 実機確認後、コメント不一致で承認照合が停止。公開処理なし |
| [予行 53096585215 / 2](https://github.com/watlablog/watcad/actions/runs/53096585215/attempts/2) | `review` と後続のみ再実行。生成元とハッシュが一致した 6 件を再利用し、新しいコメントで承認成功 |
| [本番 53103415490 / 1](https://github.com/watlablog/watcad/actions/runs/53103415490/attempts/1) | 同じコミットから再ビルド。両 OS で実機確認と相互読込を再実施し、本人承認後に公開 |
| 再導入 | [macOS](https://github.com/watlablog/watcad/actions/runs/53103415490/job/164450149150)・[Linux](https://github.com/watlablog/watcad/actions/runs/53103415490/job/164450148992) の両方で pip・uv による PyPI からの導入、依存関係、ファイル照合、主要モジュールの読込、CLI の確認に成功 |

### 公開した Wheel

承認時の SHA-256 と [PyPI の版別情報](https://pypi.org/pypi/watcad/0.1.0/json)、配布サーバーから取得したファイル本体が一致しました。

| ファイル名 | SHA-256 |
|---|---|
| `watcad-0.1.0-cp312-cp312-macosx_14_0_arm64.whl` | `e764f1adc93f27b6c28562b28c41be559719b3a6f48d2a7907859fd0b2da0fc6` |
| `watcad-0.1.0-cp312-cp312-manylinux_2_34_x86_64.whl` | `aa337ebcf33010efe1e13040e0b8cc59b20361022b3d1b3a538f8502011fa5eb` |

予行で実機確認した Wheel の SHA-256 は macOS が `fa8e37e126d995f8544ea6760d14d0f8b51a9805ec816d9f5aab04bef2791f9e`、Linux が `8793467c4ecb2506b0cc1ba873ecc94ddd506267140c1fd547fcc01915e4252b` です。公開版と版番号が同じため、導入し直すときは空の仮想環境を使います。

### 検証範囲

本番の事前検査は 76 件成功。両 OS 間で 4 モデルを往復する 8 経路と、組立・解析・Python 出力・Markdown の保存内容を確認しました。次は本番 `create` ジョブの選択テストの結果です。

| ランナー | CPython | 公開用テスト | MVP 回帰テスト |
|---|---|---|---|
| [macOS 15 arm64](https://github.com/watlablog/watcad/actions/runs/53103415490/job/164441292665) | 3.12.10 | 26 件成功、7.21 秒 | 382 件成功、373.02 秒 |
| [Ubuntu 24.04 x86_64](https://github.com/watlablog/watcad/actions/runs/53103415490/job/164441292696) | 3.12.16 | 26 件成功、8.35 秒 | 382 件成功、384.69 秒 |

構造解析の Quick は予行・本番とも各 OS で 16 件を計算し、全件でメッシュ品質・力とモーメントの釣り合いを確認しました。個別判定は 10 件が PASS、6 件が FAIL、エラーとスキップは 0 件です。精度目標に届かなかったのは梁の TET4（10、5 mm）と円孔板の Exact BC（TET4・TET10 それぞれ全周換算 16、32 分割）です。全回帰、[Full の精度判定](../manual/verification.md)、実アカウントでの AI 認証、Windows の実機検証は今回の確認範囲外です。

## 初回公開時の手順

> [!IMPORTANT]
> 以下はプロジェクト作成時の記録です。初版用の検査は PyPI に既存プロジェクトがあると新規実行を停止します。次版は [初回公開からの移行](release-policy.md#初回公開からの移行) と [公開チェックリスト](release-checklist.md) を先に確認してください。

| 順序 | 開発者の操作 | 完了の目印 |
|---|---|---|
| 1 | [PyPI の登録を照合する](#1-pypi-の登録を照合する) | 5 項目が一致し、2FA と復旧手段を確認 |
| 2 | [GitHub の環境を設定する](#2-github-の環境を設定する) | `--setup` で設定が合格。Workflow 未登録なら PENDING |
| 3 | [公開用 Workflow を登録する](#3-公開用-workflow-を登録する) | PR 確認後、厳格な事前検査が合格 |
| 4 | [公開せずに予行する](#4-公開せずに予行する) | 両 OS の実機確認、承認を含む check が成功 |
| 5 | [本番を承認する](#5-本番を承認する) | 同じ SHA の publish で生成した実物を確認し、その Run のみ承認 |
| 6 | [公開結果を照合する](#6-公開結果を照合する) | PyPI のファイルとハッシュ、pip・uv での再導入に合格 |

## 1. PyPI の登録を照合する

1. 公開を担当するアカウントで [PyPI のアカウント設定](https://pypi.org/manage/account/) を開き、メール認証と二要素認証、リカバリーコードの保管を確認します。コードやトークンを共有しないでください。
2. [Publishing](https://pypi.org/manage/account/publishing/) にある **Pending Publishers** で、GitHub の登録を表示します。登録済みの場合は追加せず、次の 5 項目を照合します。

| PyPI の項目 | 登録値 |
|---|---|
| PyPI Project Name | `watcad` |
| Owner | `watlablog` |
| Repository name | `watcad` |
| Workflow name | `publish.yml`（ファイル名のみ） |
| Environment name | `pypi`（空欄不可） |

3. [PyPI の Pending Publisher の仕様](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)では、登録だけでは名前を予約できません。公開 API の 404 は公開済みプロジェクトを検出しなかったことだけを示します。本人の登録内容は管理画面で確認してください。これが検査結果の **MANUAL** です。
4. [Trusted Publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/) の認証は本番で初めて成立します。予行では OIDC トークンの要求や交換、空のプロジェクト作成、試しのアップロードを行いません。

## 2. GitHub の環境を設定する

リポジトリ管理者がブラウザで行います。[Environments](https://github.com/watlablog/watcad/settings/environments) に直接移動するか、リポジトリ上部の **Settings → Environments** を選びます。

1. 一覧に **pypi** があれば開きます。なければ **New environment** を押し、名前に小文字で `pypi` と入力して **Configure environment** を押します。
2. **Deployment protection rules** で **Required reviewers** をオンにします。検索欄に `watlablog` と入力し、候補から本人のユーザーをクリックします。登録者はこの 1 名だけにします。
3. 単独開発では **Prevent self-review** をオフにします。手動起動した本人が後で承認するためです。**Allow administrators to bypass configured protection rules** はオフにします。管理者にも承認を必須にします。**Wait timer** は不要です。**Save protection rules** を押します。
4. **Deployment branches and tags** で **Selected branches and tags** を選びます。**Add deployment branch or tag rule** をクリックし、種類は **Branch**、パターンは `main` を指定して **Add rule** を押します。`main` だけが表示され、タグやワイルドカードの規則がないことを確認します。
5. ページを再読込し、上の設定を再確認します。**Environment secrets** と **Environment variables** に PyPI トークンやパスワードを登録する必要はありません。
6. [Actions → General](https://github.com/watlablog/watcad/settings/actions) で Actions とホストランナー、Workflow に記載の公式 Action、`astral-sh/setup-uv`、`pypa/gh-action-pypi-publish` を実行できることを確認します。既存の GitHub CLI の権限やリポジトリ全体の書き込み権限を変更しません。

[GitHub の環境設定](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) の反映を、リポジトリ直下から読み取り専用で確認します。

```sh
gh --version
python3.12 -IB tools/ci/release_status.py check --setup
```

**PASS** は管理者、公開リポジトリ、既定ブランチ、Actions、本人だけの承認、自己承認、Branch の `main` への限定などを照合した結果です。管理者バイパスの情報が API にないときは **MANUAL** を表示するので、手順 3 を再確認します。**FAIL** は作業を止め、原因を解消します。認証情報を貼り付ける必要はありません。

## 3. 公開用 Workflow を登録する

1. アプリ、依存、検査ツール、テスト、説明書と [登録用原本](../../tools/ci/templates/publish.yml) を先にレビューし、通常の PR で `main` に取り込みます。原本は Actions から実行されません。GitHub CLI の権限は変更しません。
2. [GitHub の Code](https://github.com/watlablog/watcad) で `main` を選び、ルートの **Add file → Create new file** を押します。ファイル名に `.github/workflows/publish.yml` と入力します。
3. 手元の [publish.yml](../../tools/ci/templates/publish.yml) を開き、先頭の `name: WATCAD PyPI Release` から末尾の `run: bash tools/ci/release_test.sh` まで全文をコピーして貼ります。GitHub 上では **Copy raw file** も使えます。行番号や Markdown のコードフェンスは付けません。**Commit changes…** で **Create a new branch for this commit and start a pull request** を選び、ブランチ名を `ci/register-pypi-publish` にして **Propose changes** へ進みます。
4. **Create pull request** で base が `main`、**Files changed** が YAML 1 件であることを確認します。イベントは `workflow_dispatch` のみ、既定は `check`、公開権限は保護された `publish` ジョブのみです。承認前のビルドに秘密情報が渡らず、Action がコミット SHA、コンテナがダイジェストで固定されていることを確認します。
5. 開発者が PR をレビューしてマージします。**Actions** に **WATCAD PyPI Release** が表示されたことを確認します。手元の変更を保全し、マージ後の `main` を取得して次を実行します。

```sh
python3.12 -IB tools/ci/release_status.py check
gh api repos/watlablog/watcad/git/ref/heads/main --jq .object.sha
```

通常の `check` は未登録・無効・ファイルの不一致を拒否します。原本、手元の登録ファイル、GitHub 上の登録ファイルを改行まで照合します。得られた 40 桁の SHA とレビュー済みの `git rev-parse HEAD` が一致していることを確かめます。変更時も原本のレビューと Web からの登録を繰り返します。

## 4. 公開せずに予行する

[Actions の公開用 Workflow](https://github.com/watlablog/watcad/actions/workflows/publish.yml) を開き **Run workflow** を押します。**Use workflow from** は **Branch: main**、`mode` は `check`、`version` は `0.1.0`、`expected_sha` は直前の完全な SHA です。管理者本人が **Run workflow** を押します。

- **authorize** は現在の main、実行者と再実行者、登録済み YAML、パッケージ版、GitHub 環境、PyPI の初回公開条件、ロックファイルを照合します。
- **create** は macOS 14 arm64 用と manylinux_2_34 x86_64 用を各 1 回ビルドします。固定版 USD BRep、タグ幅・フィレットの CTest、ネイティブ依存、ライセンス、全収録ファイルと RECORD、ABI、Linux の auditwheel、Mac の delocate、Twine を検査します。試験用 `linux_x86_64` を改名して使うことはできません。
- 各 OS で別々の仮想環境に pip と uv で依存ごと導入します。CAD の 0・1・4 穴検証、既存の選択回帰、`watcad verify all --quick`、保存済み組立・梁・Python・Markdown を確認します。Quick では精度未達もレポートに残し、[Full の正式判定](../manual/verification.md)と分けます。
- **edit → check** は各 OS で元の Wheel を再利用し、相手の OS で編集して作成元で再読込します。4 穴プレート、フィレット、ブーリアン、円形パターンの 4 モデルを双方向に検証します。Product の参照と拘束、watSim の結果配列、保存した Python 出力、数式と画像を含む HTML も確認します。相手側の文書に入ったコードを実行しません。
- **review** が 8 件の往復、成功した生成元、Artifact ID とダイジェスト、入力、Wheel のハッシュを照合して **Summary** に表示します。Artifact は 7 日間保持します。公開リポジトリなので利用者のファイルや認証情報は含めません。
- 各 OS の **create** に解析結果の概要 `quick.json` を同梱します。全 16 件でメッシュ品質・力とモーメントの釣り合いを必須とし、精度目標に届かなかったケース名は **Summary** の **Accuracy targets missed** に示します。条件や傾向が変化した場合は原因を調べてから承認します。正式な精度判定は **Full** で行います。

### 両 OS で実物を確認する

1. Run の **Summary → Artifacts** で、検証一覧の ID と一致する `release-create-macos-…` と `release-create-linux-…` の ZIP を取得します。各実機で展開し、その OS の Wheel が 1 個だけあるフォルダに移動します。
2. macOS は `shasum -a 256 ./*.whl`、Linux は `sha256sum ./*.whl` を実行し、**Summary** の該当ファイルの SHA-256 と照合します。ZIP 全体のダイジェストとは区別します。
3. [導入条件](../installation.md) を確認し、空の仮想環境で次を実行します。古い試験版も同じ版番号を持ちます。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install ./*.whl
python -m pip check
watcad view
```

4. マウスで選択・回転・拡大、4 穴プレートの寸法変更と再保存、Bolted Plate の更新、梁の再計算と保存、Python のグラフ、Markdown のタブ切替と HTML の出力を確認します。Linux で保存した解析文書と参照先 Part を Mac に移し、逆方向も確認します。AI は利用する場合に限り、ログイン、終了後の復元、一時ログインの非永続性を確認します。
5. Run ID、Attempt、SHA、OS、Python、両ハッシュ、実測結果と未検証範囲を記録します。**Review deployments** で **pypi** を選び、**Summary** の **Review comment** の一行をコピーしてコメント欄に貼り、**Approve and deploy** を押します。予行のコメントは `check` で始まります。問題があれば **Reject** して停止します。

予行は **rehearsal** が本人とコメントを照合して完了します。このジョブには `id-token: write` がなく、PyPI への送信はありません。

## 5. 本番を承認する

1. 予行が成功し、ライセンスと配布条件を確認したら、PyPI と GitHub の設定を再照合します。SHA が変わったら新しい SHA で予行からやり直します。
2. 同じ画面で **Branch: main**、`mode=publish`、`version=0.1.0`、同じ `expected_sha` を指定して開発者が起動します。GitHub API で同じ SHA・版の **check** の成功、起動者と再実行者、**rehearsal** の承認照合ステップの成功を確認します。予行が見つからない場合や承認手順がスキップされていた場合は停止します。本番 Run が独立してビルドします。
3. 本番の **review** にある新しい 2 個の Wheel で上記の実機確認を繰り返します。承認対象はこの Run のファイルです。Pending Publisher の登録内容と、今回の **Review comment** が `publish` から始まることを確認します。
4. **Review deployments** で **pypi** を選び、今回のコメントをそのまま入力して承認します。ここから先は本番にファイルが公開されます。承認を Codex に委任しません。
5. **publish** だけが OIDC を使えます。承認とハッシュをもう一度照合し、承認済みのバイト列だけを `dist/` に復元します。生成物の実行・再ビルド・API トークンの手動入力は行いません。

## 6. 公開結果を照合する

- **published** が [PyPI JSON](https://pypi.org/pypi/watcad/json) のファイル名 2 件と SHA-256 を照合します。**installed** が macOS・Linux で PyPI から `watcad==0.1.0` を pip、uv の両方で取得し、導入されたファイルを承認済み Wheel と照合します。
- 開発者は [PyPI の管理画面](https://pypi.org/manage/projects/) で所有者と Trusted Publisher を確認し、公開ページの説明・リンク・配布対象を確認します。成功後に README と導入ページの準備中表示を更新します。
- 公開前に `main` を変更すると照合が停止します。完了までは別のマージを待ちます。次版の公開には既存プロジェクトの所有権・版の検査と再レビューが必要です。

## 失敗したとき

| 状況 | 対応 |
|---|---|
| ランナー未割当・通信断・テスト失敗 | 原因を確認し、同じ Run で失敗したジョブと依存先だけを再実行。コード修正後は新しい SHA で予行から実施 |
| Artifact の期限切れ、欠落、破損、古い入力 | ログに示す生成元と依存先を再実行。同じ Run の有効な Job と入力が一致するときだけ過去の Attempt も採用。承認前に実物を再確認 |
| コメント間違い、承認拒否 | **review** から依存先を含めて再実行。最新の Attempt のコメントを使い再承認。以前のコメントは通りません |
| 一方の Wheel だけが公開された | 公開済みの名前とハッシュを照合し、同一 Run の **review** と依存先のみを再実行。同じ生成元・同じファイルの以前の承認と新しい承認が揃った場合に限り、不足分だけ送信 |
| 公開後の通信・インストール失敗 | 先に公開ファイルを確認。`published` または `installed` だけを再実行。公開ジョブの再実行は不要 |
| 別のプロジェクト、未知のファイル、ハッシュ不一致、不具合のある公開版 | 自動処理を止め、所有者と履歴を確認。公開済みファイルの置換、無条件の skip、削除による同一名の再利用を行わず、必要なら [Yank](https://docs.pypi.org/project-management/yanking/) と修正版を検討 |

## ローカルの回帰検査

```sh
uv lock --check
.venv/bin/python -IB -m pytest -q tests/test_cli.py tests/test_ci_release.py tests/test_ci_release_wheel.py tests/test_ci_release_smoke.py
actionlint tools/ci/templates/publish.yml
```

API の検査はモックを使います。配布用 Wheel を作る場合は、[固定コミットの USD BRep](build.md) とビルドツールを用意し、[ビルドスクリプト](../../tools/ci/release_build.sh) の OS 別手順を参照してください。テスト中は一時領域を使い、ユーザーのデスクトップや作業文書を操作しません。
