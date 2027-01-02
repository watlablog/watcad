[WATCAD](../README.md) · [構想](vision.md) · [操作マニュアル](README.md) · [開発者向けガイド](development/README.md)

# WATCAD の全体構想と解析計画

WATCAD では、構想・組立・部品のどの段階からでも **Simulation** を使って設計案を比較できる環境を目指します。公開版 0.1.0 では部品単体の線形静解析を、開発版ではさらに[組立の剛体運動学](manual/kinematics.md)を扱えます。組立の静解析と、3D 形状が決まる前の 1D シミュレーションは計画中です。

例えば、4 穴プレートの材料を **Apply Material** で SS400 から A5052 に変更すると、同じ形状でも質量は約 462 g から約 158 g に変わります。**Simulation** では支持面や荷重をそろえて、材料ごとのたわみも比較できます。

- [設計と評価の対応を V 字図で見る](assets/diagrams/simulation-driven-design.svg)
- [アーキテクチャを 1 枚で見る](assets/diagrams/architecture.svg)
- [操作画面から形状生成・組立・解析まで](#操作画面と計算処理)
- [CAD の面から有限要素へ](#cad-の面から有限要素へ)
- [4 穴プレートの作図](manual/tutorial.md) · [材料の設定](manual/materials.md) · [解析ケースの比較](manual/simulation-workbench.md)

## 文書の役割と参照関係

組立（`.watProduct`）は部品（`.watPart`）や子組立を参照します。解析（`.watSim`）の参照先は、静解析では部品、運動学では組立です。部品は単独で開くことができ、どの組立や解析で使われているかを記録する必要はありません。

- [ファイル構成と参照関係図](file-structure.md)
- [組立の更新と参照先の管理](manual/assembly.md)

### どのモデルから結果が得られたか

- [Save As](manual/files.md) で部品を別名保存すると、新しい文書 ID が付きます。既存の組立や解析は引き続き元の部品を参照します。保存管理で切替先に指定した文書だけが新しい部品を参照します。
- 静解析の `.watSim` には、参照先への相対パス、文書 ID、形状の版、保存の版を記録します。計算時の条件と実際に使った物性値は結果とともに保持します。ファイルの移動後は `Relink` で元の部品を再指定します。
- 部品を開いたときに解析ファイルを自動で探索する処理はありません。解析を再開する入口は `.watSim` です。解析と部品を一緒に別名保存すると、独立した新しい組になります。
- 運動学の `.watSim` には組立への相対パス、文書 ID、モデルの版を記録します。剛体を配置ごとに識別するため、同じ部品を複数使っても 1 つだけを回転させられます。
- SPDM（Simulation Process and Data Management）では、どの設計変更を受けて、どの条件で計算し、どの結果を採用したかを追跡します。個々の文書はプロジェクトから取り出して単独で開けるようにします。

## 操作画面と計算処理

**Start** から 3 つのワークベンチを切り替えます。**Simulation** に渡すのは、**Part Design** からは PartBody、**Assembly Design** からは組立の確定配置です。解析条件や結果はどちらも `.watSim` に保存します。

図の **WATCAD · Python** は、文書・履歴・参照を管理する各機能をまとめて表しています。**実線は開発版を含む実装済みの機能、破線は計画中の機能**です。矢印は操作やデータが伝わる向きです。例えば組立解析では、解析文書が組立文書を参照し、形状や配置のデータは組立から解析へ渡ります。

```mermaid
flowchart TB
    Code["WATCAD AI · Model<br/>Python Console"] --> Check["登録済みの命令を検査"]
    Check --> App["WATCAD · Python<br/>文書・履歴・参照管理"]
    GUI["GUI · PySide6"] --> App
    App --> DB["SQLite<br/>部品・組立・解析の保存"]
    App --> Part["Part Design<br/>.watPart"]
    App -.-> Concept["構想設計<br/>3D 形状は不要"]
    App --> Assembly["Assembly Design<br/>.watProduct"]
    App -.-> Project["SPDM<br/>プロジェクト管理"]
    Assembly -->|確定配置・開発版| Sim
    Concept -.-> Sim
    Part -->|PartBody| Sim["Simulation<br/>.watSim"]
    Sim -.-> OneD["1D Simulation<br/>OpenModelica<br/>OMPython"]
    Sim --> Structural["Structural Analysis<br/>構造解析"]
    Sim --> Motion["Kinematics・開発版<br/>剛体運動学 · NumPy・SciPy"]
    Sim -.-> Other["熱伝導・振動解析"]
    Sim -.-> CFD["熱流体解析<br/>OpenFOAM"]
    Structural --> Worker["Part の線形静解析<br/>実装済み"]
    Structural -.-> ProductStatic["Product の静解析<br/>計画中"]
    API["Python API・CLI<br/>解析・検証"] --> Worker
    Worker --> Results["メッシュ・解析結果"]
    Results --> View["3D 表示<br/>PyVistaQt・PyVista・VTK"]
    Motion -->|時刻ごとの姿勢| View
    Results --> Report["HTML レポート<br/>Matplotlib"]
    style Sim fill:#113841,stroke:#24bbae,stroke-width:3px,color:#ffffff
```

### 操作とデータの受け渡し

- **作図の入口**　WATCAD AI の **Model** では ChatGPT が操作を提案します。Python Console から入力した作図コードも同じ仕組みで構文と引数を検査し、登録済みの命令だけを実行します。**Chat** は文章のやり取り専用です。部品ファイルを開いたときに保存済みのコードが実行されることはありません。
- **形状と拘束**　GUI は部品の再計算と組立の **Update** をモデリング用の別プロセスに依頼します。形状生成や幾何演算には、pybind11 で接続した WATCAD の C++ 拡張 `_watcad_native` と、NVIDIA USD BRep に含まれる SM_API・SMLib を使います。スケッチや組立の拘束は NumPy・SciPy で解きます。
- **3D 表示**　部品の面を三角形の集まりで、エッジを折れ線で描画します。組立では配置ごとに座標を変換するため、同じ部品を何か所に置いても、元の加工履歴は共通です。
- **構造解析（Structural Analysis）**　部品単体の線形静解析では、GUI、Python API、CLI が解析条件の定義と計算処理を共有します。GUI と条件を交換するときは 1 ケースずつ JSON に書き出します。メッシュ生成、求解、数値の集計は Qt や VTK を起動せずに実行できます。今後は組立全体の静解析にも対応する計画です。

**関連資料**

- [Python Console](manual/python.md) · [WATCAD AI](manual/ai.md) · [登録済みの命令](development/python-api/README.md)
- [Python API と CLI による解析](manual/simulation.md) · [形状と静解析の検証コマンド](development/testing.md)

### 構想と 3D 設計をつなぐ計画

1. **構想設計で目標を決める。** 3D 形状が決まる前に、OpenModelica でシステムの挙動を見積もります。必要な性能を満たすために、組立や部品に求める質量や剛性の目標を決めます。
2. **部品と組立で仕様を確かめる。** 部品単体では PartBody の変位や応力を調べます。開発版では組立の動きを確認できます。将来の組立の静解析では、各部品の配置と材料に加え、部品間の結合や接触を考慮して、組み付けたときの変形や荷重の伝わり方を評価する計画です。
3. **システム全体を再評価する。** 設計者が 3D モデルから得た質量や、荷重と変位から見積もった剛性を 1D モデルに反映し、要求性能を満たすか再び確かめます。値を見直すタイミングや採用する値は設計者が判断します。

**V 字図の参考資料**

- [VDI/VDE 2206 による製品開発の V モデル（VDI）](https://www.vdi.de/mitgliedschaft/vdi-richtlinien/programme-zu-vdi-richtlinien/vdi-2206)
- [設計の各段階と統合・検証の対応（米国連邦道路庁）](https://ops.fhwa.dot.gov/seits/sections/section3/3_3_1.html)
- [設計のための 1DCAE 概念と実現技術（日本機械学会）](https://shop.jsme.or.jp/view/item/000000000317?category_page_id=series_and_type)

### ワークベンチと保存の単位

1 つのタブに設計モデル（部品または組立）と解析を開いているときも、それぞれ独立した文書 ID、保存先、変更状態を持ちます。タブは作業中の文書名を表示し、関連文書の未保存状態も区別します。ワークベンチを切り替えるとツリー、選択状態、表示モードを復元します。部品側で新たに面を選んだ場合はその選択を Simulation の Setup に渡します。

[Save Management](manual/files.md) では部品・組立・解析の参照をたどり、文書 ID とパスで同じ参照先をまとめます。`SavePlan` が必要な保存と保存先の競合を判定し、保存の実行時に一時ファイルを用意します。依存先から順に反映し、失敗時は書き込み済みのファイルを復旧します。通常の Save では設計モデルと解析を一緒に保存し、管理画面ではモデルだけを選べます。保存による暗黙の解析や組立の Update は行いません。

## Simulation の文書と計算

### 組立の動きを評価する（開発版）

[3D 剛体の運動学（Mechanism Analysis）](development/mechanism-analysis.md) ではジョイントと駆動条件を設定し、位置・速度・加速度を時刻ごとに計算します。機構・ケース・直近の成功結果を `.watSim` に保存し、開き直して 3D で再生できます。再生中も組立の確定配置は変わりません。Python Scripts で時刻歴から求めた値や図を Markdown に引用できます。

### 一つの部品で条件を比較する

1. 解析したい Part を開き、`Start > Simulation` を選びます。部品と視点を保ったまま、`Insert > Static Analysis` で `Static Analysis.1` を作ります。
2. 材料、拘束、荷重、メッシュを設定し、`Compute` で計算します。変位、ミーゼス応力、応力成分や支持部の反力を表示できます。
3. ケースを複製して `Static Analysis.2` を作り、材料だけを変更します。元の Part の質量計測や外観を保ったまま、`Compare` で 2 条件の結果を見比べます。

静解析の `.watSim` は 1 つの部品を参照します。各解析ケース（Study）は条件と結果を個別に持ちます。複数のケースで同じ面を使うときは、文書内で共有する `Face Groups` を使います。

```text
Bracket.watSim
├─ Reference Model
│  └─ Bracket.watPart
│     └─ PartBody
├─ Face Groups
│  └─ Supports
├─ Mesh.1
│  ├─ Global Specification
│  ├─ Mesh History
│  │  ├─ Hole Distribution.1
│  │  └─ Generate Mesh.1
│  ├─ Interfaces · Not applicable
│  └─ Mesh Quality
├─ Static Analysis.1
│  ├─ Material       SS400 (from Part)
│  ├─ Mesh.1
│  ├─ Restraints
│  │  └─ Clamp.1
│  ├─ Loads
│  │  └─ Distributed Force.1
│  └─ Results
└─ Static Analysis.2
   ├─ Material       A5052 (override)
   └─ …
```

### メッシュ設定を解析ケースと分ける

| データ | 役割 |
|---|---|
| 参照形状 | `.watPart` の PartBody を確定形状とし、面・辺・点は加工履歴から一意に復元できる参照を使う |
| Mesh Specification | `Mesh.1` ごとに全体条件と局所条件を定義。解析ケースを作る前にも生成できる |
| [Mesh History](manual/sim-mesh.md#mesh-history-からメッシュだけを更新する) | 保存済みの四面体設定から全体条件、局所条件、生成の依存関係を復元する。有効な条件と現在の PartBody を生成に使う |
| Generated Mesh | 節点・要素・境界の対応を生成条件と形状に基づくキーで共有する |
| Analysis Specification | ケースごとにメッシュの ID、材料、荷重、拘束を持つ。ケース複製時はメッシュ設定を共有する |
| Analysis Result | ケース単位の最終成功結果と使用条件を保持し、現在の条件と比較する |
| Quality Report | 生成時の品質統計と要素別の値を保持。Python では配列を含まない要約を取得できる |

静解析のメッシュ設定を独立して保存する `.watSim` は形式 2 以降です。形式 1 は読み込み時に直辺の 2 次要素として扱います。従来のケースは個別に編集できるようケースごとに設定を作り、同条件なら生成済みメッシュを再利用します。新形式を書き出すのは保存時です。

### 線形静解析で扱う条件

| 項目 | 仕様 |
|---|---|
| 形状 | PartBody 内の確定した最終ソリッドをすべて含める。ブーリアン演算に取り込んだ工具は再加算せず、独立した追加 Body は対象外 |
| 物性 | 等方性・線形弾性、微小変形。Part の材料を継承し、Study ごとに変更可能。材料未設定時の計測用仮密度だけでは解析を開始しない |
| 座標と単位 | グローバル XYZ。画面の mm、GPa、MPa などは計算時に SI 単位へ変換し、結果の表示時に単位を明記 |
| 拘束 | 選択面の完全固定、または面や頂点の XYZ の指定成分だけに変位を設定。未指定成分は自由 |
| 荷重 | 分布力は選択面全体への合計値を N で指定し、面積に応じて配分。圧力は面法線に沿い、重力は密度と加速度から計算。位置によって変わる表面力は Python API・JSON で指定 |
| 離れた立体 | すべてを解析対象に含め、立体ごとに剛体移動・回転の自由度を検査。支持が足りないときは拘束不足を報告 |

### CAD の面から有限要素へ

以下は現在の**部品単体の線形静解析**の処理です。解析用の表面三角形は、PartBody の形状とメッシュ設定から生成します。画面を拡大したり、表示スタイルを変えたりしても解析用メッシュは変わりません。

```mermaid
flowchart TB
    Part["PartBody の確定形状"] --> Surface["SMLib<br/>解析用の表面三角形"]
    Spec["メッシュ設定"] --> Surface
    Surface -->|"面 ID・領域情報"| Gmsh["境界の検査・調整<br/>Gmsh で四面体を生成"]
    Spec --> Gmsh
    Gmsh -->|TET4| Elements["WATCAD<br/>必要に応じて二次化<br/>要素の品質検査"]
    Elements --> Mesh["TET4 / TET10"]
    Cache["互換性を確認した<br/>既存メッシュ"] --> Mesh
    Mesh --> Only["Mesh Only<br/>メッシュを確認して終了"]
    Mesh --> FEM["scikit-fem<br/>剛性行列・荷重の組み立て"]
    Case["材料・荷重・拘束"] --> FEM
    FEM --> Solve["SciPy · spsolve<br/>変位を求める"]
    Solve --> Results["WATCAD · NumPy<br/>反力・応力を計算"]
    Results --> Plot["3D 表示<br/>PyVista・VTK"]
    Results --> Save["GUI で保存<br/>.watSim"]
    Results --> Files["Python API・CLI で出力<br/>NPZ・JSON・HTML"]
```

1. **CAD の面を追跡する。** 固定面や荷重面は加工履歴に基づく参照で記録します。編集後に面の対応が曖昧なら再選択を求めます。SMLib が出力した三角形に面 ID と領域情報を対応付け、Gmsh で閉じた領域を四面体に分割します。WATCAD はメッシュの外表面と CAD 面の対応を検査します。
2. **要素を準備する。** Gmsh が生成した 4 節点の四面体（TET4）を使います。10 節点の TET10 を選んだ場合は、WATCAD が各辺に中間節点を追加します。曲辺指定では境界の中間節点を SMLib で元の面や辺に投影します。要素の反転、体積誤差、CAD 面との偏差を検査します。
3. **変位を求める。** scikit-fem の `ElementTetP1` または `ElementTetP2` で変位を補間し、剛性行列と荷重ベクトルを組み立てます。曲辺の TET10 では形状も 2 次補間します。拘束条件を適用し、SciPy で未知の変位について連立方程式を解きます。
4. **結果を利用する。** 変位から反力と応力を計算し、外力と反力の釣り合いを確認します。GUI では変形倍率や単位とともに分布を表示できます。Python の `Result.save()` と CLI の `watcad sim solve` はメッシュと結果の配列（NPZ）、条件や集計値（JSON）、Matplotlib の図を使った HTML レポートをフォルダに出力します。

- [メッシュ設定と品質の見方](manual/sim-mesh.md)
- [頂点の拘束と位置によって変わる表面力](manual/verification-setup.md)
- [Gmsh の離散形状 API](https://gmsh.info/doc/texinfo/gmsh.html#x2) · [scikit-fem の API](https://scikit-fem.readthedocs.io/en/latest/api.html)

### モデルの変更と再計算

GUI から計算を始めると、確定済みの部品を未保存の編集も含めて一時ファイルに複製します。Python の `StaticStudy.solve()` と CLI の `watcad sim solve` は保存済みの部品を使います。いずれも専用の別プロセスで計算します。GUI では複数ケースを順番に処理し、進捗を表示します。計算中の編集は制限され、`Stop` で中断できます。

表示や条件を変えただけで再メッシュを避けられるよう、PartBody の最終形状、面の対応、カーネルの版、メッシュ設定から再利用の可否を判定します。計算結果については、実効物性と解析に使う拘束・荷重・対象面も照合します。ケースの名前や記号の表示を変えても結果は有効です。

各ケースの最後に成功した結果を SQLite 形式の `.watSim` に保存します。共通のメッシュは 1 回だけ格納し、節点、要素、分布結果の数値配列は圧縮して分割保存します。使用したソルバーの版、計算時間、警告や検証結果も記録します。

| 変更や障害 | 結果の扱い |
|---|---|
| 表示色や視点の変更 | 結果を維持 |
| 材料、荷重、拘束の変更 | 影響を受ける Study だけ再計算待ち。メッシュを再利用 |
| メッシュ設定の変更 | 再メッシュ待ち |
| 参照形状の変更 | 面の対応を確認し、メッシュと結果を更新 |
| 元ファイルの移動や消失 | 保存した結果を閲覧可能。再計算の前に再接続 |
| 計算の失敗・中断 | 直近の成功結果を計算時の条件とともに保持 |

## 片持ち梁による検証

`Help > Samples > Parts > Cantilever Beam` に梁の `.watPart` を用意しました。以下は理論値と合格目標です。[実測結果と再現方法](manual/simulation.md)を公開しています。

```text
 Z ↑              L = 200 mm
   │    ├─────────────────────────────┤
   │    ║━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
   │    ║                             ┃ ↓ 100 N
   │    ║━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
   └─────────────────────────────────────→ X
      固定端                       自由端
```

断面は Y 方向の幅 $b=20$ mm、Z 方向の高さ $h=10$ mm。材料は [SS400 のプリセット](manual/materials.md) とし、[鋼材の材料定数](https://www.jfe-steel.co.jp/products/building/assets/pdf/binran/binran_chapter04.pdf#page=2) からヤング率 $E=205{,}000$ N/mm²、ポアソン比 0.30 を使います。X = 0 の面を完全固定し、X = 200 mm の端面に合計 $F=100$ N を −Z 方向へ均一に分布させます。自重は含めません。

[Euler–Bernoulli 梁の式](https://ocw.mit.edu/courses/2-001-mechanics-materials-i-fall-2006/e5a0d036c217b7c10b335ab17b56dcad_lec21.pdf)から計算した、たわみと曲げ応力の大きさを比較に使います。

| 測定量 | 計算式 | 理論値 |
|---|---|---:|
| 断面二次モーメント | $I=bh^3/12$ | 1,666.667 mm⁴ |
| 先端たわみ | $FL^3/(3EI)$ | 0.78049 mm |
| 固定端の公称曲げ応力 | $FLh/(2I)$ | 60 MPa |
| 梁中央の表面の曲げ応力 | $FLh/(4I)$ | 30 MPa |
| 固定端反力と反力モーメント | $F$、$FL$ | 100 N、20,000 N·mm |

メッシュを粗・中・細の 3 段階で変えます。先端たわみは自由端面の Z 変位を面積で平均し、細かいメッシュで理論値との差 2% 以内、中から細への変化 1% 以内を目標とします。力とモーメントの釣り合い誤差はそれぞれ 0.1% 以内を目指します。

完全固定した端面の縁では局所的に応力が集中するため、曲げ応力は梁中央の上下面で X 方向の垂直応力を比較します。計算ごとに節点数、要素数、計算時間、理論値との差を記録し、変形図、応力分布、メッシュ収束グラフとともに公開します。

## 開発の順序と配布

この表は機能を実装する順序を示します。第 7 段階で予定する 1D シミュレーションは、設計では最初の構想検討から使えるようにします。部品や組立の評価だけを行う場合は、対象のモデルから直接始められる構成を目指します。

| 段階 | 目標 | 利用するデータ |
|---|---|---|
| 1 | 材料設定と質量・慣性計測 | Part 全体で共有する材料名、密度、ヤング率、ポアソン比 |
| 2・現在 | Part 静解析、梁の検証、Simulation ワークベンチ、`.watSim`、Python API・CUI | 形状、面参照、メッシュ、境界条件、結果 |
| 開発版 | Product の剛体運動学、再生と結果の保存 | 確定配置、ジョイント、駆動条件、時刻歴 |
| 3 | Product 静解析 | 各配置の形状と材料、部品間の結合・接触 |
| 4 | 定常・非定常熱伝導、熱応力 | 熱伝導率、比熱、線膨張係数を追加し、温度場を構造解析に渡す |
| 5 | [固有値解析](https://scikit-fem.readthedocs.io/en/latest/listofexamples.html)、振動モードの表示 | 剛性行列、質量行列、固有振動数、固有モード |
| 6 | 周波数応答・過渡応答 | 減衰、加振条件、周波数別の振幅・位相、時刻歴 |
| 7 | 1D CAE | [OMPython](https://openmodelica.org/doc/OpenModelicaUsersGuide/latest/ompython.html) 経由で OpenModelica と連携。3D 形状なしで機能や特性をモデル化 |
| 8 | 熱流体解析 | [OpenFOAM のケース](https://doc.cfd.direct/openfoam/user-guide-v13/case-file-structure) と計算結果を関連付ける |
| 9 | SPDM | 設計・解析の版、計算手順、比較結果をプロジェクト単位で管理 |

WATCAD 0.1.0 は CPython 3.12 向けに macOS arm64 と Linux x86_64 の Wheel を配布しています。`pip install watcad` で GUI、CLI、Python API、静解析をまとめて導入できます。Gmsh はインストール時に外部パッケージとして取得します。画面のない環境向けに GUI 依存を省く構成や Windows 用の配布は今後の検討事項です。

- [配布版の導入](installation.md) · [ソースからのビルド](../README.md#初回ビルド)
- [対応環境と検証記録](development/platform-support.md) · [同梱物と外部依存](../THIRD_PARTY_NOTICES.md)
