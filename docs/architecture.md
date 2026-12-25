[WATCAD](../README.md) · [操作マニュアル](README.md) · [開発者向けガイド](development/README.md)

# WATCAD の全体構想と解析計画

WATCAD では、部品を設計した人が、その形状を使って組立や解析を進め、結果を見て寸法や材料を変更できる環境を目指します。

**現在使える範囲**は部品設計、組立、材料設定、計測、PartBody の線形静解析です。[4 穴プレート](manual/tutorial.md)に [Apply Material](manual/materials.md) で SS400 と A5052 を順に適用すると、形状を変えずに質量を比較できます。SS400 で約 462 g、A5052 で約 158 g です。

[Simulation](manual/simulation-workbench.md) では、開いている部品の支持面と荷重面を選び、複数の解析ケースを比較できます。[Python API とコマンド](manual/simulation.md)でも同じ計算処理を利用できます。

## 文書の役割と参照関係

部品を 1 個設計するには `.watPart` が 1 つあれば足ります。静解析を保存するときは対応する `.watSim` を併せて使います。将来は、複数人で設計変更や計算の経緯を管理したいときに、任意で `.watProject` を作れる構成を目指します。

| 文書 | 担当するデータ | 段階 |
|---|---|---|
| `.watPart` | スケッチ、加工履歴、ShapeSet、材料、外観、保存した計測 | [Part Design](manual/introduction.md) で利用可能 |
| `.watProduct` | 部品や子組立への参照、配置ごとの位置・姿勢、組立拘束 | [Assembly Design](manual/assembly.md) で利用可能 |
| `.watSim` | 部品への参照、面グループ、共用のメッシュ設定、生成済みメッシュ、品質、解析ケース、結果、計算記録 | [Simulation](manual/simulation-workbench.md) で利用可能 |
| `.watDrawing` | 部品・組立の投影図、寸法、注記、参照した解析結果の版 | 将来の Drafting |
| `.watMaterial` | 再利用する材料、出典、物性値の版 | 将来の共通材料ライブラリ |
| `.watProject` | 文書とその版、変更の経緯、計算の入出力、比較・レビューの記録 | 将来の Project Management |

矢印は文書から参照先に向かいます。実線は現在の関係、破線は計画中の関係です。

```mermaid
flowchart TD
    Project[".watProject"] -.-> Drawing[".watDrawing"]
    Project -.-> Sim[".watSim"]
    Project -.-> Product[".watProduct"]
    Project -.-> Part[".watPart"]
    Product --> Part
    Drawing -.-> Product
    Drawing -.-> Part
    Drawing -.-> Sim
    Sim --> Part
    Sim -.-> Product
    Part -.-> Library[".watMaterial"]
```

### どのモデルから結果が得られたか

- [Save As](manual/files.md) で部品を別名保存すると、新しい文書 ID が付きます。既存の組立や解析は引き続き元の部品を参照します。保存管理で切替先に指定した文書だけが新しい部品を参照します。
- `.watSim` には、参照先への相対パス、文書 ID、形状の版、保存の版を記録します。計算時の条件と実際に使った物性値は結果とともに保持します。ファイルの移動後は `Relink` で元の部品を再指定します。
- 部品を開いたときに解析ファイルを自動で探索する処理はありません。解析を再開する入口は `.watSim` です。解析と部品を一緒に別名保存すると、独立した新しい組になります。
- 将来の組立解析では、文書 ID に加えて組立内の配置を特定する ID の列を記録します。例えば、同じねじを 4 本使った組立で、1 本だけに荷重を設定できます。
- SPDM（Simulation Process and Data Management）では、どの設計変更を受けて、どの条件で計算し、どの結果を採用したかを追跡します。個々の文書はプロジェクトから取り出して単独で開けるようにします。

## 操作画面と計算処理

`Start` メニューや右上のアイコンで Part Design、Assembly Design、Simulation を切り替えます。[材料設定](manual/materials.md) は GUI と Python API から行えます。コマンドラインでは `watcad view` で起動し、`watcad verify` で形状を、`watcad sim verify` で[静解析を検証](development/testing.md)できます。

GUI、Python、CUI は線形静解析の条件定義と計算処理を共有します。GUI では複数のケースをまとめて保存し、ほかの入口と条件を交換するときは 1 ケースずつ JSON を使います。下図では、計画中の機能への接続を破線で示します。

