[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# A01　4穴プレートにボルトを取り付ける ｜ Bolted Plate

**初級 · Assembly Design**　プレートを固定し、ボルトの軸を穴の中心に合わせ、最後に頭の座面を板に当てます。1つのボルトファイルを4回使います。保存名は `Assembly.watProduct` です。

[![組み立てたプレートと4本のボルト。左の Constraints に固定1件と軸合わせ・接触の4組が並ぶ](../assets/tutorials/bolted-plate/complete.jpg)](../assets/tutorials/bolted-plate/complete.jpg)

[部品の準備](#白紙から始める準備) · [組立開始](#組立を始める) · [仮配置](#1本目を反転して板から離す) · [軸合わせ](#穴と軸を合わせる) · [接触](#頭の座面を当てる) · [残りの3本](#残りの3本を取り付ける) · [保存](#保存して開き直す)

## 白紙から始める準備

1. 新しい作業フォルダを1つ用意します。
2. [P01 4穴プレート](../manual/tutorial.md) の手順で `Plate.watPart` を保存します。再編集を試した方は、板厚が 10 mm に戻っていることを確認してください。
3. [P02 簡易ボルト](part-simple-bolt.md) の手順で `Bolt.watPart` を同じフォルダに保存します。頭を下にして軸を +Z 方向に作ったボルトです。

2部品を保存済みなら、ここからは部品のタブを閉じた状態でも進められます。

<details>
<summary>同梱の完成例を先に見る場合</summary>

1. 画面上部の **Help** をクリックします。
2. **Samples** を選びます。
3. **Products** の **Bolted Plate** をクリックします。
4. 自作を始めるときは、上部の **File** をクリックします。
5. **Close** を選んで完成例を閉じます。

</details>

| 部品ファイル | 寸法の確認 | 配置する数 |
|---|---|---|
| `Plate.watPart` | 100 × 60 × 10 mm、直径 6 mm の貫通穴 | 1 |
| `Bolt.watPart` | 全長 20 mm、軸径 5.7 mm、頭の直径 10 mm、頭の厚さ 4 mm | 4 |

## 組立を始める

1. 画面上部の **File** をクリックします。
2. **New Product** をクリックします。左上に **Product** が1行だけ現れます。下部の表示は **Assembly Design** に変わります。
3. 左上のツリーで **Product** をクリックします。
4. 上部の **Insert** をクリックします。
5. **Existing Component…** を選びます。
6. 作業フォルダで `Plate.watPart` をクリックします。
7. **Open** を押します。
8. 見切れた場合は左下の <img src="../assets/icons/fit-all.png" alt="" width="24"> **Fit All** を押します。

ツリーの **Plate (Plate.1)** の括弧内が、組立での配置名です。

| 新規 Product | プレートを1枚挿入 |
|---|---|
| [![部品をまだ挿入していない Product のツリー](../assets/tutorials/bolted-plate/new-product.jpg)](../assets/tutorials/bolted-plate/new-product.jpg) | [![最初の配置 Plate.1 を選択した状態](../assets/tutorials/bolted-plate/insert-plate.jpg)](../assets/tutorials/bolted-plate/insert-plate.jpg) |

9. ツリーの **Plate.1** をクリックします。
10. 右端の組立ツールの一番上にある碇の <img src="../assets/icons/assembly-fix.png" alt="" width="24"> **Fix** をクリックします。ツリーの **Constraints** に **Fix.1** が入ります。
11. 画面下部で **Assembly Design** の右にある渦巻きの <img src="../assets/icons/assembly-update.png" alt="" width="24"> **Update** をクリックします。これでプレートの位置と向きが決まります。

[![固定が適用されたプレート。中央に碇の記号、ツリーに Fix.1](../assets/tutorials/bolted-plate/fixed.jpg)](../assets/tutorials/bolted-plate/fixed.jpg)

**Update を押すタイミング**　拘束を作ると、下部の渦巻きが黄色になります。板を固定した後は、ボルト1本につき **Coincidence** と **Contact** を続けて登録してから、まとめて **Update** を押します。

## 1本目を反転して板から離す

1. 左上のツリーで **Product** をクリックします。
2. 上部の **Insert** をクリックします。
3. **Existing Component…** を選びます。
4. 作業フォルダで `Bolt.watPart` をクリックします。
5. **Open** を押します。
6. ツリーに増えた **Bolt.1** をクリックします。最初は太い頭が下を向いています。
7. 右側の組立ツールの一番下、十字矢印の <img src="../assets/icons/assembly-manipulation.png" alt="" width="24"> **Manipulation** をクリックします。
8. **Component** が `Bolt.1` になっていることを確認します。**With respect to constraints** はオンのままです。
9. **Motion** をクリックします。
10. **Rotate about X** を選びます。
11. **Angle** の数値欄をクリックします。
12. ⌘A で今の値を選択します。
13. `180` と入力します。
14. Tab を押してプレビューを確認します。

細い軸が下を向きます。まだ **OK** は押しません。

15. **Motion** をクリックします。
16. **Translate X** を選びます。
17. **X** の数値欄をクリックします。
18. ⌘A で今の値を選択します。
19. `-18` と入力します。
20. Tab を押してプレビューを確認します。
21. **Motion** をクリックします。
22. **Translate Z** を選びます。
23. **Z** の数値欄をクリックします。
24. ⌘A で今の値を選択します。
25. `24` と入力します。
26. Tab を押してプレビューを確認します。
27. **OK** を押します。
28. 左下の **Fit All** を押します。

| 挿入した直後 | 回転と移動を順に入力 |
|---|---|
| [![左手前の板の角に頭が下を向いたボルトが追加された状態](../assets/tutorials/bolted-plate/insert-bolt.jpg)](../assets/tutorials/bolted-plate/insert-bolt.jpg) | [![Rotate about X の180度、Translate X の−18 mmに続けて Translate Z に24 mmを入力](../assets/tutorials/bolted-plate/manipulation.jpg)](../assets/tutorials/bolted-plate/manipulation.jpg) |

**Motion** を変えるたびに直前の移動が引き継がれます。ここでの X、Z の移動量は面を選びやすくするための仮の値です。取付位置は次の2つの拘束で決まります。

## 穴と軸を合わせる

1. 画面下部の **Selection** を確認します。画像は **All** です。面が選びやすい場合は手順4へ進みます。
2. 辺を拾ってしまう場合は **Selection** をクリックします。
3. **Face** を選びます。
4. 右の碇のすぐ下の <img src="../assets/icons/assembly-coincidence.png" alt="" width="24"> **Coincidence** をクリックします。
5. 空白を左ドラッグして、左手前の穴の中が見える向きにします。
6. ホイールかピンチで X = 10、Y = 10 mm の穴を拡大します。
7. 穴の中の**円筒の壁**をクリックします。**Element 1** に `Plate.1` の面が入ります。
8. 必要なら **Fit All** を押します。
9. ボルトの**細い軸の側面**をクリックします。**Element 2** に `Bolt.1` の面が入り、両方の円筒面がオレンジになります。
10. **Orientation** は **Automatic** のまま **OK** を押します。ツリーに **Coincidence.1** が追加されます。まだボルトは板から離れています。

| Element 1 | Element 2 |
|---|---|
| [![直径6 mmの穴の内側の壁を選んだ状態](../assets/tutorials/bolted-plate/bore.jpg)](../assets/tutorials/bolted-plate/bore.jpg) | [![左の軸と右の穴の円筒面がオレンジになった状態](../assets/tutorials/bolted-plate/coincidence.jpg)](../assets/tutorials/bolted-plate/coincidence.jpg) |

## 頭の座面を当てる

1. 右の **Coincidence** の下にある <img src="../assets/icons/assembly-contact.png" alt="" width="24"> **Contact** をクリックします。
2. プレートの**広い上面**をクリックします。**Element 1** に `Plate.1` の面が入ります。
3. 画面の空白を左ドラッグし、下から見上げる向きにします。
4. ボルトの頭の下にある、**軸を囲む輪状の平面**をクリックします。ここが座面です。
5. **Element 2** に `Bolt.1` の面が入り、輪がオレンジになったら **OK** を押します。

| 先にプレートの上面を選ぶ | 視点を下に回して座面を選ぶ |
|---|---|
| [![広い上面がオレンジになったプレート](../assets/tutorials/bolted-plate/top.jpg)](../assets/tutorials/bolted-plate/top.jpg) | [![軸の先端より奥の、頭の下のドーナツ状の座面を選択](../assets/tutorials/bolted-plate/contact.jpg)](../assets/tutorials/bolted-plate/contact.jpg) |

6. 下部の **Update** をクリックします。
7. **Fit All** を押します。頭が板に着き、軸が穴を貫通します。
8. ツリーの **Bolt.1** を右クリックします。
9. **Properties** をクリックします。
10. **Position (mm)** が `10, 10, 14` であることを確認します。
11. **Degrees of freedom** が `1` であることを確認します。
12. プロパティを閉じます。

Z = 14 は、ボルトの原点である頭の上面の高さです。残った自由度はボルト自身の軸を中心にした回転です。

[![最初の穴に座ったボルト。座面とプレートの間に隙間がない](../assets/tutorials/bolted-plate/seated.jpg)](../assets/tutorials/bolted-plate/seated.jpg)

## 残りの3本を取り付ける

1. 画面左下の立方体アイコンの**左上の三角**をクリックします。
2. 上に開く一覧で **Top** をクリックします。
3. 下表で空いている穴を確認します。X は右、Y は上です。3本目以降は手順中の配置名と穴を表の該当行に読み替えてください。
4. 画面左下の立方体アイコンの**左上の三角**をクリックします。
5. 上に開く一覧で **Isometric** をクリックします。
6. [1本目を反転して板から離す](#1本目を反転して板から離す) の手順1〜28を繰り返します。ファイルは同じ `Bolt.watPart`、新しく増える行は **Bolt.2** です。
7. [穴と軸を合わせる](#穴と軸を合わせる) の手順1〜10を繰り返します。今回の穴は左上の (10, 50) です。
8. [頭の座面を当てる](#頭の座面を当てる) の手順1〜12を繰り返します。**Bolt.2** の位置は下表の値で確認してください。
9. **Bolt.3** は右下の穴を使い、この節の手順1〜8を繰り返します。
10. **Bolt.4** は右上の穴を使い、この節の手順1〜8を繰り返します。

| 配置名 | Top での位置 | 穴の中心 X, Y (mm) | Update 後の Position (mm) |
|---|---|---|---|
| Bolt.1 | 左下 | 10, 10 | 10, 10, 14 |
| Bolt.2 | 左上 | 10, 50 | 10, 50, 14 |
| Bolt.3 | 右下 | 90, 10 | 90, 10, 14 |
| Bolt.4 | 右上 | 90, 50 | 90, 50, 14 |

## 保存して開き直す

1. 下部の **Selection** をクリックします。
2. **All** を選びます。
3. ツリーの **Constraints** が閉じていたら左の三角をクリックします。
4. **Fix** が1件、**Coincidence** と **Contact** が各4件、計9件あることを確認します。
5. 画面左下の立方体アイコンの**左上の三角**をクリックします。
6. 上に開く一覧で **Isometric** をクリックします。
7. **Fit All** を押します。
8. **Update** を押します。赤い「！」が出ていないことを確認します。

**2つの部品と同じフォルダに保存します。** 組立を別の場所へ渡すときは3ファイルを一緒に移してください。

9. 画面上部の **File** をクリックします。
10. **Save As…** を選びます。
11. 保存先に作業フォルダを選びます。
12. ファイル名の欄をクリックします。
13. ⌘A で元の名前を選択します。
14. `Assembly.watProduct` と入力します。
15. **Save** をクリックします。
16. **File** をクリックします。
17. **Close** を選びます。
18. **File** をクリックします。
19. **Open…** を選びます。
20. 保存した `Assembly.watProduct` をクリックします。
21. **Open** を押します。

**ボルトが4本とも残っていれば成功です。** 裏側から軸の先端も確認します。

22. ツリーの **Constraints** の文字をクリックします。
23. Space キーを押して記号を隠します。
24. 空白を左ドラッグして裏面を見ます。軸が4か所とも **6 mm** 出ています。
25. 再度 **Constraints** をクリックします。
26. Space キーで記号を表示します。

[![裏面から見た4本のボルト。座面から16 mmの軸が板厚10 mmを貫く](../assets/tutorials/bolted-plate/underside.jpg)](../assets/tutorials/bolted-plate/underside.jpg)

[![組立では軸を下に向け、座面から突き出る長さ16 mmのうち10 mmを穴に入れる](../assets/tutorials/simple-bolt/dimensions.svg)](../assets/tutorials/simple-bolt/dimensions.svg)

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| 拘束を作ったのに部品が動かない | **OK** で定義を閉じてから、画面下部の **Update** を押します。 |
| 頭と板の間に隙間ができた | **Contact.1** をダブルクリックします。**Element 2** をクリックし、頭の下の輪状の座面を選び直して **OK** → **Update** を押します。 |
| 前のボルトを選んでしまう | **Clear** で欄を空にし、先に板、次に板から離れたボルトを選びます。欄の部品名も確認します。 |
| 開き直したら赤い「！」が付いた | 部品のファイル名や場所を変えた場合は対象行を右クリックし、**Relink…** で元の部品ファイルを選んで **Update** を押します。 |

## 練習問題

プレートの厚さを 10 mm から 12 mm にすると、ボルトの頭の上面の高さと、裏に出る軸の長さはそれぞれいくつになりますか。

<details>
<summary>答えと確認方法</summary>

**頭の上面は Z = 16 mm、裏に出る長さは 4 mm** です。座面は板の上面に接しているので `12 + 4 = 16` mm、座面から軸の先までは 16 mm なので `16 − 12 = 4` mm です。

1. **Plate.1** をダブルクリックします。
2. 開いた部品タブで **Pad.1** をダブルクリックします。
3. **Length** の数値欄をクリックします。
4. ⌘A で今の値を選択します。
5. `12` と入力します。
6. **OK** を押します。
7. 組立タブをクリックします。
8. **Update** を押します。
9. ツリーの **Bolt.1** を右クリックします。
10. **Properties** をクリックします。
11. **Position (mm)** が `10, 10, 16` であることを確認します。
12. **Degrees of freedom** が `1` であることを確認します。
13. プロパティを閉じます。
14. プレートのタブをクリックします。
15. **Edit** をクリックします。
16. **Undo** で 10 mm に戻します。
17. 組立タブをクリックします。
18. 再度 **Update** を押します。

</details>

[← P09 六角穴付きねじ](part-socket-screw.md) · [P02 簡易ボルト](part-simple-bolt.md) · [組立の操作マニュアル](../manual/assembly.md) · [A02 冷却ファン →](product-cooling-fan.md)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
