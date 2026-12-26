[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →

# WATCAD の構想

冷却ファンの羽根を厚くしても、フレームに収まるでしょうか。同じ力を加えたとき、たわみはどれくらい変わるでしょうか。

WATCAD では、**設計した部品をそのまま組立にも解析にも使えます。** 部品 1 つから始めて、組み付けた様子や解析結果を見ながら寸法や材料を見直せる環境を目指しています。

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
| 組立・熱・振動解析 | 部品間の接触を考慮し、温度変化による変形や振動の伝わり方を調べる |
| 1D CAE・熱流体解析 | OpenModelica で機器全体の挙動を、OpenFOAM で流れや温度分布を調べる |
| 設計・解析の履歴管理（SPDM） | 必要なときにプロジェクトを作り、設計のどの版をどの条件で解析し、なぜ採用したかをたどれるようにする |

- [技術構成と解析機能の開発計画](architecture.md)

---

[WATCAD トップ](../README.md)　｜　[ファイル構成](file-structure.md) →
