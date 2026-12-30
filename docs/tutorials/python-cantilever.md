[WATCAD の導入](../../README.md#初回ビルド) · [静解析の導入](../../README.md#静解析を試す任意) · [チュートリアル一覧](README.md) · [Python Script Editor](../manual/python-scripts.md)

# S01 応用　梁のたわみを Python で比較する

片持ち梁の中心線上で、固定端から先端までの変位を 101 点で読み取ります。下の図の実線は梁理論、丸と四角は有限要素法（FEM）の結果です。まず計算済みの図を開き、次に高さを 2 倍にして、同じコードで比較し直します。

[![100 N と 50 N のたわみ。丸と四角がそれぞれの理論曲線に重なる](../assets/tutorials/analysis-cantilever/python-comparison.png)](../assets/tutorials/analysis-cantilever/python-comparison.png)

- [完成例を開く](#完成例を開く)　保存された図と数値はコードを実行せずに読めます。
- [自分の解析に追加する](#自分の解析に追加する)　[S01](analysis-cantilever.md) で作成した 2 ケースを使う場合はここから進めます。
- [高さを変えて再計算する](#高さを変えて再計算する)　静解析の追加環境を使います。

## 完成例を開く

1. WATCAD を起動し、**Help → Samples** を開きます。
2. **Analysis** の **Cantilever Bending** をクリックします。サンプルの独立したコピーが開きます。
3. Simulation ツリーの **Python Scripts → Beam Deflection Comparison** 配下にある **Plots** をダブルクリックします。エディタに保存済みの図が開きます。
4. エディタの **Values** タブをクリックします。各ケースに理論値、FEM 値、差の 3 行があります。
5. **Output** で力の向きとヤング率を確認します。SS400 の例ではヤング率が 205,000 MPa、荷重は Z 軸の負方向です。

| 荷重の大きさ | 先端中央の Uz（FEM） | 梁理論 | 理論値に対する差の絶対値 |
|---|---:|---:|---:|
| 100 N | −0.775671 mm | −0.780488 mm | 0.617% |
| 50 N | −0.387836 mm | −0.390244 mm | 0.617% |

荷重を半分にすると、線形静解析でも梁理論でもたわみが半分になります。比較位置は端面の中央です。Results のモデル全体の最大変位とは少し異なります。

### 同じグラフを作り直す

1. **References** で `beam` が **PartBody**、`study_100` と `study_50` がそれぞれの解析ケースを指すことを確認します。ケースの行を選ぶと **Include Numerical Data** がオンです。
2. [コード全文](../../tools/beam_deflection_comparison.py) とエディタの内容を確認します。**Run** を押し、実行してよければ **Run Once** を選びます。Python は利用者の権限で動くので、信頼できるコードだけを実行してください。
3. **Plots** と **Values** を開き、上の結果と比較します。**Environment Mismatch** は保存時と実行環境が異なるという表示です。今回の環境で実行に成功すると、その結果に更新されます。

コードのこの部分で、梁の両端の中央を結ぶ線を作り、変位の Z 成分を読み取っています。

```python
line = study.result.path.line(start, end, samples=101)
data = line.evaluate("displacement_z")
x, fem = data["distance_mm"], data["displacement_z"]
```

`x` は固定端からの距離、`fem[-1]` は最後の点の変位です。理論値は断面二次モーメント $I = bh^3/12$ と、たわみ $u_z(x) = F_z x^2 (3L-x)/(6EI)$ から求めます。グラフでは読みやすいように FEM の記号を 5 点おきに描きます。

## 自分の解析に追加する

完成例にスクリプトがある場合はこの節を飛ばせます。ここでは、[S01 の 100 N と 50 N のケース](analysis-cantilever.md#メッシュと計算) が両方とも **Up to date** になっているところから始めます。

1. **File → Open** で自分の `.watSim` を開きます。**Simulation** を表示したまま **Tools → Python Script Editor** を選びます。
2. **Import…** で [beam_deflection_comparison.py](../../tools/beam_deflection_comparison.py) を開きます。リポジトリを取得した場合は `tools` フォルダにあります。
3. **References → Add Reference…** で **PartBody** を選び、**Python alias** に `beam` と入力します。
4. **Add Reference…** で **Beam · 100 N** のケースを選び、別名を `study_100` にします。その行を選び、**Include Numerical Data** にチェックを入れます。
5. **Beam · 50 N** も同じ手順で `study_50` として追加し、**Include Numerical Data** をオンにします。別名はコードの中で使うので、大文字・小文字も合わせます。
6. **Run → Run Once** で結果を確認します。**Keep Results** をオンにして **Add to Tree…** を押します。
7. 解析文書の最上段を配置先に選び、名前を `Beam Deflection Comparison` にして **OK** を押します。文書・入力・コード・参照設定が同じなら、いま作成した結果も登録されます。
8. **File → Save** で保存し、開き直すときは `.watSim` を選びます。ツリーの **Plots** をダブルクリックし、再実行せず図が開くことを確認します。

> **参照が見つからないとき**　**Broken Reference** の行を選び、**Rebind…** で要素を選び直します。数値配列が必要というメッセージが出たら、2 つのケースそれぞれで **Include Numerical Data** を確認します。

## 高さを変えて再計算する

1. 先ほどの組を残す場合は **File → Save As…** で部品と解析に別名を付けます。
2. **Start → Part Design** を選び、**Pad.1** をダブルクリックします。**Length** を 10 から 20 mm に変更し、**OK** で確定します。
3. **Start → Simulation** に戻ります。スクリプトの **Update Required** は、保存したグラフが高さ 10 mm のときの結果であることを示します。古い解析結果を使うコードはここで実行しても停止します。
4. **Setup** で左端の固定と右端の荷重を確認し、**Compute → ALL → Mesh and Run** で両ケースを再計算します。
5. 両ケースの **Up to date** を確認します。Python のグラフはまだ前回のままです。**Beam Deflection Comparison** をダブルクリックし、**Run → Run Once** を選びます。
6. **Values** の先端変位を下表と比較し、**Plots** の図の寸法が **200 × 20 × 20 mm** に変わったことを確認します。

| 高さの変更 | 2 ケースの計算 |
|---|---|
| ![Pad の Length に 20 mm を指定](../assets/tutorials/analysis-cantilever/thick-edit.png) | ![ALL を選び Mesh and Run を実行する位置](../assets/tutorials/analysis-cantilever/compute.png) |

| 荷重の大きさ | 高さ 20 mm の Uz（FEM） | 梁理論 |
|---|---:|---:|
| 100 N | −0.097537 mm | −0.097561 mm |
| 50 N | −0.048768 mm | −0.048780 mm |

高さを 2 倍にすると $I$ は 8 倍、理論上のたわみは 1/8 です。FEM の値はメッシュにより末尾が変わります。このコードは毎回 `beam.bounds_mm` から中心線を求めるので、高さを変えると評価位置も Z = 5 から Z = 10 mm に移ります。ツリーで別途作った固定座標の Probe や Path は [S01 の手順](analysis-cantilever.md#長さと高さを変える) で更新してください。
