[← 困ったときは](troubleshooting.md) · [操作マニュアル](../README.md) · [アイコン一覧 →](icons.md)

# ショートカット早見表

Macの `⌘` はCommand、`⌃` はControl、`⌥` はOption、`⇧` はShiftです。図形を操作するときはモデル領域、行を操作するときはツリーを先にクリックします。数値入力欄にカーソルがあるときは、その欄での入力が優先されます。

## ファイルと履歴

| キー | 操作 |
|---|---|
| ⌘N | File > New Part　新規部品を追加 |
| ⌘O | File > Open…　部品と組立をまとめて開く |
| ⌘S | File > Save　初回は保存先を指定、以降は上書き |
| ⇧⌘S | File > Save As…　別の場所に新しい文書 ID で保存。組立が参照する部品は共有されます |
| ⌘W | File > Close　現在の部品または組立を閉じる |
| ⌘Q | アプリを終了 |
| ⌘Z ／ ⇧⌘Z | Edit > Undo ／ Redo　現在の文書の変更を戻す・やり直す。Sketcherでは編集中のスケッチが対象 |

複数部品をまとめて閉じるには [File > Close All](files.md) を使います。

## 視点と選択

| 操作 | 結果 |
|---|---|
| 左クリック ／ 空白をクリック | 選択の置き換え ／ 選択解除 |
| ⌘ または ⌃ ＋クリック | 選択に追加、選択済みならその要素を解除 |
| 左ドラッグ | 通常の 3D 画面で回転。Sketcher の Select / Edit では空白から[範囲選択](sketcher.md#枠でまとめて選ぶ) |
| 中クリック ／ 中ドラッグ | 回転中心を画面中央へ移動 ／ パン |
| 中を保持し、左か右を押したままドラッグ | 回転。Sketcherで作図中も使用可 |
| 中を保持し、左か右を1回クリックして離し、上下ドラッグ | 上で拡大、下で縮小 |
| ⌃ ＋中ドラッグ ／ ホイール | ズーム |
| トラックパッドの2本指スクロール ／ ピンチ | パン ／ ズーム |
| ⌥ ＋左ドラッグ | Sketcherで作図中も回転 |
| F3 | View > Specification Tree　開いている全部品のツリー表示を切り替え |

<img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> 全体を見るには **Fit All**、<img src="../assets/icons/normal-view.png" alt="Normal View" width="24"> スケッチ平面に正対するには **Normal View** を押します。[マウス操作の図解](navigation.md)も参照してください。

## ツリー・加工パネル

| 操作 | 結果 |
|---|---|
| ⌘ ＋クリック ／ ⇧ ＋クリック | ツリーの行を個別に追加・解除 ／ 範囲選択 |
| ⌘C ／ ⌘V | ツリーで選んだ [加工、スケッチ、ShapeSet、計測、Body をコピー](body-copy.md) ／ 同じ部品や別の部品に貼り付け。[結果だけを貼る場合](body-copy.md#履歴と結果を選ぶ)は右クリックの `Paste...` |
| ⌘C ／ ⌘V（部品名を選択） | 部品のツリー最上段をコピー ／ [Product にインスタンスを追加](assembly.md)。繰り返し貼り付けて同じ部品を使えます |
| F2 | ツリーで 1 つ選択した [ShapeSet や点・曲線・面](shapeset-management.md) の名前を変更 |
| ドラッグ＆ドロップ | [横線の位置に Body・ShapeSet を挿入](bodies.md#ツリーの並び順)。行の中央で ShapeSet をその中へ移動。部品名かツリー下の余白で Body の外へ移動 |
| Space | ツリーで選択した Body、スケッチ、基準平面、ShapeSet、幾何要素などの表示切替 |
| ダブルクリック | スケッチ・加工は再編集。部品名・Body・Solidは Properties を表示。赤い「！」付きのBodyは参照の修復、固定した参照の行は付け替え |
| Delete または Backspace | ツリーで直接選んだ対象を削除。ほかへの影響がなければ即時実行 |
| Enter ／ Return | [削除確認](dependencies.md)で Delete が有効な場合は削除を実行。Edge Fillet・Chamferの3D画面では有効なOKを実行 |
| 参照欄にフォーカスして Space、↑、↓ または F4 | Pad・Pocket・Shaft・Grooveの輪郭、方向、軸の候補を開く |
| 参照欄にフォーカスして Enter ／ Return | 画面上で参照を選ぶ操作に入る |

## Assembly Design

| 操作 | 結果 |
|---|---|
| ダブルクリック | 組立内の子 Product を作業対象にする。外部ファイルを参照する行ではその文書を開く。拘束名や画面上の記号では拘束を編集 |
| Space | 選んだ部品・子 Product または拘束記号の表示を切り替える |
| Delete または Backspace | 組立から選んだインスタンスや拘束を削除。参照元のファイルは残る |

## Sketcher

| 操作 | 結果 |
|---|---|
| 作図アイコンをダブルクリック | 連続作図。Dimension と Quick Trim もダブルクリックで繰り返し |
| Select / Edit・Constraints で ⇧ ＋クリック | ⌘ または ⌃ ＋クリックと同じく選択に追加・解除 |
| Select / Edit で空白から左ドラッグ | 枠内に完全に収まる図形・寸法値・拘束記号を選択。⌘、⌃、⇧ のいずれかを押しながら囲むと追加・解除。ドラッグ中の Esc で取消 |
| 作図中に ⇧ を保持 | スナップとグリッド吸着を一時解除 |
| N または数値を入力 | 座標、長さ、直径など、作業段階に応じた Numeric Input を開く |
| Tab ／ Enter | 入力欄を移動 ／ 入力値を適用 |
| Profile中に Enter | 開いた折れ線のまま終了。閉じるときは始点をクリック |
| Constraintsで Enter | チェックした拘束の変更をまとめて確定 |
| Select / Edit で寸法をダブルクリック | 編集可能な寸法の値を変更 |
| Delete または Backspace | 選択した図形・寸法・拘束を削除 |

## Escで何が取り消されるか

- **一覧が開いているとき**は一覧を閉じます。**視点操作中**は操作ガイドが消え、作図や加工は継続します。
- **通常の3D画面**では選択を解除します。**支持面の選択待ち**ではコマンドを終了します。
- **方向・軸の指定中**はその欄の選択待ちを終了します。加工自体を取り消すには `Cancel` を使います。
- **Sketcher** では入力欄を閉じるか、作図や拘束のプレビューを終了して `Select / Edit` に戻ります。スケッチを残して3Dに戻るには <img src="../assets/icons/exit.png" alt="Exit Sketcher" width="24"> **Exit Sketcher** を使います。

[← 困ったときは](troubleshooting.md) · [操作マニュアル](../README.md) · [アイコン一覧 →](icons.md)
