[WATCAD の導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [Markdown の操作](../manual/reports.md)

# S01 応用　梁の解析レポートを作る

片持ち梁に加える力を半分にしたとき、先端のたわみも半分になるでしょうか。解析図、式、Python の結果をまとめ、読者がオフラインで開ける HTML を作ります。最後に梁の高さを変えて、どこが更新されるかを確認します。

- まずは [完成例を開く](#完成例を開く) から進めます。保存された数値と図は、スクリプトを実行せずに確認できます。
- 自分で作図する場合は [梁を作る](part-cantilever-beam.md) → [2 ケースを解析する](analysis-cantilever.md) → [Python の比較結果を保存する](python-cantilever.md#自分の解析に追加する) の順に進みます。ここでは同じ保存済みの解析と計算結果を使います。

## 完成例を開く

1. WATCAD を起動し、白紙の画面で **Help → Samples** を選びます。
2. **Analysis** の **Cantilever Bending** をクリックします。開くのはサンプルの作業用コピーです。
3. Simulation ツリーの **Markdown Documents** から **Cantilever Beam Report** をダブルクリックします。表示モードを **Preview** にします。
4. 図 1 で左端の固定と右端の分布力を確認します。図 2 は変位の Z 成分です。下向きに荷重をかけたので、自由端の変位は負になります。
5. 「有限要素法との比較」の表を確認します。ここでの FEM 値は**自由端面の中央**の値です。モデル全体の最大変位とは測る場所や量が異なります。

| 荷重 | 理論値 [mm] | FEM [mm] | 理論値に対する差の絶対値 |
|---|---:|---:|---:|
| 100 N | −0.780488 | −0.775671 | 0.617% |
| 50 N | −0.390244 | −0.387836 | 0.617% |

6. 図 3 の丸と四角を比べます。荷重が半分のとき、先端以外の各位置でも、たわみの大きさが半分になっています。

![梁のたわみを比較するグラフ。2 ケースで FEM の記号がそれぞれの理論曲線に重なる](../assets/tutorials/analysis-cantilever/python-comparison.png)

7. **Split** を選びます。左側の `{{ beam.values.fem_100N:.6f }}` が、右側では `-0.775671` になります。**References…** を開き、**Binding** で `beam` を選ぶと、参照先の **Beam Deflection Comparison** を確認できます。**Cancel** で戻ります。

> [!NOTE]
> **Environment Mismatch** は、保存時と実行環境が異なる印です。過去の値は読めます。更新する場合は [コードを確認して実行する手順](python-cantilever.md#同じグラフを作り直す) を使ってください。

## 空のレポートから自分で試す

1. **Return to Document** を押して Simulation に戻ります。
2. **Insert → Markdown Document** を選び、**Name** を `荷重とたわみ`、**Location** を解析文書の **Markdown Documents** にします。フォルダがまだなければ解析文書の最上段を選びます。
3. **OK** を押し、開いたタブで **Split** に切り替えます。左側に次の文章と式を入力します。

```markdown
# 荷重とたわみ

梁の幅を $b$、高さを $h$、長さを $L$ とする。
ヤング率を $E$、先端の荷重成分を $F_z$ とすると、
自由端の変位は梁理論から次式で求められる。

$$
I = \frac{bh^3}{12}, \qquad u_z(L) = \frac{F_z L^3}{3 E I}
$$

## 解析条件
```

4. 「解析条件」の下の空行で **References…** を押します。**Source** は **Capture · boundary_conditions**、**Alias** は `boundary_conditions` にし、**Insert** を押します。自分で作った解析を使う場合は、先に [Capture View](../manual/report-update.md) で 100 N の **Setup** と **Results** の Z 方向変位を登録します。
5. 次の空行に `## 比較結果` と入力します。その下の空行で **References…** を開き、**Source** を **Python · Beam Deflection Comparison**、**Alias** を `beam` にします。
6. **Output** で 100 N の **FEM tip Uz** を選び、**Number format** に `.6f unit` と入れて **Insert** を押します。右側で値の末尾に `mm` が付くことを確認します。
7. 空行を挟んで次の表と図を追加します。先ほど登録した別名 `beam` をここでも使います。式の `.6f` は小数点以下 6 桁、`.3f` は 3 桁を表示します。

```markdown
| 荷重 | 梁理論 [mm] | FEM [mm] | 差 [%] |
|---|---:|---:|---:|
| 100 N | {{ beam.values.theory_100N:.6f }} | {{ beam.values.fem_100N:.6f }} | {{ beam.values.error_100N:.3f }} |
| 50 N | {{ beam.values.theory_50N:.6f }} | {{ beam.values.fem_50N:.6f }} | {{ beam.values.error_50N:.3f }} |

{{ beam.figures["deflection"] }}{width=90% align=center caption="梁の中心線に沿った変位"}
```

8. 変位分布も載せるには、空行で **References…** を開きます。**Source** は **Capture · displacement_z**、**Alias** は `displacement_z` にして **Insert** を押します。
9. **Preview** で表とグラフを見比べ、考察を 1 行書き足します。**Apply** で反映し、**File → Save** で解析文書と参照先の Part を保存します。

## HTML に書き出す

1. **Export HTML…** を押し、**Report title** に「片持ち梁の曲げ解析」と入力します。
2. **Theme** を **Light**、**Image quality** を **High Quality** にして **Continue…** を押します。
3. 保存場所とファイル名を決めます。確認画面で容量を確認して **Export** を押します。**Export with Errors** の場合は **Cancel** で戻り、参照や更新状態を確認します。
4. 書き出した HTML をブラウザで開き、数式の分数、表の単位、グラフの凡例が読めることを確認します。配布用の HTML はこの時点の記録です。

## 梁の高さを 2 倍にする

1. **Return to Document** を押し、[高さを変えて再計算する](python-cantilever.md#高さを変えて再計算する) に沿って高さを 10 mm から 20 mm にします。**Simulation** に戻ると、前回の結果を使っているレポートに更新が必要なことが分かります。
2. 2 ケースの静解析と **Beam Deflection Comparison** を更新します。スクリプトの再実行時には対象とコードを確認してください。
3. **Capture Views** の各図を右クリックし、**Local Update** で図を更新します。まとめて更新する場合は [キャプチャと更新](../manual/report-update.md) を参照してください。
4. **荷重とたわみ** を開き、100 N の理論値が約 −0.097561 mm になったことを確認します。高さの 3 乗に比例する断面二次モーメントが 8 倍になり、理論上のたわみは元の 1/8 です。
5. 考察と見出しを読み直します。**手で書いた寸法や文章は自動では変わりません。** 新しい仕様と合うことを確認し、必要なら別名の HTML に書き出して前回と比較します。

[画像の貼り付け・置換・圧縮](../manual/report-images.md) · [チュートリアル一覧へ](README.md)
