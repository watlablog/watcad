[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →

# WATCAD の構想

## なぜ、シミュレーションを軸とするソフトウェアの名前に「CAD」を選んだのか

形状を作る CAD（Computer-Aided Design）と、数値解析で性能を評価する CAE（Computer-Aided Engineering）は、別々のツールとして語られることがあります。

設計者が形を決めるとき、どんな問いに答えているでしょうか。

- 必要な強度を確保するには、どれだけの厚さが必要か。
- 剛性を保ちながら、どこまで軽くできるか。
- 部品の配置や支え方を変えると、製品全体の性能はどう変わるか。

こうした問いに答えるために、シミュレーションで複数の案を試し、結果を比べて形状や材料、構造を選ぶ。この判断を支えるシミュレーションも、設計の一部です。

WATCAD が着目したのは、次の二つの言葉に共通する **Design** です。

- Computer-Aided **Design**（コンピューター支援設計）
- Simulation-Driven **Design**（シミュレーション駆動設計）

**WATCAD は、シミュレーションを設計の中心に据えることで、CAD という言葉そのものを再定義することを目指しています。**

> [!NOTE]
> **WATCAD の名前に込めた意味**
>
> <picture>
>   <source media="(prefers-color-scheme: dark)" srcset="brand/watcad-name-dark.svg">
>   <img src="brand/watcad-name.svg" alt="WATCAD aims to integrate Verification &amp; Validation, AI, and Traceability into Computer-Aided Design.">
> </picture>
>
> - **W** — Verification & Validation（検証と妥当性確認）<br>2 つの V を組み合わせて W に見立てました。計算が正しいか、モデルが実際の現象を適切に表しているか。両方の確認を重視します。
> - **A** — Artificial Intelligence（人工知能）<br>AI が設計者の発想や作図、解析、技術的な判断を支える環境を目指します。
> - **T** — Traceability（追跡可能性）<br>要求仕様から形状、解析条件、計算結果、設計判断までの経緯をたどれるようにします。
> - **CAD** — Computer-Aided Design（コンピューター支援設計）
>
> <picture>
>   <source media="(prefers-color-scheme: dark)" srcset="brand/wat-aside-dark.svg">
>   <img src="brand/wat-aside.svg" alt="By the way, wat loves Alcohol and Travel.">
> </picture>

## 設計とシミュレーションの関係

構想段階で製品の性能を見積もり、組立や部品の仕様を決める。部品や組立を評価したら、その結果を構想に戻し、製品全体の性能をもう一度確かめる。WATCAD が目指す設計の流れを V 字図に示します。

[![設計と評価の V 字図。中央の Simulation を通じて、構想・組立・部品の各段階で仕様を確かめ、評価結果を設計に戻す。部品の線形静解析は実装済みで、1D 解析と組立の静解析は計画中。](assets/diagrams/simulation-driven-design.svg)](assets/diagrams/simulation-driven-design.svg)

V 字の左側では、製品に求める性能から組立や部品の仕様を決めます。右側では、各段階でその仕様を満たすか確かめます。**必要な段階から始められる**のがこの構想の特徴です。現在も部品単体の解析は、組立やプロジェクトを作らずに始められます。

- **構想設計での 1D 解析（計画中）**　3D 形状を作る前にシステムの挙動を見積もり、組立や部品に求める質量や剛性の目標を決めます。
- **組立の運動学（開発版）**　ジョイントと駆動条件を設定して部品の動きを再生し、位置・速度・加速度を確かめます。
- **組立の静解析（計画中）**　部品の配置と接触を考慮し、取付方法によって荷重の伝わり方や組立全体の変形がどう変わるかを調べます。
- **部品解析（実装済み）**　PartBody の線形静解析で変位や応力を求め、寸法や材料を選びます。

図の上の矢印は、評価結果を構想設計に戻す流れです。例えば、設計者が 3D モデルで測った質量と、解析で求めた剛性を 1D モデルに反映し、製品全体の性能を再評価できるようにする計画です。

- [設計と評価の V 字図を拡大する（16:9 SVG）](assets/diagrams/simulation-driven-design.svg)

## Simulation を支える技術

[![左の Part Design と右の Assembly Design から中央の Simulation にモデルを渡す構成。部品の線形静解析は実装済み。組立の静解析、1D、熱・振動、熱流体解析は計画中。](assets/diagrams/architecture.svg)](assets/diagrams/architecture.svg)

**部品も組立も、同じ Simulation で解析条件を設定し、結果を比較できるようにする**のが目標です。図の左右に解析対象となるモデルを、下段に解析の種類を示しています。

- **Part Design（左・実装済み）**　`.watPart` の PartBody を対象に、部品単体の変位や応力を求められます。
- **Assembly Design（右）**　図の組立解析は静解析の計画を示します。開発版では先に [剛体の運動学](manual/kinematics.md) に対応し、`.watProduct` の確定配置を初期姿勢として計算します。機構や時刻ごとの結果は `.watSim` に保存できます。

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

現在の解析対象は **1 部品の PartBody** です。そこに含まれる立体について線形静解析を行います。上の解析例は **Help > Samples > Simulation > Cantilever Bending** で開けます。

## 設計理由を CAD に紐づける

設計の成果には、完成した形状と、そこに至るまでの判断があります。

例えば、片持ち梁の高さを 10 mm から 20 mm に変える案を採用するか、考えてみましょう。チュートリアルでは、100 N の荷重で自由端中央のたわみを 0.5 mm 以下に抑えるという仮の条件を置きます。高さ 10 mm では約 0.776 mm だったたわみが、高さ 20 mm では約 0.098 mm に減ります。一方、質量は 2 倍になります。

同梱のレポートには、高さ 10 mm の案を見送った理由と、20 mm に変更する案が書かれています。別名保存したモデルで再解析し、質量の増加を許容できるかどうかも含めて、採否の理由を自分の言葉で記録します。

WATCAD では、要求仕様や計算の前提、比較に使ったコード、採用した案と見送った案の理由を、検討したモデルと一緒に残せます。数年後に自分で見直すときも、別の設計者が仕事を引き継ぐときも、当時の判断をたどり、同じ計算手順で新しい仕様を検討できます。

```mermaid
flowchart LR
    A["要求仕様"] --> B["部品の寸法・材料"]
    B --> C["Simulation<br/>変位・応力"]
    C --> D["Python Scripts<br/>理論値や目標と比較"]
    D --> E["Markdown<br/>採否とその根拠"]
    E -->|設計の見直し| B
    E -->|共有| F["HTML"]
```

この図は部品の静解析を使う例です。**Python Scripts** と **Markdown Documents** は、解析の前でも、組立だけを検討するときでも使えます。

| 記録する文書 | Python で確かめること | Markdown に残す設計理由の例 |
|---|---|---|
| 部品 `.watPart` | 体積と密度から質量を求める | 軽量化のためにどの部分を薄くしたか |
| 組立 `.watProduct` | 構成部品の質量と配置から重心を調べる | なぜこの配置を選んだか |
| 解析 `.watSim` | 変位を理論値や許容値と比べる | 剛性と質量のどちらを優先したか |

変更後は **Global Update** で再計算する項目を選び、Python コードを確認して実行します。参照した値や図を更新したら、文章で書いた結論も読み直します。配布済みの HTML は書き出した時点の記録として残ります。

- [片持ち梁で設計の流れを学ぶ](tutorials/README.md#片持ち梁で設計の流れを学ぶ)
- [梁の高さを 2 倍にして再計算し、採用理由をレポートに残す](tutorials/cantilever-report.md#梁の高さを-2-倍にする)
- [計算コードと技術レポートの保存先](file-structure.md#計算コードを一緒に渡す)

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
| 組立の静解析 | 組立の配置と部品間の結合・接触を考慮して、取付方法や部品構成を比較する |
| 熱・振動解析 | 温度変化による変形や振動の伝わり方を調べる |
| 1D CAE・熱流体解析 | OpenModelica で機器全体の挙動を、OpenFOAM で流れや温度分布を調べる |
| 設計・解析の履歴管理（SPDM） | 必要なときにプロジェクトを作り、設計のどの版をどの条件で解析し、なぜ採用したかをたどれるようにする |

- [技術構成と解析機能の開発計画](architecture.md)

---

[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →
