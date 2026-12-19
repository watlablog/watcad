# M17　右側の作図と加工アイコン

2026年12月19日、macOSのQt画面で確認した。

## 操作

アイコン本体を押すと表示中の機能が起動する。左下の三角マークを押すと右側のツールバーから左に向かって一覧が開く。左端は直近に選んだ機能で、縦線の右側には固定の一覧が並ぶ。どちらからも同じ機能を起動できる。

| 画面と状態 | 左端 | その右の固定一覧 |
|---|---|---|
| Part Designの起動時 | Pad | Pad、Pocket、Shaft、Groove |
| Pocketを選んだ後 | Pocket | Pad、Pocket、Shaft、Groove |
| Sketcherの初回 | Line | Line、Profile、Rectangle、Circle、Arc、Point、Construction Axis |
| Circleを選んだ後 | Circle | Line、Profile、Rectangle、Circle、Arc、Point、Construction Axis |

機能を選択した時点でボタンのアイコンと名前が変わる。使用中はオレンジで表示する。確定・取消で色が戻り、アイコンはそのまま残る。直近の選択はウィンドウ内で加工と作図に分けて保持し、ファイルや環境設定には保存しない。

## 確認手順

1. アプリを起動し、右側の `Pad` 本体を1回押す。直接加工の定義画面が開く。キャンセルし、今度は左下の三角マークで一覧を開く。左端とその隣に `Pad` が並ぶ。
2. `Pocket` を選ぶ。加工の定義画面が1回だけ開き、右側にオレンジの `Pocket` が表示される。キャンセルしてもアイコンは `Pocket` のままで、本体を押すと再び `Pocket` が始まる。
3. 一覧を開いてEscか一覧の外をクリックする。加工が始まらず、スケッチの選択と作図先のBodyが保たれる。
4. `New Part` からSketcherを開く。`Line` 本体で線を開始してから、左下の三角マークで一覧を開く。`Circle` を選ぶとすぐ円の作図に切り替わる。Escで終了し、別のスケッチを開いても `Circle` が表示される。
5. 作図ボタン本体か一覧内のアイコンをダブルクリックすると連続作図になる。1回目のクリックで一覧が閉じた後、2回目のクリックが背後の作図面に届いても余分な点は作成されない。
6. Part Designに戻ると加工ボタンは `Pocket` のままになる。ツリーから `Pad.1` を開いて編集する間は `Pad` を表示し、閉じると `Pocket` に戻る。

## 再検証

```sh
mkdir -p .local/m17
WATCAD_GUI_ARTIFACTS=.local/m17 uv run --locked --extra gui pytest -q tests/test_sketchpalette.py tests/test_workbench.py -k 'palette or flyout or last_feature or english_sample or live_rectangle'
```

初期状態は `features.png` と `palette-geometry.png`、選択後は `features-pocket.png` と `palette-circle-expanded.png`、使用中の表示は `active-pocket.png` と `palette-circle-active.png` で確認できる。


パレットに関する13件が通過した。全467件のうち初回は計算・モデル関連305件と画面関連161件が通過し、F3のツリー切替が1件失敗した。テストでウィンドウがアクティブになるのを待ってからF3を送るように変更した。アプリ側のF3処理は変更していない。ビューア、ワークベンチ、パレットの計53件をまとめて再実行し、F3を含めて通過した。

Qtのマウス・キーイベントで操作し、出力した画像でアイコンの並びとハイライトを確認した。実機マウスでの手動操作は未確認。macOSで従来と同じロケール、コンテナレイヤー、`Context leak detected, msgtracer returned -1` の警告が出た。
