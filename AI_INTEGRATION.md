# WATCAD AI Integration — Phase 0

2026-12-20　ローカル実行型 OSS、Apple Silicon Mac、個人の ChatGPT Pro を最初の対象とする。目的は WATCAD の中で日本語のテキスト会話ができること。実際に使う手順は[操作マニュアル](docs/manual/ai.md)にまとめる。

## 1. 現在の WATCAD

Python 3.12、PySide6、PyVistaQt と VTK、SMLib で構成する。ViewerWindow がメニュー、ツールバー、MdiWorkspace を所有し、Part ごとにビューポートとツリーがある。作図パネルを開くと文書の切替に制限がかかる。AI パネルはメインウィンドウに一つ置き、作図コマンドの状態や形状計算のプロセスから独立させる。白紙画面や Close All 後にも使える。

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
| 資格情報 | Keychain | 子プロセスにも渡す | 補助側で保管 |
| ストリーム・会話・使用量 | SSE、送信履歴を厳選 | RPC、スレッド・ツール管理が増える | 補助側で受信・転送 |
| 将来の CAD 連携 | 許可した操作だけをアプリで定義 | エージェント・ツール利用を再検討 | 追加の連携が必要 |
| 依存・配布 | Python と Qt、公開プロトコル | Codex とその配布条件 | Node.js、非商用ライセンス |

[Codex app-server](https://developers.openai.com/siwc/token-sharing-open-source/codex-app-server) は独自の OAuth 更新処理も必要になる。[公式 DevKit](https://github.com/openai/sign-in-with-chatgpt-devkit) のコードには[非商用条件](https://github.com/openai/sign-in-with-chatgpt-devkit/blob/main/LICENSE)がある。WATCAD ではいずれも同梱しない。

## 6. アーキテクチャと送信範囲

GUI には認証状態とモデル候補を渡す。資格情報、通信、会話、集計を別々に管理する。[モデル取得と推論](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference) に従い同じ OAuth で GET /v1/models の models 配列から visibility=list をサーバー順に表示。display_name を見せ、選んだ slug を POST /v1/responses に渡す。固定モデルや試験送信は用いない。

入力配列には本人の質問と直近の正常完了した最大 6 往復、過去分合計 12,000 文字までを入れる。古い往復から外し、省略を入力欄の近くに表示する。store=false、stream=true。推論レベルは対応情報を確認できる場合に限る。[プレビュー制限](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations) に従い、HTTP の previous_response_id、max_output_tokens 等は送らない。形状、ファイル名、選択、画像、操作履歴を参照せず、ファイル送信、外部ツール、Python 実行、MCP、CAD 操作を提供しない。

## 7. 変更範囲

- src/watcad/ai/ の auth.py、credentials.py で認証と保管、client.py、stream.py でモデル取得と推論を扱う。
- session.py、usage.py、controller.py が会話、実測値、操作の可否を管理し、panel.py と dock.py が表示を担う。
- ui.py と chrome.py に表示メニューとアイコンを追加する。tests/test_ai_*.py、README.md、docs/manual/ai.md とドキュメント索引を整備する。
- .watPart と SMLib の仕様変更は不要。将来の CAD 操作には別途、利用者の許可と取り消せる操作の境界を設計する。

## 8. 依存関係

pyproject.toml の GUI 追加依存と uv.lock に PyJWT[crypto] と macOS 用 pyobjc-framework-Security を追加する。PySide6 の非同期通信とシグナルを利用し、Keychain 等の待ち時間を CAD の GUI から分離する。平文保管への切替は行わない。

## 9. 画面

View → WATCAD AI で右側に初期幅 360 px のパネルを開く。初回表示まで接続処理を開始しない。[公式 UI 指針](https://developers.openai.com/siwc/ui-ux-guidelines) に従い Continue with ChatGPT、アカウント、モデル、Manage usage を表示する。Pop Out と Dock で別モニターに移動可能なモードレス窓と本体を往復する。× は生成や下書きを維持して隠す。再表示は右側。Stop は受信停止、End Chat は停止して履歴を残し、次回は空の会話を開く。

履歴はアカウントごとにメモリだけで管理する。New Chat は別会話、Clear History は現在の会話を確認後に消去。Enter で送信、Shift+Enter で改行、日本語変換中の Enter は確定に使う。回答のコピーに対応する。

## 10. リスクと対策

[エラー処理](https://developers.openai.com/siwc/token-sharing-open-source/errors-and-recovery) に従い HTTP 成功後の SSE 内の失敗も扱う。response.completed のみ正常完了。Stop は接続を中止するが、既に消費した利用枠が戻る保証はない。入力、出力、キャッシュ、推論、合計、モデル、所要時間、セッション累計を表示する。キャッシュと推論は内数。欠測をゼロ扱いせず、週間残量やリセット時刻も推測しない。通信本文、認証 URL、鍵、チャット内容をログやファイルに出さない。

## 11. 段階と受入確認

1. 設計記録後、認証を単体で検証する。本人操作でログイン、再起動、更新、ログアウトを確認する。
2. 権限と動的モデル取得を確認し、Usage の二条件を本人が確認する。ここまでは推論リクエストを送らない。
3. 模擬通信でドッキング、分離、履歴、停止、異常系、入力操作、使用量を検証する。
4. 条件を確認した本人が短い日本語を送信し、回答、複数ターン、停止、生成中の CAD 操作を実アカウントで検証する。
5. API キー不使用、既存 CAD の回帰、マニュアルを確認する。模擬検証と実機・実アカウント検証は区別し、実測前に完了と判定しない。

## 検証記録　2026-12-20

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
