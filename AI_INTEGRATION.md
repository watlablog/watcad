# WATCAD AI Integration — Phase 0 / Phase 1 / Phase 2

> [!IMPORTANT]
> この資料の `tests/test_ai_*.py` を含む一括実行では、通信を模擬していても Qt ウィンドウが開きます。ユーザーのデスクトップでの実行には明示的な許可が必要です。[テストの選択基準](docs/development/testing-policy.md#画面を使うテスト) · [オフスクリーンの実行例](docs/development/testing.md#オフスクリーンで確認する)

Apple Silicon 搭載 Mac でローカル実行する OSS と個人の ChatGPT Pro を最初の対象とする。Phase 0 の **Chat** で日本語のテキスト会話、Phase 1 の **Model** で自然言語による作図と編集を扱う。Phase 2 では計測、複数 Body、部品間のコピー、操作パネルへの引き継ぎとファイル操作を組み合わせる。操作手順は [WATCAD AI](docs/manual/ai.md) と [WATCAD Python](docs/manual/python.md) を参照。実アカウントでの認証・推論・使用量は未検証。

## 1. 現在の WATCAD

Python 3.12、PySide6、PyVistaQt と VTK、SMLib で構成する。ViewerWindow がメニュー、ツールバー、MdiWorkspace を所有し、Part ごとにビューポートとツリーがある。AI パネルはメインウィンドウに一つ置き、白紙画面や Close All 後にも使える。Chat の受信中も CAD を操作できる。Model は送信前に作図先と選択を固定し、処理中の編集・文書切替を止める。

## 2. 公式資料と対象範囲

[Cookbook](https://developers.openai.com/cookbook/articles/sign-in-with-chatgpt) と [Quickstart](https://developers.openai.com/siwc/quickstart) にローカル OSS 用の登録経路がある。[OSS 向け概要](https://developers.openai.com/siwc/token-sharing-open-source) に従い、WATCAD が専用の OAuth 登録を行う。有料配布やリモート提供を始める前には提供条件を再確認し、OpenAI に相談する。ChatGPT の既存の会話やメモリは取得しない。

## 3. 個人 Pro の権限

[登録とサインイン](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) に従い、システムブラウザ、PKCE S256、試行ごとの state と nonce、127.0.0.1 の一時ポートの /auth/callback を使う。初回だけ dynamic_agent_client と agent_name_hint=WATCAD を使う。同じ端末の ext_agent_host_id を保ち、発行された client_id を登録ごとに再利用する。ID トークンの署名、発行者、audience、有効期限、nonce、sub を検証する。

本人確認と利用許可を分ける。トークン応答に chatgpt.tokens.use.direct がなければ推論しない。[アカウントとセッション](https://developers.openai.com/siwc/token-sharing-open-source/profiles-and-sessions) に従い、同じメールでも登録を分離し、更新を直列化してローテーション後の資格情報を一緒に置換する。サインアウト時は失効を試み、端末のトークンを削除する。失効を確認できない場合はその旨を表示する。

## 4. 課金防止

API キー、既存の Codex や ChatGPT の資格情報、別の支払い手段への切替は使わない。[公式ヘルプ](https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites) によると、個人プランでは外部アプリのクレジット利用を許可しアプリ上限が 100% の場合、契約枠を超えてクレジットを消費し得る。自動購入は別の設定である。

起動後、登録切替後、再ログイン後は、本人が [Settings → Usage](https://chatgpt.com/settings/usage) で **外部アプリのクレジット利用がオフ** かつ **WATCAD の週間上限が 100% 未満** と確認するまで送信しない。確認はメモリ内のみ。設定が表示されない場合は推論を保留する。これらをアプリから強制する公開仕様は確認できず、確認後の変更も検出できない。権限やモデル一覧から残量や課金状態を推定しない。上限到達時は送信を停止し Manage usage に案内する。テスト推論や自動再送はしない。

## 5. 方式比較と選定

| 観点 | A 直接接続（採用） | B Codex app-server | C DevKit 補助プロセス |
|---|---|---|---|
| 公式対応・契約枠 | OSS OAuth と Responses | 同じ OAuth を子プロセスに提供 | 公式のローカル実装例 |
| Python・実装難度 | Qt 内で実装、中 | stdio 連携と再起動、高 | Node.js との橋渡し、中〜高 |
| Apple Silicon・移植 | Qt を再利用、他 OS は保管先を変更 | 対象 OS の Codex が必要 | Mac の例あり、各 OS の Node 配布を検討 |
| 資格情報 | macOS Keychain、Linux Secret Service | 子プロセスにも渡す | 補助側で保管 |
| ストリーム・会話・使用量 | SSE、送信履歴を厳選 | RPC、スレッド・ツール管理が増える | 補助側で受信・転送 |
| CAD 連携 | 許可した操作だけをアプリで定義 | エージェント・ツール利用を再検討 | 追加の連携が必要 |
| 依存・配布 | Python と Qt、公開プロトコル | Codex とその配布条件 | Node.js、非商用ライセンス |

[Codex app-server](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server) は独自の OAuth 更新処理も必要になる。[公式 DevKit](https://github.com/openai/sign-in-with-chatgpt-devkit) のコードには[非商用条件](https://github.com/openai/sign-in-with-chatgpt-devkit/blob/main/LICENSE)がある。WATCAD ではいずれも同梱しない。

## 6. アーキテクチャと送信範囲

GUI には認証状態とモデル候補を渡す。資格情報、通信、会話、集計を別々に管理する。[モデル取得と推論](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) に従い同じ OAuth で GET /v1/models の models 配列から visibility=list をサーバー順に表示。display_name を見せ、選んだ slug を POST /v1/responses に渡す。固定モデルや試験送信は用いない。

入力配列には本人の質問と直近の正常完了した最大 6 往復、過去分合計 12,000 文字までを入れる。古い往復から外し、省略を入力欄の近くに表示する。`store=false`、`stream=true`。推論レベルは対応情報を確認できる場合に限る。[プレビュー制限](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) に従い、HTTP の `previous_response_id`、`max_output_tokens` 等は送らない。

### 送信の境界

- **Chat** を選択した場合は質問と履歴だけを送信し、部品の情報やツール定義は加えない。回答中のコードやツール呼び出しを実行しない。
- 初期状態は **Model**。**New Part** を選んでも全タブの部品名、作図先、表示状態、Body の範囲や要修復の種類、最近の加工、計測の要約を含める。各タブにつき Body は先頭 32 個、加工は末尾 32 件、計測は先頭 16 件が上限。内部の部品名はファイル名と同じ場合がある。**Review** は手元で依頼・履歴・送信予定の部品情報を表示する。**Send** はその時点の情報で再構成して送信する。
- 既存部品を選ぶと、アクティブな文書の作図先と、選択を優先した加工の要約（最大 32 件）、スケッチ（最大 24 件）、駆動寸法（合計 60 件まで）を加える。選択は最大 32 件で、面の向き、円の半径、認識した穴の寸法などを選択順に渡す。開いている編集画面に応じて下書きの要約も加える。識別には `d1`（タブ）、`b0`（Body）、`f3`（加工）、`k2`（Sketch）、`s1`（選択）などを使う。
- ファイル本体、画像、メッシュ、B-Rep、パス、文書 UUID、保存済みコードの一覧は自動で送らない。設計情報が含まれるため、送信してよい部品だけを開いて使う。利用者が文章に含めた情報はそのまま送られる。
- 成功した操作は短い要約を履歴に残す。保留中の案を変更するときは **Revise** で元の依頼と提案コード、画面操作を送る。**Fix with AI** は失敗した案と短い診断を元の依頼に添える。**Send with local result…** は直前の計測・調査結果を含む内容を表示し、本人が確認して送信する。自動の再送・再提案は行わない。

### 作図要求の処理

Model では共通の実行規則と依頼内容に対応した WATCAD Python の命令説明を `instructions` に付ける。手元の検索は命令説明の抜粋に使う。自然言語から作図案を作る処理は ChatGPT が担う。条件に合わない分野は関数名一覧に省略し、どの分野にも一致しないときは全命令の説明を使う。

[Function calling](https://developers.openai.com/api/docs/guides/function-calling) を使い、`watcad` 名前空間に通常 4 関数、結果を添付した場合のみ 5 関数を定義する。`tool_choice="required"`、`parallel_tool_calls=false`、`strict=true`。MCP、任意の Python 実行、外部ツール探索、プログラムからのツール連続呼び出しは使わない。

| 関数 | 引数 | ローカル処理 |
|---|---|---|
| `propose_model` | `code`、要求条件の配列 `requirements`、仮定の配列 `defaults` | 許可した命令だけを解釈し、作業コピーで形状を再計算・検証する |
| `propose_actions` | `target`、`code`、`actions`、`requirements`、`defaults` | 変更先を 1 部品に限定する。作図コードと最大 32 件の画面操作を事前検査し、作図を確定した後で表示・保存等を順に実行する |
| `explain_result` | `answer` | 利用者が計測などの結果を添付したときだけ使える説明用の応答。部品を変更しない |
| `request_clarification` | `question` | 編集ロックを解除して質問を表示する。利用者が同じ会話で次の回答を送るまで待つ |
| `request_file_action` | `action`、`name` | `open`、`save`、`save_as` のみ。パスは利用者が指定し、既存ファイルの上書きは確認する。別名保存の提案には単純な名前だけを受け付ける |

処理を開始するのは、SSE の `response.completed` で応答と関数呼び出しの両方が完了し、許可された呼び出しが 1 件で、引数のキー・型が一致した場合だけ。途中のテキスト、引数の断片、複数呼び出し、未知の関数を実行しない。実行後の要約は手元で作り、結果やエラーを自動で AI に送り返さない。

WATCAD Python は構文木から登録済み命令とリテラル引数を取り出す。各命令は新しい行から書き始め、最大 96 命令、UTF-8 で 16,384 バイトまで。対象 Body、依存関係、ソリッドの妥当性に加え、対応する板寸法や穴径などを元の依頼および抽出済みの条件と照合する。認識できる条件には限りがある。Pad 終端面の移動は元の押し出し長さの変更として扱う。

**AI の部品変更は必ず Review model changes を経由する。** 作図中は対象と版を固定し、既存の部品は Apply まで変更しない。プレビューでは選択の置き換えをローカルで再計算できる。修正依頼も同じ部品の確定前の状態から計算する。Apply では表示した候補を 1 回の Undo で戻せるようまとめて確定する。失敗・停止・取消時は未確定の候補を破棄する。確定後に保存を取り消しても変更は残る。

計測のみの依頼や表示操作は直接実行する。Keep Measure は変更として扱う。開いたままの Sketcher や加工パネルに入力するとき、Apply は下書きを変更する。Sketcher の終了や加工の OK は本人が操作する。ファイル選択、上書き、部品のクローズやアプリ終了の確認は手元のダイアログで行う。

## 7. 変更範囲

- src/watcad/ai/ の auth.py、credentials.py で認証と保管、client.py、stream.py でモデル取得と推論を扱う。
- session.py、usage.py、controller.py が会話、実測値、操作の可否を管理し、panel.py と dock.py が表示を担う。
- `ai/modeling.py` が送信内容と応答の検査、`scriptmodel.py` が部品の要約と要求照合、`scriptui.py` が対象管理・計算・プレビュー・確定を担う。WATCAD Python コンソールも同じ作図処理を使う。
- `codehistory.py` で確定したコードと加工の対応を管理し、部品の保存時に `.watPart` に記録する。会話、使用量、ログイン情報は保存しない。部品を開いただけで AI 推論や保存コードの実行は始まらない。

## 8. 依存関係

認証には `PyJWT[crypto]` を使う。macOS では `pyobjc-framework-Security` で既存のキーチェーン項目を使い、Linux では `SecretStorage` で Secret Service の既定のコレクションを開く。パネル初回表示まで保管先に接続しない。保管処理はワーカーで実行し、`QLockFile` でプロセス間の読出し・更新・保存を直列化する。どちらも WATCAD 専用の 1 項目に登録とトークンをまとめる。キーリングの自動作成、ロック解除、認証情報の平文ファイルへの書出しは行わない。

Linux でサービスまたは既定のキーリングがない場合のみ、本人が **Sign in for this session only** を選べる。選択は次回起動に引き継がない。登録とトークンはプロセス内に保持し、保管先が復旧しても自動転記しない。ロック中、重複項目、読書きエラーは解消後に **Retry** で再確認する。

Linux では `ext_agent_host_id` に使うランダムな UUIDv4 の URN だけを、ログイン前に `QStandardPaths.GenericDataLocation` 配下の `WATCAD/chatgpt-host-id` に保存する。一時利用と通常利用で同じ ID を使い、既存登録と不一致のときや ID が破損したときは処理を止める。

保管先の選択、ロック、更新、一時利用を画面なしで確認するには、`QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q tests/test_ai_credentials.py` を使う。Secret Service、ブラウザ、認証は模擬する。実際のキーリングや実アカウントでの動作確認とは分けて扱う。

## 9. 画面

View → WATCAD AI で右側に初期幅 360 px のパネルを開く。初回表示まで接続処理を開始しない。[公式 UI 指針](https://developers.openai.com/siwc/ui-ux-guidelines) を参考に Continue with ChatGPT、モデル、Manage usage を配置する。認証欄は通常 Signed in または Signed out と表示する。登録済みのアカウント名やメールアドレスは ⋯ メニューを開いたときに表示し、切替・追加・Sign out も同じメニューで操作する。Pop Out と Dock で別モニターに移動可能なモードレス窓と本体を往復する。× は生成や下書きを維持して隠す。再表示は右側。Stop は受信停止、End Chat は停止して履歴を残し、次回は空の会話を開く。

履歴と下書きはアカウントごとにメモリだけで管理する。Chat と Model の会話は別々に管理し、それぞれ全タブで共有する。部品の切替や Close All でも保持する。New Chat は別会話、Clear History は現在の会話を確認後に消去。Enter で送信、Shift+Enter で改行、日本語変換中の Enter は確定に使う。回答と生成コードのコピーに対応する。× で隠しても作図は進む。確定前に止めるには Stop を使う。

## 10. リスクと対策

[エラー処理](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery) に従い HTTP 成功後の SSE 内の失敗も扱う。response.completed のみ正常完了。Stop は接続を中止するが、既に消費した利用枠が戻る保証はない。入力、出力、キャッシュ、推論、合計、モデル、所要時間、セッション累計を表示する。キャッシュと推論は内数。欠測をゼロ扱いせず、週間残量やリセット時刻も推測しない。通信本文、認証 URL、鍵、チャット内容をログやファイルに出さない。

## 11. 段階と受入確認

1. 設計記録後、認証を単体で検証する。本人操作でログイン、再起動、更新、ログアウトを確認する。
2. 権限と動的モデル取得を確認し、Usage の二条件を本人が確認する。ここまでは推論リクエストを送らない。
3. 模擬通信でドッキング、分離、履歴、停止、異常系、入力操作、使用量を検証する。
4. 条件を確認した本人が短い日本語を送信し、回答、複数ターン、停止、生成中の CAD 操作を実アカウントで検証する。
5. API キー不使用、既存 CAD の回帰、マニュアルを確認する。模擬検証と実機・実アカウント検証は区別し、実測前に完了と判定しない。

## Phase 0 の検証記録　2026-12-20

[テキストチャットの画面](docs/assets/screenshots/ai-workbench.png)と[Model による作図画面](docs/assets/screenshots/ai-model.png)を比較できる。

リポジトリ直下で依存関係を同期し、macOS のデスクトップで実行する。OAuth のテストではループバックの一時ポートを使う。認証先と推論先は模擬応答に置き換えている。実アカウントの認証情報や API キーは不要。

```sh
uv sync --locked --extra gui
uv run --locked --extra gui pytest -q tests/test_ai_*.py
```

AI 関連の自動テスト 67 件が合格した。別途、macOS Keychain の専用テスト項目でダミーデータの保存、復元、更新を確認し、項目を削除した。

| 受入項目 | 今回の確認 | 引き続き実際の環境で確認すること |
|---|---|---|
| ログイン、許可、更新、再起動、ログアウト | 模擬サーバーでの認証応答、実際のループバック、署名検証、保管先の差し替え、失効失敗を含むテスト | 本人のブラウザ操作、個人 Pro での許可、再起動、失効 |
| モデル取得と課金防止 | モデル候補の抽出、権限と確認の欠落時の送信拒否、API キー不使用、上限到達後の停止 | Usage での設定の可否、選択した登録で実際に取得したモデル |
| 日本語、会話、停止、使用量 | 模擬ストリーム、入力変換、複数ターン、履歴制限、中断、集計と欠測表示 | 本人が確認後に送信した会話と実際の使用量 |
| 分離、復帰、CAD の操作 | 実際の Qt・VTK 画面で模擬受信中の視点変更と Part 切替、非表示、復帰、End Chat、保存を確認 | 物理モニター間での移動と抜き差し、実際の回答受信中の操作 |

実アカウントでの検証は未実施。認証、利用許可、モデル一覧の取得までは質問を送らずに確認できる。実際の会話を始める場合は[利用設定の確認手順](docs/manual/ai.md)に従う。検証結果を共有するときはトークン、認証 URL、個人情報、会話の本文を含めない。

### CAD の回帰テスト

全体実行時点の 903 件中 899 件が合格し、既存のソリッド書き出しテスト 4 件が失敗した。変更前のコミット `01f8693` のコードを別フォルダに展開して同じ失敗を確認した。4 穴プレートでは選択用の 48 点のうち実頂点は 8 点であり、残り 40 点は円の中心や四等分点である。従来のテストはすべてを実頂点と比較していた。実頂点を漏れなく照合し、円の補助点は対応するエッジの隣接面で確認するようにテストを更新した。形状演算と書き出し処理は変更していない。

修正後のソリッドと点選択の関連 14 件が合格した。追加したテストを含む AI 関連 67 件も別途合格した。全体実行と対象別の実行を合わせ、最終的な 910 件の各テストで合格を確認した。

## Phase 2 の動作確認

[WATCAD Python v2](docs/development/python-api/README.md) の命令と画面操作を別々に登録する。画面操作の命令は Console や保存コードから実行できない。各タブの番号は開いている間維持し、変更先とコピー元を区別する。

| 段階 | 主な処理 | 確認項目 |
|---|---|---|
| 2A | `scriptops.py`、`scriptbolt.py` | 穴径・深さ・軸・入口、ボルトの着座・同心・すきま、元形状を保持、計測キャッシュと Keep Measure |
| 2B | `scriptsketch.py`、`scriptdraft.py` | 作図、寸法・拘束・トリム、開いている Sketcher の下書きと Undo |
| 2C | `scriptfeatures.py` | 押し出し・回転、フィレット・面取り、6 種のブーリアン、領域選択のプレビュー |
| 2D | `scripthistory.py`、`codehistory.py` | 依存確認、削除、コピー、参照の固定・再割当、保存後のコード追跡 |
| 2E | `scriptactions.py` | 対象の選択、カメラ、表示・外観、定義画面を開き手動作業に引き継ぐ |
| 2F | `scriptui.py` | タブをまたぐ依頼、モデルの確定・保存取消、ファイル選択とウィンドウ操作 |

```sh
.venv/bin/python -m pytest -q tests/test_ai_*.py tests/test_cadscript.py \
  tests/test_codehistory.py tests/test_script*.py
```

実際の Qt 画面と SMLib の形状計算に対し、認証と応答をテスト用に置き換える。実サービスの出力品質や利用量はこのテストでは評価しない。

## Phase 1 の検証と使用量

### ローカルでの作図と保存を確認する

GUI と SMLib をビルド済みの macOS で、次のテストを実行する。認証・通信の模擬応答と実際の Qt 画面、形状計算、SQLite ファイルを組み合わせる。実アカウントの利用枠は使わない。

```sh
.venv/bin/python -m pytest -q tests/test_ai_*.py tests/test_cadscript.py \
  tests/test_codehistory.py tests/test_script_model.py tests/test_script_workbench.py
```

- 新規作成では 100 × 60 × 10 mm の板、直径 6 mm の貫通穴 4 個、各辺からの距離 10 mm と体積約 58,869.03 mm³ を照合する。穴の径や位置が違う場合、指定された止まり穴が貫通する場合、選択以外の辺を加工する場合は適用を拒否する。
- 既存部品では板幅の変更、Pad 終端面の移動案と影響範囲の確認、計算中の停止、タブの切替制限を検証する。見落とした条件を含む可能性のある提案はプレビューで確認する。すべての自然文の意味が検証できる保証はない。
- 保存形式 5 では `code_sources`、`code_versions`、`code_bindings` で作成元、版、複数要素との対応を管理する。手作業で板厚を 15 mm に変更した後、コードの穴径だけを 8 mm に変え、板厚が 15 mm のままであることを確認する。Undo、Redo、再読込、別名保存、Body コピーでの履歴も対象とする。

### 送信本文のサイズをオフラインで比較する

模擬通信で Model のパネルから Responses へ送る JSON 本文を UTF-8 に変換し、送信直前のバイト数を測る。依頼は「100×60×10 mm の板。四隅から 10 mm に直径 6 mm の貫通穴を 4 個。」で固定する。模擬の新規部品、会話、選択モデル、ツール定義、実行規則を共通にし、ローカルの命令説明だけを切り替える。

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q -s tests/test_ai_model.py -k compact_reference
```

| 命令説明 | 送信本文の実測値 |
|---|---:|
| 該当分野の説明と他分野の関数名一覧 | 3,676 バイト |
| 全分野の命令説明 | 4,946 バイト |

この例での差は 1,270 バイト。送信先を模擬したテストで、アカウントへの接続や推論は行っていない。バイト数からトークン数、契約枠の消費、料金の差は算出できない。命令やツールの定義を更新した場合は同じ手順で再測定する。

### 4 穴プレートで使用量を比較する

以下は**実アカウントでの測定手順**で、結果は未取得。本人が [利用設定の 2 条件](docs/manual/ai.md#初めて接続するとき) を確認し、利用枠を使って比較するときに実施する。

1. アカウント、AI モデル、**Low reasoning** の設定をそろえる。各試行で **Model** の **New Part** を選び、**New Chat** で空の会話にする。
2. 以下の共通文に、A または B の指示を 1 つだけ加えて送信する。追加質問があれば同じ設計条件で答える。修正が必要なら、**Fix with AI** の実施回数も記録する。

   > XY 平面の原点を左下に、100×60×10 mm の板を +Z 方向に作成。四隅に直径 6 mm の貫通穴を 4 個、穴中心は隣り合う各辺から 10 mm。幅と高さを駆動寸法にし、穴同士を等径拘束して、外形寸法を変更しても端からの距離を保つこと。

   | 試行 | 追加指示 |
   |---|---|
   | A 基本命令 | スケッチ、寸法、拘束、Pad、Pocket の基本命令だけで作成し、複合命令を使わないでください。 |
   | B 複合命令 | 複合命令 `plate()` と `corner_holes()` を使ってください。 |

3. **Code** で実際に使われた命令を確認する。形状・体積に加え、スケッチの自由度、等径拘束、上面支持、端辺への参照、Pocket の Through All を照合する。例として板幅を 110 mm に変え、右の穴中心が X=100 mm に追従したら元に戻す。基本命令だけでは新しく作った辺を同一依頼で参照できない場合がある。固定座標の穴など、再編集時の挙動が異なる結果は条件未達として区別する。
4. 送信ごとに実際のモデル、秒数、Input、うち cached、Output、うち reasoning、合計を転記する。**Task** の送信回数と合計には、同じ依頼の確認と明示的な修正が含まれる。さらに新しい依頼に分けた場合は、完成までの各 Task を 1 度ずつ集計する。**Session** はアカウント単位で Chat と Model を合算するため、個別の比較には加えない。
5. 成否と作図条件を併記し、同等の結果が得られた試行だけで合計の差を比べる。`cached` と `reasoning` は内数。`—` や `(partial)` は欠測として記録する。秒数は AI の応答までの値なので、形状計算や人の確認も含めた所要時間は別に測る。

| 試行 | 条件達成・不足項目 | 実モデル・推論設定 | 送信回数（修正回数） | Input（cached） | Output（reasoning） | 合計 tokens | 応答秒数 / 完了秒数 |
|---|---|---|---:|---:|---:|---:|---:|
| A | 未測定 | — | — | — | — | — | — |
| B | 未測定 | — | — | — | — | — | — |