```mermaid
flowchart TB
    GUI["GUI / PySide6・PyVista"] --> Core["文書・履歴・操作の検証"]
    Python["Python API"] --> Core
    Commands["CUI / watcad"] --> Core
    AI["WATCAD AI・Python Console"] --> Script["登録済みの作図・計測関数"]
    Script --> Core
    Core --> Design["部品設計・組立・材料・計測"]
    Design --> Kernel["SMLib"]
    Core --> Sim["解析条件・実行・結果管理"]
    Sim --> FEM["Gmsh・scikit-fem・SciPy"]
    Sim -.-> External["OpenModelica・OpenFOAM"]
    Core -.-> Project["SPDM"]
```

画面のない環境でも、解析条件の操作、メッシュ生成、求解、数値の集計を Qt や VTK の初期化なしに実行できます。[Python Console](manual/python.md) と [WATCAD AI](manual/ai.md) では利用可能な操作を明示的に登録し、保存されたコードはファイルを開いただけでは実行しません。

### ワークベンチと保存の単位

1 つのタブに部品と解析を開いているときも、それぞれ独立した文書 ID、保存先、変更状態を持ちます。タブは作業中の文書名を表示し、関連文書の未保存状態も区別します。ワークベンチを切り替えるとツリー、選択状態、表示モードを復元します。部品側で新たに面を選んだ場合はその選択を Simulation の Setup に渡します。

[Save Management](manual/files.md) では部品・組立・解析の参照をたどり、文書 ID とパスで同じ参照先をまとめます。`SavePlan` が必要な保存と保存先の競合を判定し、保存の実行時に一時ファイルを用意します。依存先から順に反映し、失敗時は書き込み済みのファイルを復旧します。通常の Save では部品と解析を一緒に保存し、管理画面では部品だけを選べます。保存による暗黙の解析や組立の Update は行いません。

## Simulation の文書と計算

### 一つの部品で条件を比較する

1. 解析したい Part を開き、`Start > Simulation` を選びます。部品と視点を保ったまま、`Insert > Static Analysis` で `Static Analysis.1` を作ります。
2. 材料、拘束、荷重、メッシュを設定し、`Compute` で計算します。変位、ミーゼス応力、応力成分や支持部の反力を表示できます。
3. ケースを複製して `Static Analysis.2` を作り、材料だけを変更します。元の Part の質量計測や外観を保ったまま、`Compare` で 2 条件の結果を見比べます。

1 つの `.watSim` は 1 つの部品を参照します。各解析ケース（Study）は条件と結果を個別に持ちます。複数のケースで同じ面を使うときは、文書内で共有する `Face Groups` を使います。

