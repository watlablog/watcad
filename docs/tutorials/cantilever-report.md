[WATCAD の導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [Markdown の操作](../manual/reports.md)

# MD01　片持ち梁の設計判断を Markdown に残す

[S01](analysis-cantilever.md) で梁を解析し、[PY01](python-cantilever.md) で 2 ケースの変位を比較しました。その結果を使い、**100 N で先端のたわみを 0.5 mm 以下に抑えたいとき、高さ 10 mm の梁を採用できるか**を検討します。0.5 mm はこの練習で置く仮の条件です。

解析の図と Python の表・グラフを参照して、計算の根拠と判断を 1 つの文書にまとめます。最後に別名保存した梁の高さを変更し、どの値が更新され、どの文章を自分で見直す必要があるか確かめます。

| 段階 | Help → Samples から開くもの |
|---|---|
| ここから作る | **Python Scripts → Beam Deflection Comparison** |
| [高さ 10 mm の完成例を開く](#完成例を開く) | **Markdown → Cantilever Beam Report** |
| 高さ 20 mm の変更案 | 自分の作業フォルダに `TallReport.watSim` を作る |

[本文と数式](#空のレポートから自分で試す) · [解析図](#解析の図を-2-枚作る) · [参照の登録](#図と数値を本文に結び付ける) · [文例全文](#完成例と同じレポートに仕上げる) · [HTML](#html-に書き出す) · [設計変更](#梁の高さを-2-倍にする)

## Python の結果がある解析を開く

1. [WATCAD を起動](../../README.md#初回ビルド)します。後半の高さ変更と再計算まで進める場合は、起動前に [静解析の追加パッケージ](../../README.md#静解析を試す任意) も導入しておきます。
2. 白紙の画面で **Help → Samples → Python Scripts → Beam Deflection Comparison** をクリックします。自分で PY01 を終えた方は **File → Open…** で保存した `Beam Deflection Comparison.watSim` を開きます。
3. Simulation ツリーで **Python Scripts → Beam Deflection Comparison → Python Output** をダブルクリックします。**Output** の上段にたわみ曲線、下段の **Values** に 6 行の数値があることを確かめます。
4. **Environment Mismatch** が出たら、[コードと環境を確認して再実行](python-cantilever.md#同じグラフを作り直す)します。**Return to Document** で Simulation に戻ります。
5. サンプルから始めた場合は **File → Save**、PY01 のファイルを残す場合は **File → Save As…** を選びます。新しいフォルダに部品を `Beam Report.watPart`、解析を `Cantilever Beam Report.watSim` として保存します。

## 空のレポートから自分で試す

1. **Simulation** で **Insert → Markdown Document** を選びます。
2. **Name** に `Cantilever Beam Report` と入力し、**Location** で解析文書の最上段を選びます。
3. **OK** を押します。ツリーに **Markdown Documents** フォルダと文書ができ、レポートのタブが開きます。
4. ツールバーの表示モードを **Split** にし、左側に次の内容を貼り付けます。

```markdown
# 片持ち梁の静解析

**検討項目**　高さ 10 mm の梁は、100 N の荷重でたわみの条件を満たすか。

## 梁理論による見積り

梁の長さを $L$、幅を $b$、高さを $h$、ヤング率を $E$ とする。

$$
I = \frac{bh^3}{12}, \qquad u_z(L)=\frac{F_z L^3}{3 E I}
$$
```

5. 右側で見出しの大きさ、太字の「検討項目」、分数と添字を確認します。`$…$` は文中の数式、前後に独立した行で置く `$$` は別行の数式です。WATCAD に同梱した MathJax が式を描きます。
6. **Apply** で文書に反映し、**Return to Document** を押します。レポートのタブは開いたままで進めます。

## 解析の図を 2 枚作る

**Capture View** は表示中の構図と描画設定を覚えます。後で梁の高さを変えたときに、同じ視点から図を作り直せます。ここでは 2 枚とも 100 N のケースを使います。

### 1　固定と荷重を示す

1. `Beam · 100 N` をダブルクリックし、右上で **Setup** を選びます。
2. 梁の両端が見える向きに回し、左端の固定記号と右端の下向きの矢印が重ならないようにします。高さを変えても全体が収まるように上下に余白を残します。
3. **View → Capture View** を開き、**View** が **Setup** であることを確認します。
4. **Name** に `boundary_conditions` と入力します。**Resolution** は **2×**、**Background** は **White**、**Coordinate System** はオフにします。
5. **Show Setup** と **Labels** をオンにし、**Area** は **Full View**、**Insert into** は **Tree Only** にして **OK** を押します。
6. ツリーの **Capture Views** に `boundary_conditions` ができたことを確かめます。

<a href="../assets/tutorials/cantilever-report/capture.png"><img alt="固定条件と力の向きを Capture View で保存する設定" width="430" src="../assets/tutorials/cantilever-report/capture.png"></a>

### 2　Z 方向の変位分布を示す

1. 同じケースで右上の **Results** を押し、表示量を **Uz [mm]** にします。
2. **Deformation scale** で **Auto** を押し、**Show Undeformed Shape** と **Mesh** をオフにします。変形を強調する倍率は、実際の変位量には影響しません。
3. **View → Capture View** をもう一度開きます。**View** が **Results · Uz [mm]** であることを確かめ、**Name** に `displacement_z` と入力します。
4. 先ほどと同じ解像度・背景・範囲にし、**Color Bar** をオン、**Mesh**、**Show Setup**、**Labels** をオフにします。
5. **Insert into** を **Tree Only** にして **OK** を押します。**Capture Views** に 2 枚の図が並びます。

## 図と数値を本文に結び付ける

文書側で付ける別名を **Alias** と呼びます。下の 3 件を一度登録すれば、同じ別名を何度でも本文に書けます。ここでは空行に試しに挿入し、その後で全体を整えます。

### 1　キャプチャを 2 件登録する

1. `Cantilever Beam Report` のタブに戻り、**Split** の左側で本文の末尾に空行を作ります。
2. **References…** を押します。**Binding** は **New reference** のまま、**Source** で **Capture · boundary_conditions** を選びます。
3. **Alias** を `boundary_conditions` に書き換えます。**Output** が **Image** であることを確認して **Insert** を押します。左側に `{{ captures["boundary_conditions"] }}`、右側に固定端と荷重端の図が現れます。
4. さらに空行を作って **References…** を押します。**New reference** で **Source** に **Capture · displacement_z** を選び、**Alias** を `displacement_z` にして **Insert** を押します。右側に変位分布が現れます。

### 2　Python の値とグラフを登録する

1. 次の空行で **References…** を開きます。**New reference** で **Source** を **Python · Beam Deflection Comparison** にします。
2. **Alias** に `beam` と入力します。**この文書の** `beam` はスクリプトの出力を指します。PY01 で PartBody に付けた別名は Python のコード内で使います。
3. **Output** で **Value · Beam · 100 N / FEM tip Uz** の行を選び、**Number format** に `.6f unit` と入力します。
4. **Insert** を押します。右側に `-0.775671 mm` と表示されます。`.6f` が小数点以下の桁数、`unit` が単位の指定です。

<a href="../assets/tutorials/cantilever-report/references.png"><img alt="レポートの References でスクリプトに beam という別名を付け、先端の変位を選ぶ" width="550" src="../assets/tutorials/cantilever-report/references.png"></a>

5. 新しい空行で **References…** を押し、今度は **Binding** から登録済みの `beam` を選びます。
6. **Output** の **Figure · deflection** を選んで **Insert** を押します。右側に PY01 のグラフが現れたら **Apply** を押します。

同じ値は、本文中で `{{ beam.values.fem_100N:.6f }}` と書けば単位なしで挿入できます。比較表では列見出しに単位をまとめます。

## 完成例と同じレポートに仕上げる

1. **Split** の左側で、これまでの本文全体を次の文例に置き換えます。同じ文書で編集を続けるので、登録した 3 件の参照先はそのまま使えます。
2. 右側で、図 1 が固定と荷重、図 2 が変位分布、図 3 がたわみ曲線になったかを確かめます。`width` は図の幅、`align` は配置、`caption` は図の説明です。

```markdown
# 片持ち梁の静解析

**検討項目**　高さ 10 mm の梁は、100 N の荷重でたわみの条件を満たすか。

この例では、100 N を加えたときの自由端中央のたわみの大きさ
$|u_z(L)|$ が 0.5 mm 以下であることを仮の設計条件とする。
50 N のケースは、荷重とたわみの比例関係を確かめるために用いる。

## 解析モデルと境界条件

左端面を完全固定し、右端面に負の Z 方向の分布力を加えた。
初期モデルは長さ 200 mm、幅 20 mm、高さ 10 mm の SS400 製の角棒である。
比較する 2 ケースの初期荷重は 100 N と 50 N とした。

{{ captures["boundary_conditions"] }}{width=88% align=center alt="固定端と荷重端" caption="図 1　固定条件と分布力の向き（ケース A）"}

## 梁理論による見積り

梁の長さを $L$、幅を $b$、高さを $h$、ヤング率を $E$ とする。
断面二次モーメント $I$ と自由端の変位 $u_z(L)$ は次式で求める。
荷重成分 $F_z$ は負で、下向きのたわみも負となる。

$$
I = \frac{bh^3}{12}, \qquad u_z(L)=\frac{F_z L^3}{3 E I}
$$

## 有限要素法との比較

{{ captures["displacement_z"] }}{width=90% align=center alt="変位の Z 成分" caption="図 2　Z 方向変位の分布（ケース A）"}

自由端の中央で変位の Z 成分を比較した。差は理論値に対する相対誤差の絶対値である。

| ケース（初期荷重） | 梁理論 [mm] | FEM [mm] | 差 [%] |
|:---|---:|---:|---:|
| A（100 N） | {{ beam.values.theory_100N:.6f }} | {{ beam.values.fem_100N:.6f }} | {{ beam.values.error_100N:.3f }} |
| B（50 N） | {{ beam.values.theory_50N:.6f }} | {{ beam.values.fem_50N:.6f }} | {{ beam.values.error_50N:.3f }} |

## たわみ分布と考察

{{ beam.figures["deflection"] }}{width=95% align=center alt="たわみ曲線" caption="図 3　中心線上 101 点の比較。実線は梁理論、記号は 5 点ごとの FEM 値。"}

線形静解析では、ほかの条件を保って荷重を半分にすると変位も半分になる。
初期モデルでは両ケースとも理論値と FEM 値の差が 1% 未満だった。

## 設計判断と次の案

**高さ 10 mm は不採用。** 100 N でのたわみの大きさは FEM で約 0.776 mm となり、
仮の上限 0.5 mm を超えた。50 N では上限を下回るが、必要な荷重は 100 N である。

長さ・幅・材料を保ち、高さを 20 mm にする案を次に検討する。
断面二次モーメントは 8 倍となり、梁理論ではたわみの大きさが 1/8 になる。
質量も 2 倍になるため、再解析でたわみを確認し、質量の増加も考慮して採否を決める。
```

[![Split の左側の参照式と右側に表示されるレポート](../assets/tutorials/cantilever-report/split.png)](../assets/tutorials/cantilever-report/split.png)

3. **Preview** で表と考察を読みます。100 N の FEM 値が **−0.775671 mm** なら、大きさは **0.775671 mm** です。下向きの負号を外して 0.5 mm と比べるので、この梁は条件を満たしません。50 N での **約 0.388 mm** は条件を下回りますが、今回求められるのは 100 N のときの性能です。
4. 状態が **Up to date** で、図と値がそろっていることを確認し、**Apply** を押してから **File → Save** で高さ 10 mm の組を保存します。

[![高さ 10 mm の設計条件と境界条件を Preview で確認する](../assets/tutorials/cantilever-report/preview.png)](../assets/tutorials/cantilever-report/preview.png)

## 完成例を開く

自作のレポートで続ける方は [HTML に書き出す](#html-に書き出す) に進みます。ここから同梱の完成例を使うこともできます。

1. **Help → Samples → Markdown → Cantilever Beam Report** をクリックします。Simulation ツリーが開き、**Markdown Documents** の中にレポートがあります。
2. **Cantilever Beam Report** をダブルクリックし、**Preview** で条件・式・図・設計判断を確認します。**Split** にすると、参照式と計算値を見比べられます。
3. 図 3 の元データを見るには **Return to Document** で戻り、**Python Scripts → Beam Deflection Comparison → Python Output** をダブルクリックします。**Values** と本文の表を照合します。
4. **Environment Mismatch** が出た場合は [PY01 の手順](python-cantilever.md#同じグラフを作り直す) で実行環境を確認し、再実行します。
5. **Return to Document** で戻り、**File → Save** で高さ 10 mm の部品と解析を自分の作業フォルダに保存します。

<a href="../assets/tutorials/cantilever-report/tree.png"><img alt="Markdown Documents の中にある Cantilever Beam Report" width="365" src="../assets/tutorials/cantilever-report/tree.png"></a>

## HTML に書き出す

1. **Cantilever Beam Report** のタブを開き、**Export HTML…** を押します。
2. **Report title** に「片持ち梁の静解析　高さ 10 mm」と入力し、**Theme** は **Light**、**Image quality** は **High Quality** を選びます。
3. **Continue…** を押し、保存先とファイル名 `Beam-10mm.html` を指定します。確認画面で容量を確認して **Export** を押します。**Export with Errors** が出た場合は **Cancel** で戻り、[更新や参照の問題](#困ったとき)を解消します。
4. 保存した HTML をブラウザで開き、分数や添字、表の単位、グラフの凡例が読めることを確認します。HTML は出力時点の記録です。次の設計変更を行っても、このファイルの内容は変わりません。

## 梁の高さを 2 倍にする

3 つの完成サンプルはすべて高さ **10 mm** です。ここからはレポートに書いた改善案を試します。S01 の実習で作った `Tall.watSim` と区別するため、レポート付きのコピーは `TallReport.watSim` と名付けます。画像では撮影用の名前を使っています。

### 1　別名で保存し、部品を変更する

1. レポートの **Return to Document** を押し、Simulation に戻ります。
2. **File → Save As…** で、部品を `TallReport.watPart`、解析を `TallReport.watSim` として保存します。以降はこの組で作業します。
3. **Start → Part Design** に切り替え、ツリーの `Pad.1` をダブルクリックします。
4. **Length** を `20` mm にし、**Preview** で長さ 200 mm、断面 20 × 20 mm の梁を確認して **OK** を押します。

<a href="../assets/tutorials/analysis-cantilever/thick-edit.png"><img alt="Pad.1 の Length を 20 mm に変更" width="310" src="../assets/tutorials/analysis-cantilever/thick-edit.png"></a>

5. **Start → Simulation** に戻ります。**Setup** で固定端と荷重端が正しいことを確認します。端面は 400 mm² に広がりますが、力の合計は −100 N と −50 N のままです。参照が切れた場合は [S01 の面の選び直し](analysis-cantilever.md#長さと高さを変える) を行います。
6. ツリーの更新待ちの印を確認します。まだ前回のグラフを読めても、そこに描かれているのは高さ 10 mm の梁です。

### 2　解析、Python、図、文書をまとめて更新する

1. 画面下部の <img src="../assets/icons/assembly-update.png" width="25" alt="渦巻き"> **Global Update** を押します。
2. **Status** を確認します。`Mesh.1`、両方の解析ケース、**Beam Deflection Comparison**、2 件の **Capture View**、**Cantilever Beam Report** が選択されていることを確認し、必要ならチェックを入れます。
3. **Update Selected** を押します。

<a href="../assets/tutorials/cantilever-report/update.png"><img alt="Global Update の更新一覧。共有メッシュ、2 ケース、スクリプト、キャプチャとレポートを選ぶ" width="700" src="../assets/tutorials/cantilever-report/update.png"></a>

4. **Run Python Scripts?** で **Beam Deflection Comparison** を選び、コード全文、作業フォルダ、参照先を確認します。実行してよければ、このスクリプトにチェックを入れて **Run Once** を押します。
5. メッシュ生成から解析、スクリプト実行、図の再作成、文書の参照確認まで待ちます。エラーや中断があれば、更新できた範囲を確かめてから続けます。
6. **Cantilever Beam Report** を開き、表の変位と図 3 の表題 **200 × 20 × 20 mm** を確認します。表示の末尾はメッシュによってわずかに変わることがあります。

[![高さ 20 mm に変更した梁の比較表とたわみ曲線](../assets/tutorials/cantilever-report/tall.png)](../assets/tutorials/cantilever-report/tall.png)

| 荷重 | 梁理論の Uz [mm] | FEM の Uz [mm] | 差 [%] |
|---|---:|---:|---:|
| 100 N | −0.097561 | −0.097537 | 0.025 |
| 50 N | −0.048780 | −0.048768 | 0.025 |

### 3　計測点を新しい中心に移す

Python は梁の寸法を読み直して中心線を求めます。一方、S01 の **Probe** と **Path** は入力した座標を覚えています。以前の Z = 5 mm もまだ梁の中にあるため、エラーが出なくても中央から外れます。

1. **Return to Document** で戻り、`Beam · 100 N` をダブルクリックします。右上で **Results** を押します。
2. ツリーの同じケースの **Results → Probe.1** をダブルクリックし、**Point [mm]** を `200, 10, 10` にします。変位の Z 成分が約 **−0.09754 mm** なら **OK** を押します。
3. **Path.1** をダブルクリックし、**Start** を `0, 10, 10`、**End** を `200, 10, 10`、**Samples** を `101` にします。
4. スライダーを右端へ動かし、グラフの終点と **Probe.1**、レポートの 100 N の FEM 値が一致することを確認して **OK** を押します。

[![高さ 20 mm では先端の Z 座標を 10 mm に変更](../assets/tutorials/analysis-cantilever/thick-readout.png)](../assets/tutorials/analysis-cantilever/thick-readout.png)

### 4　採用理由を自分で書き直す

状態が **Up to date** でも、手で書いた判断は自動では変わりません。表と図は高さ 20 mm、本文の結論は高さ 10 mm という食い違いを解消します。

1. **Cantilever Beam Report** をダブルクリックして **Split** を選びます。
2. 冒頭の「検討項目」を「梁の高さを 10 mm から 20 mm に変更すると、100 N の荷重でたわみの条件を満たすか。」に変えます。初期モデルの寸法は変更前の記録として残します。
3. 図 3 の下の「初期モデルでは両ケースとも…」の文を「高さ 20 mm でも両ケースとも理論値と FEM 値の差が 1% 未満だった。」に変えます。
4. 「設計判断と次の案」の見出しから末尾までを自分の考察に置き換えます。下の記入例は、質量の増加を許容できる場合です。

```markdown
## 設計判断

**高さ 20 mm を採用する。** 100 N でのたわみの大きさは、
高さ 10 mm では約 0.776 mm で、仮の上限 0.5 mm を超えた。
高さ 20 mm では約 0.098 mm となり、条件を満たした。

長さ・幅・材料を保って高さを 2 倍にすると、断面二次モーメントは 8 倍になる。
今回は質量が 2 倍になることを許容し、たわみを抑えることを優先した。
```

5. **Preview** で数値と文章を読み合わせ、**Apply** を押して **File → Save** で保存します。
6. **Export HTML…** で表題も「片持ち梁の静解析　高さ 20 mm」に変更し、`Beam-20mm.html` に書き出します。先ほどの `Beam-10mm.html` と見比べて、条件、変更点、採用した理由を追えれば完成です。

## 困ったとき

| 症状 | 確認する場所 |
|---|---|
| **Source** に Python がない | 同じ解析文書に **Python Output** があるか確認します。なければ [PY01 の完成コード](python-cantilever.md#中心線のグラフを描く) で **Keep Results** をオンにして全文を実行します。 |
| **Broken Reference** | [参照の登録](#図と数値を本文に結び付ける) で別名を確認します。登録済みの別名を別の対象に結び直すときは **Binding** と **Source** を選び、**Rebind** を押します。 |
| 図が見切れた | Simulation で視点を直し、該当の **Capture View** をダブルクリックします。**Use saved viewpoint and settings** をオフにし、**Tree Only** で作り直します。 |
| **Update Required** が残る | [更新対象と依存関係](../manual/report-update.md) を調べ、古い入力が残っている処理から再実行します。 |

---

[← PY01 Python で比較](python-cantilever.md) · [画像の管理](../manual/report-images.md) · [チュートリアル一覧](README.md) · [WATCAD の導入](../../README.md#初回ビルド)
