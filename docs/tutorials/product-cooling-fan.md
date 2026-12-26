[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# A02　冷却ファンを組み立てる ｜ Cooling Fan Unit

**応用 · Assembly Design**　ブラケットに角形フレームを取り付け、羽根車を軸に通し、4本のねじで組み立てます。最後に **Manipulation** で羽根車だけが回ることを確かめます。

[![組立後の Cooling Fan Unit。ブラケット、フレーム、羽根車、同じねじ4本の計7配置](../assets/tutorials/cooling-fan/complete.jpg)](../assets/tutorials/cooling-fan/complete.jpg)

[部品の準備](#白紙から始める準備) · [組立開始](#組立を始める) · [仮配置](#フレームを立てて横に仮置きする) · [フレーム](#フレームの位置と向きを決める) · [羽根車](#羽根車を取り付ける) · [ねじ](#ねじを4本取り付ける) · [保存](#拘束を確認して保存する) · [回転](#羽根車を回す)

## 白紙から始める準備

1. 空の作業フォルダを用意します。
2. 下表の上から順に部品を作り、4ファイルを同じフォルダに保存します。ねじは1ファイルで足ります。

部品を保存済みなら [組立を始める](#組立を始める) に進みます。完成品を先に試す場合は、同梱サンプルでも [羽根車を回す](#羽根車を回す) 手順を試せます。

<details>
<summary>同梱の完成例を先に見る場合</summary>

1. 画面上部の **Help** をクリックします。
2. **Samples** を選びます。
3. **Products** の **Cooling Fan Unit** をクリックします。
4. 自作を始めるときは、上部の **File** をクリックします。
5. **Close** を選んで完成例を閉じます。

</details>

| 作り方 | 保存するファイル | 組立で使う部分 |
|---|---|---|
| [P06 L字ブラケット](part-fan-bracket.md) | `Fan Bracket.watPart` | 中央の Ø74 の開口、立ち上がりの前面 |
| [P07 ファンフレーム](part-fan-frame.md) | `Fan Frame.watPart` | 内径 Ø74、軸径 Ø6、四隅の Ø4.5 の穴 |
| [P08 羽根車](part-impeller.md) | `Impeller.watPart` | 裏の Ø6.2 の止まり穴と、周りの平面 |
| [P09 六角穴付きねじ](part-socket-screw.md) | `Socket Screw.watPart` | 軸径 Ø4、頭の下の座面 |

長さは mm です。画像はクリックすると拡大できます。部品の加工順で面番号が変わることがあります。**部品名、位置、オレンジに変わる面の形**を画像と比べて選んでください。

## 組立を始める

1. メニューバーの **File** をクリックします。
2. **New Product** をクリックします。ツリーは **Product** の1行から始まります。
3. 左上のツリーで **Product** をクリックします。
4. 上部の **Insert** をクリックします。
5. **Existing Component…** を選びます。
6. 作業フォルダで `Fan Bracket.watPart` をクリックします。
7. **Open** を押します。
8. ツリーに増えた **Fan Bracket.1** の行をクリックします。
9. 右側の一番上にある碇の <img src="../assets/icons/assembly-fix.png" alt="" width="24"> **Fix** をクリックします。**Constraints** の下に **Fix.1** ができます。
10. 下部の **Assembly Design** の隣にある渦巻きの <img src="../assets/icons/assembly-update.png" alt="" width="24"> **Update** を押します。固定するのはこのブラケットだけです。
11. 画面左下の立方体アイコンの**左上の三角**をクリックします。
12. 上に開く一覧で **Front** をクリックします。
13. 空白を左ドラッグして、足の長穴が見える程度に傾けます。X が右、Z が上、ブラケットの足が手前になる向きです。

[![中央の開口と下の長穴が見える向き。Fix.1 を適用したブラケット](../assets/tutorials/cooling-fan/bracket.jpg)](../assets/tutorials/cooling-fan/bracket.jpg)

## フレームを立てて横に仮置きする

1. 左上のツリーで **Product** をクリックします。
2. 上部の **Insert** をクリックします。
3. **Existing Component…** を選びます。
4. 作業フォルダで `Fan Frame.watPart` をクリックします。
5. **Open** を押します。
6. ツリーの **Fan Frame.1** をクリックします。最初はフレームが横に寝て、ブラケットの足と重なります。
7. 右端の下にある十字矢印の <img src="../assets/icons/assembly-manipulation.png" alt="" width="24"> **Manipulation** を押します。
8. **Component** が `Fan Frame.1` であることを確認します。**With respect to constraints** はオンのままです。
9. **Motion** をクリックします。
10. **Rotate about X** を選びます。
11. **Angle** の数値欄をクリックします。
12. ⌘A で今の値を選択します。
13. `90` と入力します。
14. Tab を押してプレビューを確認します。

フレームが立ち、軸が手前に向きます。まだ **OK** は押しません。

| 挿入した直後 | X 軸回りに +90° |
|---|---|
| [![ブラケットの足に重なるフレーム](../assets/tutorials/cooling-fan/insert-frame.jpg)](../assets/tutorials/cooling-fan/insert-frame.jpg) | [![Rotate about X に90度を入力し、フレームを立てた状態](../assets/tutorials/cooling-fan/rotate-frame.jpg)](../assets/tutorials/cooling-fan/rotate-frame.jpg) |

15. **Motion** をクリックします。
16. **Translate ZX** を選びます。
17. **Z** の数値欄をクリックします。
18. ⌘A で今の値を選択します。
19. `46` と入力します。
20. **X** の数値欄をクリックします。
21. ⌘A で今の値を選択します。
22. `106` と入力します。
23. Tab を押してプレビューを確認します。
24. **OK** を押します。
25. 左下の <img src="../assets/icons/fit-all.png" alt="" width="24"> **Fit All** を押します。

**Translate ZX** の上の欄は Z、下の欄は X です。直前の回転は保持されます。

[![Z に46、X に106。フレームがブラケットの右側に離れている](../assets/tutorials/cooling-fan/place-frame.jpg)](../assets/tutorials/cooling-fan/place-frame.jpg)

ブラケットの穴中心は底から 46 mm です。X の 106 mm は両方の部品を選びやすくするための仮の移動量です。次の **Update** でフレームは中央に移ります。

## フレームの位置と向きを決める

### 開口の中心をそろえる

ここからは面を順に選びます。⌘ キーを押す必要はありません。

1. 画面下部の **Selection** を確認します。画像は **All** です。面が選びやすい場合は手順4へ進みます。
2. 辺を拾ってしまう場合は **Selection** をクリックします。
3. **Face** を選びます。
4. 右の碇のすぐ下の <img src="../assets/icons/assembly-coincidence.png" alt="" width="24"> **Coincidence** をクリックします。
5. ブラケットの大きな開口で、厚さ 3 mm の板を貫く**円筒状の内壁**をクリックします。**Element 1** が `Fan Bracket.1` になります。
6. フレームの大きな開口の**奥まで続く内壁**をクリックします。入口の浅い段は Ø76、奥の壁が Ø74 です。
7. オレンジが奥まで広がり、**Element 2** が `Fan Frame.1` であることを確認します。
8. **Orientation** は **Automatic** のまま **OK** を押します。フレームはまだ右側にあります。

[![左右の Ø74 の内壁を選択。フレームの開口の奥までオレンジになっている](../assets/tutorials/cooling-fan/frame-axis.jpg)](../assets/tutorials/cooling-fan/frame-axis.jpg)

### 背面をブラケットに当てる

1. 右の **Coincidence** の下にある <img src="../assets/icons/assembly-contact.png" alt="" width="24"> **Contact** を押します。
2. ブラケットの**足が突き出ている側**の広い垂直面をクリックします。下の長穴がある水平面と区別します。
3. 3D画面の空白を左ドラッグして、フレームの裏側へ回ります。裏側には4本の支持腕があり、軸の突き出しは見えません。
4. フレームの裏で四隅の穴のすぐ横の平面をクリックします。支持腕までオレンジになる面です。
5. **Element 1** にブラケット、**Element 2** にフレームが入ったら **OK** を押します。

| ブラケットの前面 | フレームの背面 |
|---|---|
| [![ブラケットの垂直な前面全体を選んだ状態](../assets/tutorials/cooling-fan/front.jpg)](../assets/tutorials/cooling-fan/front.jpg) | [![裏側から見たフレーム。4本の腕と外枠が同じ平面に含まれる](../assets/tutorials/cooling-fan/frame-rear.jpg)](../assets/tutorials/cooling-fan/frame-rear.jpg) |

### 四隅の向きを決めて更新する

1. ツリーで **Fan Bracket.1** の左の三角をクリックして展開します。
2. **Fan Frame.1** の左の三角をクリックして展開します。
3. 右側の **Manipulation** の1つ上の <img src="../assets/icons/assembly-angle.png" alt="" width="24"> **Angle** をクリックします。
4. **Fan Bracket.1** の下の **YZ plane** をクリックします。
5. **Fan Frame.1** の下の **YZ plane** をクリックします。
6. パネルの **Type** をクリックします。
7. **Parallel** を選びます。角度の数値欄がグレーになります。**Orientation** は **Automatic** のままです。
8. **OK** を押します。
9. ツリーで **Fan Bracket.1** の左の三角をクリックしてたたみます。
10. **Fan Frame.1** の左の三角をクリックしてたたみます。
11. 画面下部の **Update** を押します。
12. 画面左下の立方体アイコンの**左上の三角**をクリックします。
13. 上に開く一覧で **Front** をクリックします。
14. 空白を左ドラッグして、少し斜めから見えるようにします。
15. ツリーの **Fan Frame.1** を右クリックします。
16. **Properties** をクリックします。
17. **Position (mm)** が `0, 0, 46` であることを確認します。
18. **Degrees of freedom** が `0` であることを確認します。
19. プロパティを閉じます。

| YZ plane を2枚選んで Parallel | Update 後 |
|---|---|
| [![Angle の Type を Parallel にして YZ 平面を2枚選択](../assets/tutorials/cooling-fan/parallel.jpg)](../assets/tutorials/cooling-fan/parallel.jpg) | [![フレームがブラケットの前に取り付き、中央の軸が手前を向く](../assets/tutorials/cooling-fan/frame-mounted.jpg)](../assets/tutorials/cooling-fan/frame-mounted.jpg) |

## 羽根車を取り付ける

### 裏の穴に軸を通す

1. 左上のツリーで **Product** をクリックします。
2. 上部の **Insert** をクリックします。
3. **Existing Component…** を選びます。
4. 作業フォルダで `Impeller.watPart` をクリックします。
5. **Open** を押します。
6. ツリーの **Impeller.1** をクリックします。
7. 右側の **Manipulation** を開きます。
8. **Motion** をクリックします。
9. **Rotate about X** を選びます。
10. **Angle** の数値欄をクリックします。
11. ⌘A で今の値を選択します。
12. `90` と入力します。
13. Tab を押してプレビューを確認します。

**パネルは開いたままにします。** フレームの右側へ移動します。

14. **Motion** をクリックします。
15. **Translate ZX** を選びます。
16. **Z** の数値欄をクリックします。
17. ⌘A で今の値を選択します。
18. `46` と入力します。
19. **X** の数値欄をクリックします。
20. ⌘A で今の値を選択します。
21. `106` と入力します。
22. Tab を押してプレビューを確認します。
23. **OK** を押します。
24. 左下の **Fit All** を押します。羽根車の中央のふたが手前、軸穴が奥を向きます。

[![羽根車がフレームの右側に並んだ状態。Translate ZX は Z が46、X が106](../assets/tutorials/cooling-fan/place-rotor.jpg)](../assets/tutorials/cooling-fan/place-rotor.jpg)

25. 右の **Coincidence** を押します。
26. フレームの中央をホイールかピンチで拡大します。
27. 細く突き出た **Ø6 の軸の円筒面**をクリックします。
28. **Fit All** を押します。
29. 空白を左ドラッグして裏から見ます。
30. 羽根車の裏の中心付近を拡大します。
31. 中心の **Ø6.2 の穴の内壁**をクリックします。
32. **Element 1** は `Fan Frame.1`、**Element 2** は `Impeller.1` であることを確認します。
33. **OK** を押します。

| フレームの正面から | 羽根車の裏から |
|---|---|
| [![フレーム中央の細い軸の側面を選んだ状態](../assets/tutorials/cooling-fan/shaft.jpg)](../assets/tutorials/cooling-fan/shaft.jpg) | [![羽根車中央の止まり穴の内壁を選んだ状態](../assets/tutorials/cooling-fan/rotor-bore.jpg)](../assets/tutorials/cooling-fan/rotor-bore.jpg) |

### 軸方向の位置を決める

1. 画面左下の立方体アイコンの**左上の三角**をクリックします。
2. 上に開く一覧で **Front** をクリックします。
3. 右の **Contact** をクリックします。
4. フレームの中央で、軸の**根元を囲む輪状の平面**をクリックします。外径 24 mm の台の正面です。
5. 空白を左ドラッグして裏側に回ります。
6. 羽根車の軸穴を囲む**平らなリング**をクリックします。穴の底の小さな円は避けます。
7. **OK** を押します。
8. 下部の **Update** を押します。羽根車には **Angle** を追加せず、この2件で回転の自由度を残します。

| 軸の根元の平面 | 羽根車の裏の平面 |
|---|---|
| [![軸の根元にある外径24 mmの段の平面を選択](../assets/tutorials/cooling-fan/shoulder.jpg)](../assets/tutorials/cooling-fan/shoulder.jpg) | [![羽根車の軸穴を囲む外径27 mmの後端を選択](../assets/tutorials/cooling-fan/rotor-seat.jpg)](../assets/tutorials/cooling-fan/rotor-seat.jpg) |

9. 画面左下の立方体アイコンの**左上の三角**をクリックします。
10. 上に開く一覧で **Front** をクリックします。
11. 羽根車が枠の中に入ったことを確認します。
12. ツリーの **Impeller.1** を右クリックします。
13. **Properties** をクリックします。
14. **Position (mm)** が `0, -14, 46` であることを確認します。
15. **Degrees of freedom** が `1` であることを確認します。
16. プロパティを閉じます。

[![7枚の羽根がフレームに収まった状態。手前には羽根車のふたが見える](../assets/tutorials/cooling-fan/rotor-mounted.jpg)](../assets/tutorials/cooling-fan/rotor-mounted.jpg)

軸の根元の段はブラケットから手前へ 6 mm、羽根車の裏から原点までは 8 mm です。したがって羽根車の原点は手前へ 14 mm の位置に来ます。ここでは −Y が手前です。

## ねじを4本取り付ける

### 1本目の向きと仮位置

1. 左上のツリーで **Product** をクリックします。
2. 上部の **Insert** をクリックします。
3. **Existing Component…** を選びます。
4. 作業フォルダで `Socket Screw.watPart` をクリックします。
5. **Open** を押します。
6. ツリーの **Socket Screw.1** をクリックします。
7. 右側の **Manipulation** を開きます。
8. **Motion** をクリックします。
9. **Rotate about X** を選びます。
10. **Angle** の数値欄をクリックします。
11. ⌘A で今の値を選択します。
12. `90` と入力します。
13. Tab を押してプレビューを確認します。

**同じパネルで2回に分けて移動します。** 右へ離した後、手前へ引き出します。

14. **Motion** をクリックします。
15. **Translate ZX** を選びます。
16. **Z** の数値欄をクリックします。
17. ⌘A で今の値を選択します。
18. `46` と入力します。
19. **X** の数値欄をクリックします。
20. ⌘A で今の値を選択します。
21. `62` と入力します。
22. Tab を押してプレビューを確認します。
23. **Motion** をクリックします。
24. **Translate Y** を選びます。
25. **Y** の数値欄をクリックします。
26. ⌘A で今の値を選択します。
27. `-38` と入力します。
28. Tab を押してプレビューを確認します。
29. **OK** をクリックします。
30. **Fit All** を押します。

[![手前右側に六角穴を手前に向けたねじを仮置き。最後に Translate Y が−38 mm](../assets/tutorials/cooling-fan/place-screw.jpg)](../assets/tutorials/cooling-fan/place-screw.jpg)

### 1本目に3つの拘束を付ける

1. 右側の **Coincidence** をクリックします。
2. 正面から見て左上のフレームの穴を拡大します。
3. **濃い色のフレーム側の内壁**をクリックします。奥にある銀色のブラケットの穴とは直径が異なります。
4. **Fit All** を押します。
5. 右に仮置きしたねじを拡大します。
6. 細い軸の**長い円筒面**をクリックします。先端の斜面は避けます。
7. **Element 1** に `Fan Frame.1`、**Element 2** に `Socket Screw.1` が入ったら **OK** を押します。

| フレームの左上の取付穴 | ねじの軸 |
|---|---|
| [![フレームの手前側から Ø4.5 の穴の内壁を選択](../assets/tutorials/cooling-fan/hole.jpg)](../assets/tutorials/cooling-fan/hole.jpg) | [![ねじの Ø4 の軸の側面を選択](../assets/tutorials/cooling-fan/screw-axis.jpg)](../assets/tutorials/cooling-fan/screw-axis.jpg) |

8. **Fit All** を押します。
9. 右側の **Contact** をクリックします。
10. フレームの手前で、四隅の穴を囲む**平らな角枠**をクリックします。
11. 空白を左ドラッグしてねじを裏側から見ます。
12. ねじを拡大します。
13. 頭の下の**軸を囲む輪状の平面**をクリックします。
14. **OK** を押します。

| フレームの手前の平面 | ねじ頭の座面 |
|---|---|
| [![フレーム前面で4穴を囲む面全体を選択](../assets/tutorials/cooling-fan/front-flange.jpg)](../assets/tutorials/cooling-fan/front-flange.jpg) | [![ねじ頭の裏の平面を選択](../assets/tutorials/cooling-fan/screw-seat.jpg)](../assets/tutorials/cooling-fan/screw-seat.jpg) |

15. 画面左下の立方体アイコンの**左上の三角**をクリックします。
16. 上に開く一覧で **Front** をクリックします。
17. ツリーで **Fan Frame.1** の左の三角をクリックして展開します。
18. **Socket Screw.1** の左の三角をクリックして展開します。
19. 右側の **Manipulation** の1つ上の <img src="../assets/icons/assembly-angle.png" alt="" width="24"> **Angle** をクリックします。
20. **Fan Frame.1** の下の **YZ plane** をクリックします。
21. **Socket Screw.1** の下の **YZ plane** をクリックします。
22. パネルの **Type** をクリックします。
23. **Parallel** を選びます。角度の数値欄がグレーになります。**Orientation** は **Automatic** のままです。
24. **OK** を押します。
25. ツリーで **Fan Frame.1** の左の三角をクリックしてたたみます。
26. **Socket Screw.1** の左の三角をクリックしてたたみます。
27. 画面下部の **Update** を押します。

左上の穴にねじが付きます。**Parallel** で六角穴の向きがそろいます。

| 六角穴の向きを決める | 左上に1本目を取付 |
|---|---|
| [![フレームとねじの YZ plane を選び Parallel を指定](../assets/tutorials/cooling-fan/screw-parallel.jpg)](../assets/tutorials/cooling-fan/screw-parallel.jpg) | [![フレームの左上の穴に六角穴付きねじが収まった状態](../assets/tutorials/cooling-fan/screw-installed.jpg)](../assets/tutorials/cooling-fan/screw-installed.jpg) |

### 残り3本の位置

1. 画面左下の立方体アイコンの**左上の三角**をクリックします。
2. 上に開く一覧で **Front** をクリックします。
3. 下表で次に使う穴を確認します。X は右、Z は上です。左上の次は、右上、右下、左下の順です。3本目以降は、手順中の配置名と穴を下表の該当行に読み替えてください。
4. [1本目の向きと仮位置](#1本目の向きと仮位置) の手順1〜30を繰り返します。ファイルは同じ `Socket Screw.watPart` です。ツリーの **Socket Screw.2** を使います。
5. [1本目に3つの拘束を付ける](#1本目に3つの拘束を付ける) の手順1〜7で、**右上**の穴に軸を合わせます。
6. 同じ節の手順8〜14で **Socket Screw.2** の座面を指定します。
7. 同じ節の手順15〜27でフレームと **Socket Screw.2** の **YZ plane** を平行にします。
8. ツリーの **Socket Screw.2** を右クリックします。
9. **Properties** を選びます。
10. **Position (mm)** を下表と照らし合わせます。
11. プロパティを閉じます。
12. **Socket Screw.3** は右下の穴で、この節の手順1〜11を繰り返します。
13. **Socket Screw.4** は左下の穴で、この節の手順1〜11を繰り返します。

| 配置名 | Front から見た穴 | Position (mm) の X, Y, Z |
|---|---|---|
| Socket Screw.1 | 左上 | −35, −25, 81 |
| Socket Screw.2 | 右上 | 35, −25, 81 |
| Socket Screw.3 | 右下 | 35, −25, 11 |
| Socket Screw.4 | 左下 | −35, −25, 11 |

## 拘束を確認して保存する

1. 下部の **Selection** をクリックします。
2. **All** を選びます。
3. **Update** を押します。
4. ツリーの **Constraints** が閉じていたら、左の三角をクリックして展開します。
5. **Fix** 1件、**Coincidence** 6件、**Contact** 6件、**Angle** 5件の計 **18件** があることを確認します。
6. ツリーの **Impeller.1** をクリックします。画面下に **1 DOF** と出れば羽根車は回転できます。
7. **Fan Bracket.1** をクリックします。画面下の表示は **0 DOF** です。
8. **Fan Frame.1** をクリックします。画面下の表示は **0 DOF** です。
9. **Socket Screw.1** をクリックします。画面下の表示は **0 DOF** です。
10. **Socket Screw.2** をクリックします。画面下の表示は **0 DOF** です。
11. **Socket Screw.3** をクリックします。画面下の表示は **0 DOF** です。
12. **Socket Screw.4** をクリックします。画面下の表示は **0 DOF** です。

[![18件の拘束を設定した直後の冷却ファン。各部品に拘束記号が重なって見える](../assets/tutorials/cooling-fan/constraints.jpg)](../assets/tutorials/cooling-fan/constraints.jpg)

13. ツリーの **Constraints** の文字をクリックします。
14. Space キーを押します。記号がまとめて隠れます。
15. **Constraints** の左の三角をクリックして一覧をたたみます。
16. 空白をクリックして選択を解除します。
17. 画面左下の立方体アイコンの**左上の三角**をクリックします。
18. 上に開く一覧で **Front** をクリックします。
19. 空白を左ドラッグして、ブラケットの足とフレームの厚みが見えるように少し上から見下ろします。
20. 左下の **Fit All** で全体を収めます。

**4部品と同じフォルダに保存します。** 移動するときは組立と部品を合わせた5ファイルを一緒に扱います。

21. 画面上部の **File** をクリックします。
22. **Save As…** を選びます。
23. 保存先に作業フォルダを選びます。
24. ファイル名の欄をクリックします。
25. ⌘A で元の名前を選択します。
26. `Cooling Fan Unit.watProduct` と入力します。
27. **Save** をクリックします。
28. **File** をクリックします。
29. **Close** を選びます。
30. **File** をクリックします。
31. **Open…** を選びます。
32. 保存した `Cooling Fan Unit.watProduct` をクリックします。
33. **Open** を押します。
34. 7配置と羽根車の向きを確認します。

## 羽根車を回す

1. 画面下の **Update** を押します。
2. ツリーの **Impeller.1** をクリックします。
3. 右側の **Manipulation** を押します。
4. **With respect to constraints** がオンであることを確認します。
5. **Motion** をクリックします。
6. **Rotate about Y** を選びます。
7. **Angle** の数値欄をクリックします。
8. ⌘A で今の値を選択します。
9. `20` と入力します。
10. Tab を押してプレビューを確認します。
11. **Cancel** を押して元の角度に戻します。

組立では軸が Y 方向に通っています。プレビューで羽根車だけが回り、軸方向の位置とフレームやねじの位置は保たれます。

<details>
<summary>角度の変更を残す場合</summary>

1. 上の手順1〜10を繰り返します。
2. **OK** を押します。
3. **File** をクリックします。
4. **Save** を選びます。

</details>

[![With respect to constraints をオンにして Impeller.1 を Y 軸回りに20度回したプレビュー](../assets/tutorials/cooling-fan/rotate.jpg)](../assets/tutorials/cooling-fan/rotate.jpg)

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| 入力後も部品が横に離れている | 拘束パネルの **OK** を押した後、下部の渦巻きの **Update** を押します。 |
| フレームが反対側に付く | **Contact.1** をダブルクリックして、**Element 1** をブラケットの足側の垂直面に、**Element 2** をフレームの支持腕が見える背面に指定し直します。**OK** → **Update** で確認します。 |
| 複数の面が重なって選べない | 空白を左ドラッグし、目的の面が手前に来るように回します。辺を拾うときは下部の **Selection** を **Face** にします。 |
| 羽根車が回らない | **Impeller.1** が選ばれていること、**Rotate about Y** を使っていることを確認します。余分な Fix や Angle を追加した場合は、その行を右クリックして **Deactivate** → **Update** と進めます。 |
| ファイルを開き直すと赤い「！」が付く | 移動した部品の行を右クリックし、**Relink…** で元のファイルを選び直して **Update** します。 |

## 練習問題

フレームの軸は羽根車の止まり穴の底に当たるでしょうか。フレームの背面を基準に、軸の先端までが 19 mm、台の正面までが 6 mm、羽根車の穴の深さは 14 mm です。

<details>
<summary>答えと考え方</summary>

穴の中へ入るのは台から出ている `19 − 6 = 13 mm` です。穴の底との間には `14 − 13 = 1 mm` の隙間があります。半径方向にも `(6.2 − 6) ÷ 2 = 0.1 mm` の隙間があります。これらは部品寸法から求めた値です。拘束が解けたことだけでは部品同士の干渉は判定できません。

</details>

[← A01 ボルトの組立](product-bolted-plate.md) · [組立の操作マニュアル](../manual/assembly.md) · [S01 片持ち梁の曲げ →](analysis-cantilever.md)

[WATCADの導入](../../README.md#初回ビルド) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
