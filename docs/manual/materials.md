[← 計測と結果の保存](measure.md) · [操作マニュアル](../README.md) · [ファイルの操作 →](files.md)

# 材料を設定して質量を比べる

<img src="../assets/icons/apply-material.png" width="32" alt="Apply Material"> **Apply Material** で 1 つの Part に 1 種類の材料を割り当てます。PartBody とすべての追加 Body がこの材料を使います。材料を変更しても、形状や[色・透明度](appearance.md)は変わりません。

## 4 穴プレートで試す

1. **Help > Samples > Four-Hole Plate** で標準プレートを開きます。
2. 画面下部の 3 枚の板を重ねたアイコン、または **Tools > Apply Material** を押します。ツリー最上段の部品名を右クリックしても開けます。
3. **Metals** で **SS400** を選び、密度が 7,850 kg/m³ であることを確認して **OK** を押します。

<img src="../assets/screenshots/apply-material.png" width="560" alt="Apply Material で SS400 を選択。右側の欄で材料名、密度、ヤング率、ポアソン比を編集できる">

4. 3D 画面の空白をクリックしてから、画面下部の <img src="../assets/icons/measure-inertia.png" width="24" alt="分銅"> [Measure Inertia](measure.md#measure-inertia) を押します。**Mass** は約 **0.462122 kg** です。
5. **Keep Measure** にチェックを入れ、**OK** を押します。ツリーの **Measures** に計測が残ります。

<img src="../assets/screenshots/material-inertia.png" width="480" alt="SS400 の 4 穴プレート。Measure Inertia で質量、密度、重心、慣性を確認し Keep Measure を選択した状態">

6. ツリーの **Material: SS400** をダブルクリックして **A5052** を選び、**OK** を押します。保存した計測の質量が約 **0.157769 kg** に更新されます。 **Undo** で材料と計測が一緒に元に戻ります。

<img src="../assets/screenshots/material-tree.png" width="300" alt="SS400 適用時のツリー。PartBody の下に材料名と、Measures の下に保存した質量が並ぶ">

このプレートの体積は約 58,869.027 mm³、重心は (50, 30, 5) mm です。質量は体積に密度を掛け、mm³ から m³ に換算して求めます。形状が同じなら質量と慣性は密度に比例します。

| 設定 | 密度 (kg/m³) | 質量 (g) |
|---|---:|---:|
| 材料未設定の仮密度 | 1,000 | 58.869 |
| SS400 | 7,850 | 462.122 |
| SUS304 | 7,930 | 466.831 |
| A5052 | 2,680 | 157.769 |

## 物性値を変更する

材料の行を右クリックし、**Properties** または **Change Material** を選びます。値を編集すると **Modified** が付きます。**Reset to Preset** は選択中の材料を内蔵の初期値に戻し、**Cancel** は今回の編集を取り消します。

| 欄 | 内容 |
|---|---|
| Name | Part に表示する材料名。日本語も使えます |
| Density (kg/m³) | 密度。正の値を指定します。質量と慣性に反映されます |
| Young's Modulus (GPa) | ヤング率。正の値を指定します |
| Poisson's Ratio | ポアソン比。−1 より大きく 0.5 より小さい値を指定します |

ヤング率とポアソン比は [Simulation の静解析](simulation-workbench.md) で使います。この 2 項目を変えても質量と慣性は変わりません。解析ケースごとに別の材料を選ぶと、Part に設定した材料を保ったまま、変形の違いを比較できます。

- **保存する**　[File > Save](files.md) で適用中の物性値と元のプリセットの出典が `.watPart` に残ります。編集の対象はこの Part だけです。別の Part に [Body をコピー](body-copy.md)すると、コピー先の材料が使われます。
- **材料を外す**　材料の行を右クリックして **Remove Material** を選択します。通常の計測は仮密度に戻ります。参照を固定した計測は固定時の値を維持します。
- **密度だけ試す**　Measure Inertia の **Density** で試算し、**Copy Results** で数値を取り出せます。**Reset** で元の密度に戻ります。試算中に **Keep Measure** を選ぶと、Part の密度で再計算した値を確認してから保存できます。

## 内蔵材料と出典

常温付近で使う代表値です。規格上の保証値や特定の製品の検査値とは区別してください。温度や調質、製品の仕様に合わせて実際に使用する値を確認し、必要に応じて編集してください。

| プリセット | 密度 (kg/m³) | ヤング率 (GPa) | ポアソン比 | 採用した資料 |
|---|---:|---:|---:|---|
| SS400 | 7,850 | 205 | 0.30 | [JFE スチール「4-1. 構造材の定数」](https://www.jfe-steel.co.jp/products/building/assets/pdf/binran/binran_chapter04.pdf#page=2) の鋼材共通の設計値 |
| SUS304 | 7,930 | 193 | 0.30 | ステンレス協会の[密度](https://www.jssa.gr.jp/contents/about_stainless/key_properties/comparison/)と[弾性係数・ポアソン比](https://www.jssa.gr.jp/contents/faq-article/q7/)。ポアソン比は概数 |
| A5052 | 2,680 | 68 | 0.33 | [カブク「A5052 の物理的性質」](https://www.kabuku.io/guide/metal/aluminum/a5052/) |

## Python API で操作する

次の例は WATCAD を導入した環境の Python で実行します。メモリ上に標準プレートを作成し、材料を変えたときの質量を計算します。GUI の起動は不要です。

```python
from dataclasses import replace
from watcad import materials
from watcad.document import History, evaluate, sample_document

part = sample_document()
history = History(part, evaluate(part))

for material in materials.presets():
    materials.set_material(history, material)
    values = materials.mass_properties(history)
    print(material.name, round(values["mass"] * 1000, 3), "g")

aluminum = materials.preset("A5052")
trial = replace(aluminum, name="試験材", density=2700)
materials.set_material(history, trial)
print(history.document.material)
print(materials.mass_properties(history, body_id=0)["mass"], "kg")

materials.set_material(history, None)  # 材料を解除
history.undo()                         # 試験材に戻す
```

既存の部品を使う場合は冒頭の `part` と `history` の作成を次のように置き換えます。上記の変更はメモリ上にとどまり、元ファイルは書き換わりません。

```python
from pathlib import Path
from watcad.partfile import load_history

history, view = load_history(Path("Plate.watPart").resolve())
```

WATCAD 内の [Python Console](python.md) では登録済みの関数を使います。材料を GUI で設定した後、`measure_inertia()` で現在の質量を確認し、`measure_inertia(keep=True)` で連動する計測を残せます。

[← 計測と結果の保存](measure.md) · [操作マニュアル](../README.md) · [ファイルの操作 →](files.md)