```text
Bracket.watSim
├─ Reference Model
│  └─ Bracket.watPart
│     └─ PartBody
├─ Face Groups
│  └─ Supports
├─ Mesh.1
│  ├─ Global Specification
│  ├─ Local Specifications
│  │  └─ Hole Distribution.1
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
| Generated Mesh | 節点・要素・境界の対応を生成条件と形状に基づくキーで共有する |
| Analysis Specification | ケースごとにメッシュの ID、材料、荷重、拘束を持つ。ケース複製時はメッシュ設定を共有する |
| Analysis Result | ケース単位の最終成功結果と使用条件を保持し、現在の条件と比較する |
| Quality Report | 生成時の品質統計と要素別の値を保持。Python では配列を含まない要約を取得できる |

新規の `.watSim` と解析条件 JSON は形式 2 です。形式 1 は読み込み時に直辺の 2 次要素として扱います。従来のケースは個別に編集できるようケースごとに設定を作り、同条件なら生成済みメッシュを再利用します。新形式を書き出すのは保存時です。

### 線形静解析で扱う条件

| 項目 | 仕様 |
|---|---|
| 形状 | PartBody 内の確定した最終ソリッドをすべて含める。ブーリアン演算に取り込んだ工具は再加算せず、独立した追加 Body は対象外 |
| 物性 | 等方性・線形弾性、微小変形。Part の材料を継承し、Study ごとに変更可能。材料未設定時の計測用仮密度だけでは解析を開始しない |
| 座標と単位 | グローバル XYZ。画面の mm、GPa、MPa などは計算時に SI 単位へ変換し、結果の表示時に単位を明記 |
| 拘束 | 選択面の完全固定、または XYZ の指定成分だけに変位を設定。未指定成分は自由 |
| 荷重 | 分布力は複数の選択面全体への合計値を N で指定し、面積に応じて配分。圧力は面法線に沿い、重力は密度と加速度から計算 |
| 離れた立体 | すべてを解析対象に含め、立体ごとに剛体移動・回転の自由度を検査。支持が足りないときは拘束不足を報告 |

### CAD の面から有限要素へ

解析用メッシュは画面の拡大率や表示設定に依存せずに生成します。検証では片持ち梁に加えて、4 穴プレートの内周面で CAD 面と荷重の対応を確かめます。

1. **面を記録する。** 固定面や荷重面は PartBody と加工履歴に基づく永続参照で保存します。編集で面が分割され、対応を一意に特定できなくなったら再選択を求めます。
2. **メッシュを生成する。** SMLib で元の面との対応を保った表面三角形を生成します。[Gmsh の離散形状 API](https://gmsh.info/doc/texinfo/gmsh.html#x2) で閉じた領域を四面体に分割し、外表面と CAD 面の対応、要素の向き、品質、体積誤差を検査します。
3. **境界の精度を調べる。** [メッシュ設定](manual/sim-mesh.md) に従い、TET10 では Gmsh が生成した四面体の共有辺に中間節点を追加します。scikit-fem と VTK が使う順序に合わせ、曲辺では境界の中間節点を SMLib の面や辺に投影します。要素の反転を検査し、CAD 面との偏差をサンプル点で評価します。
4. **変位と応力を求める。** [scikit-fem](https://scikit-fem.readthedocs.io/en/latest/api.html) の `ElementTetP1` または `ElementTetP2` で変位を補間します。曲辺の TET10 では形状にも 2 次補間を使い、剛性と荷重を積分します。SciPy で連立方程式を解き、反力や応力を計算します。
5. **結果を確認する。** PyVista / VTK で変形前後の形と分布を表示し、変形倍率、凡例、単位を併記します。外力と反力の釣り合いも確認します。

### モデルの変更と再計算

計算開始時に、確定済みの部品を一時ファイルに複製します。未保存の編集も含めて別プロセスで計算し、GUI には進捗を表示します。複数ケースを選ぶと順番に処理します。計算中の編集を制限し、`Stop` で中断できます。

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

| 段階 | 目標 | 利用するデータ |
|---|---|---|
| 1 | 材料設定と質量・慣性計測 | Part 全体で共有する材料名、密度、ヤング率、ポアソン比 |
| 2・現在 | Part 静解析、梁の検証、Simulation ワークベンチ、`.watSim`、Python API・CUI | 形状、面参照、メッシュ、境界条件、結果 |
| 3 | Product 静解析 | 各配置の形状と材料、部品間の結合・接触 |
| 4 | 定常・非定常熱伝導、熱応力 | 熱伝導率、比熱、線膨張係数を追加し、温度場を構造解析に渡す |
| 5 | [固有値解析](https://scikit-fem.readthedocs.io/en/latest/listofexamples.html)、振動モードの表示 | 剛性行列、質量行列、固有振動数、固有モード |
| 6 | 周波数応答・過渡応答 | 減衰、加振条件、周波数別の振幅・位相、時刻歴 |
| 7 | 1D CAE | [OMPython](https://openmodelica.org/doc/OpenModelicaUsersGuide/latest/ompython.html) 経由で OpenModelica と連携。3D メッシュは任意 |
| 8 | 熱流体解析 | [OpenFOAM のケース](https://doc.cfd.direct/openfoam/user-guide-v13/case-file-structure) と計算結果を関連付ける |
| 9 | SPDM | 設計・解析の版、計算手順、比較結果をプロジェクト単位で管理 |

現在は [Apple Silicon 搭載 Mac でのビルド手順](../README.md#初回ビルド) を使います。将来は `pip install watcad` で GUI と CUI を導入できる配布を目指します。画面のない環境向けには、GUI 依存を省く構成も用意します。

最初に Python 3.12 と macOS arm64 用の wheel を作り、ソースツリーのない環境でネイティブライブラリの読み込み、文書の復元、GUI 起動、数値検証を試します。Gmsh は当初は任意導入とし、[採用するビルドのライセンスと配布条件](https://gmsh.info/doc/texinfo/gmsh.html#Copyright-and-credits) を確認してから同梱を判断します。Windows と Linux へは同じ検証を通した構成から展開します。
