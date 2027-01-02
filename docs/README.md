← [導入](installation.md)　｜　[WATCAD トップ](../README.md)　｜　[チュートリアル](tutorials/README.md) →

# WATCAD 操作マニュアル

初めての方は、白紙の画面から **Help > Samples** を開いてみましょう。画像をクリックすると、手元で自由に編集できるコピーが開きます。

| 使いたい機能 | 開くサンプル | 最初に試す操作 |
|---|---|---|
| [Part Design](#初めて使う) | Parts → Four-Hole Plate | 左ドラッグで回転。ツリーの `Pad.1` をダブルクリックし、`Length` を 12 mm に変更して **Preview** |
| [Assembly Design](#部品を組み立てる) | Products → Cooling Fan Unit | `Impeller.1` を選び、**Manipulation** で羽根車を回転 |
| [Simulation](#部品の変形と応力を調べる) | Simulation → Cantilever Bending | **Compare** で 100 N と 50 N のたわみを比較 |
| [機構解析（開発版）](manual/kinematics.md) | Simulation → Slider Crank | **Results** をダブルクリックし、**Play** でピストンの往復を確認 |
| [Python Scripts](#python-で技術計算を残す) | Python Scripts → Beam Deflection Comparison | ツリーの **Python Output** をダブルクリックし、たわみ曲線と **Values** の数値を確認 |
| [Markdown](#技術レポートを作る) | Markdown → Cantilever Beam Report | **Markdown Documents** の **Cantilever Beam Report** をダブルクリックし、高さ 10 mm の梁を採用しなかった理由を読む |
| [カメラワーク（開発版）](tutorials/camera-work.md#完成例を再生する) | Utilities → Fan Camera Paths | **Camera Paths** の **Fan spin** をダブルクリックし、**Preview** でファンの回転を確認 |

自分で部品を作るときは **File > New Part** を選びます。ボタンやメニューは画面と同じ英語名で記載しています。

- [4穴プレートを白紙から作る](manual/tutorial.md)
- [サンプルの開き方と保存方法](manual/samples.md)
- [アイコン一覧](manual/icons.md) · [ショートカット](manual/shortcuts.md) · [困ったとき](manual/troubleshooting.md)
- [Python と AI で作図する](#python-と-ai-で作図する)
- [梁の設計を、解析から採否の判断まで追う](tutorials/README.md#片持ち梁で設計の流れを学ぶ)

## 初めて使う

| 章 | できるようになること |
|---|---|
| 01　[WATCAD の考え方](manual/introduction.md) | 平面、スケッチ、加工、Body の関係をツリーで読む |
| 02　[画面とツール](manual/interface.md) | 操作の案内を見つける、三角マークでアイコンを展開する |
| 03　[マウスとトラックパッド](manual/navigation.md) | 回転、パン、ズーム、回転中心の変更、正面に戻す操作 |
| 04　[4穴プレート入門](manual/tutorial.md) | 新規作成から計測、保存、再編集までを実際に試す |
| 05　[要素の選択](manual/selection.md) | 面、辺、頂点を選び分け、複数の選択を加工に引き継ぐ |

## スケッチを描く

| 章 | 目的 |
|---|---|
| 06　<img src="assets/icons/rectangle.png" alt="Rectangle" width="26"> [作図と数値入力](manual/sketcher.md) | 線、矩形、円、円弧、補助軸などを描く。スナップとドラッグを使う |
| 07　<img src="assets/icons/dimension.png" alt="Dimension" width="26"> [寸法](manual/dimensions.md) | 長さ、距離、角度、直径、半径を付ける。赤い参考寸法を読み取る |
| 08　<img src="assets/icons/constraints.png" alt="Constraints" width="26"> [幾何拘束](manual/constraints.md) | 一致、平行、対称などの関係を保つ。3D の辺や頂点を参照する |
| 09　<img src="assets/icons/trim.png" alt="Quick Trim" width="26"> [トリムと削除](manual/trim.md) | 余った線や円弧を切り詰める。図形や拘束を削除する |

## 立体を作る

| 章 | 目的 |
|---|---|
| 10　<img src="assets/icons/pad.png" alt="Pad" width="26"> <img src="assets/icons/pocket.png" alt="Pocket" width="26"> [Pad / Pocket](manual/pad-pocket.md) | 厚さを付ける、止まり穴と貫通穴を作る、押し出し方向を変える |
| 11　<img src="assets/icons/shaft.png" alt="Shaft" width="26"> <img src="assets/icons/groove.png" alt="Groove" width="26"> [Shaft / Groove](manual/shaft-groove.md) | 回転軸を選び、段付き軸と溝を作る |
| 12　<img src="assets/icons/edgefillet.png" alt="Edge Fillet" width="26"> <img src="assets/icons/chamfer.png" alt="Chamfer" width="26"> [Edge Fillet / Chamfer](manual/fillet-chamfer.md) | 複数の辺を丸める、角度や2方向の長さで面取りする |
| 12a　<img src="assets/icons/circularpattern.png" alt="Circular Pattern" width="26"> [円形パターン](manual/circular-pattern.md) | 加工や Body 全体を軸の周りに並べる、3D 寸法で不等ピッチを設定する |
| 13　<img src="assets/icons/body.png" alt="Body" width="26"> [複数の Body](manual/bodies.md) | 作図先を切り替え、別の Body の上面やエッジを使う |
| 14　<img src="assets/icons/uniontrim.png" alt="Union Trim" width="26"> [ブーリアン演算](manual/boolean.md) | Body を足す・引く、交差した部分を残す、離れた立体や空洞を取り除く |
| 15　[ツリーの要素をコピーして貼り付ける](manual/body-copy.md) | 加工、Sketch、ShapeSet、計測を再利用する、Body を複製して参照を修復する |
| 16　[依存関係と削除](manual/dependencies.md) | Parents/Children で参照を調べ、削除や切り離しの影響を判断する |

## 見直す・残す・比較する

| 章 | 目的 |
|---|---|
| 17　[色・透明度・表示スタイル](manual/appearance.md) | 1面だけを透かす、外観を戻す、7種類の表示を比べる |
| 18　[再編集と履歴](manual/history.md) | 加工をやり直す、体積と重心を調べる、Undo / Redo を使う |
| 19　<img src="assets/icons/measure-between.png" alt="Measure Between" width="26"> <img src="assets/icons/measure-item.png" alt="Measure Item" width="26"> <img src="assets/icons/measure-inertia.png" alt="Measure Inertia" width="26"> [計測と結果の保存](manual/measure.md) | 穴の間隔と隙間を測り分け、半径・面積・質量・慣性を調べる |
| 19a　<img src="assets/icons/apply-material.png" alt="Apply Material" width="26"> [材料設定と質量の比較](manual/materials.md) | Part に材料を割り当てる、物性値を編集する、同じ部品の質量を GUI と Python で調べる |
| 20　[ファイルの操作](manual/files.md) | .watPart、.watProduct、.watSim を開く、Save All と Save Management で保存先と参照関係を管理する、まとめて閉じる |
| 21　[複数の部品を並べる](manual/windows.md) | タブと子ウィンドウを切り替え、違う角度で並べる |
| 22　[困ったとき](manual/troubleshooting.md) | 操作できない原因を探す、Warning と Error を見分ける |
| 23　[ショートカット](manual/shortcuts.md) | キー操作を調べる |
| 24　[アイコン一覧](manual/icons.md) | 画面上の絵から機能を探す |

## Python と AI で作図する

**Tools > Python Console** では、ログインや通信なしで作図できます。**View > WATCAD AI** からは文章で作図を依頼し、プレビューを見て **Apply** で確定できます。

| 章 | 目的 |
|---|---|
| 25　[WATCAD AI](manual/ai.md) | ChatGPT の利用設定を確認し、選択した穴に合う簡易ボルトを別 Body に作る。プレビューでの修正と手動操作への引き継ぎ |
| 26　[Python Console とコード履歴](manual/python.md) | 作図関数を試し、Properties でコードを確認して手動変更を残したまま再編集する |

> WATCAD AI は個人の ChatGPT Pro を想定した試験機能です。初回送信前にクレジット利用と週間上限を確認してください。初期設定の **Model** は開いている全タブの部品名と要約を送ります。送信内容は **Review** で確認できます。文章だけで質問する場合は **Chat** を選びます。

## 3D 空間に点・線・面を作る

| 章 | 目的 |
|---|---|
| 27　<img src="assets/icons/plane.png" alt="Plane" width="26"> <img src="assets/icons/spline.png" alt="Spline" width="26"> <img src="assets/icons/extrude.png" alt="Extrude" width="26"> [基準要素・3D 曲線・サーフェス](manual/geometry.md) | 補助平面にスケッチを描く、穴の中心を求める、スプラインや円筒面を作り、ShapeSet で整理する |
| 28　<img src="assets/icons/shapeset.png" alt="ShapeSet" width="26"> [ShapeSet の整理](manual/shapeset-management.md) | 点・線・面をまとめて移動する、参照順に並べる、子のグループを解除する |
| 29　<img src="assets/icons/intersection.png" alt="Intersection" width="26"> <img src="assets/icons/projection.png" alt="Projection" width="26"> <img src="assets/icons/split.png" alt="Split" width="26"> [断面・投影・曲線と面の加工](manual/shape-operations.md) | 4 穴プレートの外周を押し出す、円筒面に窓を開ける、交差する 2 面をトリムする |

## 部品を組み立てる

| 章 | 目的 |
|---|---|
| 30　<img src="assets/icons/assembly-product.png" alt="Assembly Design" width="26"> <img src="assets/icons/assembly-fix.png" alt="Fix" width="26"> [Assembly Design](manual/assembly.md) | 4 穴プレートにボルトを 4 本取り付ける。組立の階層を作り、拘束と参照を更新して保存する |
| 開発版　[機構解析 Kinematics](manual/kinematics.md) | 冷却ファンの回転を計算して 3D で再生する。`.watSim` に保存し、Python Scripts で求めた回転量とグラフを Markdown に残す |

## 部品の変形と応力を調べる

| 章 | 目的 |
|---|---|
| 31　[Simulation で部品を解析する](manual/simulation-workbench.md) | 梁と 4 穴プレートを解析する、拘束節点や断面の応力を確認する、ケースを比較する、`.watSim` を保存して開き直す |
| 32　[線形静解析の自動検証と Python API](manual/simulation.md) | 梁理論と計算結果を比較する、面グループと条件を JSON で再利用する、コマンドや Python から計算する、穴の分割数を変えて収束を調べる |
| 33　[メッシュを設定して品質を確認する](manual/sim-mesh.md) | 穴の円周を 32 分割する、要素の次数や細かさを選ぶ、メッシュを共有・複製する、品質を 3D で確認する |
| 34　[点と経路の結果を調べる](manual/probe-path.md) | Probe、Path、断面からの選択、円孔の応力グラフ、CSV 出力 |
| 35　[頂点変位と分布表面力](manual/verification-setup.md) | 頂点の変位を成分ごとに指定し、表面力の分布と合力を確認する |
| 36　[構造解析の精度を検証する](manual/verification.md) | 片持ち梁と円孔板の理論解、実測値、誤差とメッシュ収束、検証レポート |
| 37　[結果評価と収束比較の Python API](manual/verification-api.md) | 任意の位置や経路で結果を取得し、メッシュ条件を変えて比較する |

## Python で技術計算を残す

寸法や材料を変えたとき、同じ計算で案を比べられるように、**Python Scripts** に計算手順を保存します。部品の体積、組立の質量、解析の変位などをモデルから読み取れます。**Keep Results** をオンにすると、コードと一緒にグラフや数値も残せます。

| 章 | 目的 |
|---|---|
| 37a　[Python Script Editor](manual/python-scripts.md) | NumPy・SciPy で計算し、Matplotlib の図と数値表を作る。参照先や結果が古くなっていないかを確認する |

- [PY01　解析済みの梁に Python を追加し、たわみを理論値と比較する](tutorials/python-cantilever.md)

## 技術レポートを作る

**Markdown Documents** には、設計条件、検討した案、採否の理由を書きます。たとえば「梁を高くするとたわみは減るが、質量は増える」という判断を、数式や図、Python の計算結果と一緒に残せます。部品・組立・解析のどこからでも始められます。

| 章 | 目的 |
|---|---|
| 38　[Markdown Documents](manual/reports.md) | 数式を書く、Python の計算結果を参照する、図入りの HTML を書き出す |
| 39　[Asset Manager](manual/report-images.md) | 画像を挿入する、使用箇所を調べる、置換や圧縮で容量を調整する |
| 40　[Capture View と更新](manual/report-update.md) | 3D ビューを記録する、設計変更後に計算や図を更新する |

- [MD01　Python の結果を使って梁の高さを選び、根拠を HTML で共有する](tutorials/cantilever-report.md)

## Utilities ｜ その他便利機能

| 章 | 目的 |
|---|---|
| 41　<img src="assets/icons/record_video.png" alt="Record Video" width="26"> [動画の撮影とカメラ経路（開発版）](manual/video.md) | 自分の操作を録画する、見せたい構図を時刻ごとに登録する、機構や変位図を MP4 に書き出す |

- [Help → Samples → Utilities から設定済みのカメラ経路を試す](tutorials/camera-work.md#完成例を再生する)
- [V01　ファンの回転、ピストンの往復、梁のたわみを撮影する](tutorials/camera-work.md)

## 関連資料

- [WATCAD の構想](vision.md)
- [ファイル構成と参照関係](file-structure.md)
- [開発者向けガイド](development/README.md)

手元で読む場合は、クローンしたフォルダの `docs/README.md` を Markdown プレビューで開いてください。画像と作例は相対パスで参照しています。

---

← [導入](installation.md)　｜　[WATCAD トップ](../README.md)　｜　[チュートリアル](tutorials/README.md) →
