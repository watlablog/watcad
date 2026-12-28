[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →

# WATCAD の構想

WATCAD は、**Simulation を軸に、構想設計・組立設計・部品設計をつなぐ**ことを目指しています。形を決める前に性能を見積もり、部品や組立を評価し、その結果をもとに製品全体の仕様を見直します。

[![設計と評価の V 字図。中央の Simulation を通じて、構想・組立・部品の各段階で仕様を確かめ、評価結果を設計に戻す。部品の線形静解析は実装済みで、1D と組立の解析は計画中。](assets/diagrams/simulation-driven-design.svg)](assets/diagrams/simulation-driven-design.svg)

V 字の左側では、製品に求める性能から組立や部品の仕様を決めます。右側では、各段階でその仕様を満たすか確かめます。**必要な段階から始められる**のがこの構想の特徴です。現在も部品単体の解析は、組立やプロジェクトを作らずに始められます。

- **構想設計での 1D 解析（計画中）**　3D 形状を作る前にシステムの挙動を見積もり、組立や部品に求める質量や剛性の目標を決めます。
- **組立解析（計画中）**　部品の配置と接触を考慮し、取付方法によって荷重の伝わり方や組立全体の変形がどう変わるかを調べます。
- **部品解析（実装済み）**　PartBody の線形静解析で変位や応力を求め、寸法や材料を選びます。

図の上の矢印は、評価結果を構想設計に戻す流れです。例えば、設計者が 3D モデルで測った質量と、解析で求めた剛性を 1D モデルに反映し、製品全体の性能を再評価できるようにする計画です。

- [設計と評価の V 字図を拡大する（16:9 SVG）](assets/diagrams/simulation-driven-design.svg)

## Simulation を支える技術

[![左の Part Design と右の Assembly Design から中央の Simulation にモデルを渡す構成。部品の線形静解析は実装済み。組立の静解析、1D、熱・振動、熱流体解析は計画中。](assets/diagrams/architecture.svg)](assets/diagrams/architecture.svg)

**部品も組立も、同じ Simulation で解析条件を設定し、結果を比較できるようにする**のが目標です。図の左右に解析対象となるモデルを、下段に解析の種類を示しています。

- **Part Design（左・実装済み）**　`.watPart` の PartBody を対象に、部品単体の変位や応力を求められます。
- **Assembly Design（右・組立解析は計画中）**　`.watProduct` から各部品の配置を、参照先の部品から形状と材料を読み込み、結合や接触を考慮して組立全体を解析する計画です。

現在の部品解析では、Gmsh で四面体メッシュを生成し、scikit-fem と SciPy で変位を求めます。条件と結果は `.watSim` に保存します。計画中の 1D 解析は、3D モデルを作る前から始められるようにします。

- [技術構成図を拡大する（16:9 SVG）](assets/diagrams/architecture.svg)
- [操作から形状生成・組立・解析までの処理を追う](architecture.md#操作画面と計算処理)
- [CAD の面から有限要素を作り、応力を求める仕組み](architecture.md#cad-の面から有限要素へ)

## 今できること

画面上部の **Start** から、作業に合わせて 3 つのワークベンチを切り替えます。

| Part Design | Assembly Design | Simulation |
|:---:|:---:|:---:|
| <img src="../src/watcad/assets/samples/fan/Impeller.png" width="260" alt="傾いた羽根を7枚並べた羽根車"> | <img src="../src/watcad/assets/samples/fan/Cooling%20Fan%20Unit.png" width="260" alt="羽根車を組み込んだ冷却ファン"> | <img src="../src/watcad/assets/samples/basics/Cantilever%20Bending.png" width="260" alt="片持ち梁の曲げ解析による変位分布"> |
| 部品を設計する | 部品を組み立てる | 変形や応力を調べる |

- **部品設計**　羽根を 1 枚作り、**Circular Pattern** で円周上に並べます。元の羽根の厚さを変えると、残りの羽根にも反映されます。
- **組立**　軸と穴の中心をそろえ、羽根車だけが回るように部品同士の位置関係を決めます。部品を編集したら **Update** で組立に反映します。
- **解析**　部品を開いたまま、支持する面と荷重を指定します。同じ視点で条件の異なる 2 ケースを比べ、寸法や材料の見直しに使えます。

現在の解析対象は **1 部品の PartBody** です。そこに含まれる立体について線形静解析を行います。上の解析例は **Help > Samples > Analysis > Cantilever Bending** で開けます。

## 画面操作とコードを使い分ける

画面上で作図した部品も、**Python Console** で作った部品も、ツリーから寸法を編集できます。解析条件を少しずつ変えて比較する作業には、Python API やコマンドラインも使えます。

**WATCAD AI** は、文章で部品の作成や編集を依頼できる試験機能です。提案された形状は 3D プレビューで確認し、**Apply** で確定します。

個人の ChatGPT Pro で試すときは、初回送信前にクレジット利用と週間上限を確認してください。**Model** では開いている全タブの部品名や加工の要約も送ります。送信前に **Review** で内容を確認してください。

- [Python Console で 4 穴プレートを作る](manual/python.md)
- [Python API・コマンドラインで解析する](manual/simulation.md)
- [WATCAD AI の利用設定と送信内容](manual/ai.md)

## 将来の構想

| 分野 | できるようにしたいこと |
|---|---|
| 図面と材料 | 3D モデルから図面を作り、複数の部品で材料の物性値や出典を共有する |
| 組立解析 | 組立の配置と部品間の結合・接触を考慮して、取付方法や部品構成を比較する |
| 熱・振動解析 | 温度変化による変形や振動の伝わり方を調べる |
| 1D CAE・熱流体解析 | OpenModelica で機器全体の挙動を、OpenFOAM で流れや温度分布を調べる |
| 設計・解析の履歴管理（SPDM） | 必要なときにプロジェクトを作り、設計のどの版をどの条件で解析し、なぜ採用したかをたどれるようにする |

- [技術構成と解析機能の開発計画](architecture.md)

---

[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →
