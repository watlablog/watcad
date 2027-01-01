[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# A02　冷却ファンを組み立てる ｜ Cooling Fan Unit

**応用 · Assembly Design**　ブラケットに角形フレームを取り付け、羽根車を軸に通し、4本のねじで組み立てます。最後に **Manipulation** で羽根車だけが回ることを確かめます。

[![組立後の Cooling Fan Unit。ブラケット、フレーム、羽根車、同じねじ4本の計7配置](../assets/tutorials/cooling-fan/complete.jpg)](../assets/tutorials/cooling-fan/complete.jpg)

[部品の準備](#白紙から始める準備) · [組立開始](#組立を始める) · [仮配置](#フレームを立てて横に仮置きする) · [フレーム](#フレームの位置と向きを決める) · [羽根車](#羽根車を取り付ける) · [ねじ](#ねじを4本取り付ける) · [保存](#拘束を確認して保存する) · [回転](#羽根車を回す)

## 白紙から始める準備

1. 空の作業フォルダを用意します。
2. 下表の上から順に部品を作り、4ファイルを同じフォルダに保存します。ねじは1ファイルで足ります。

部品を保存済みなら [組立を始める](#組立を始める) に進みます。完成品を先に試す場合は、同梱サンプルでも [羽根車を回す](#羽根車を回す) 手順を試せます。

完成例は **Help → Samples → Products → Cooling Fan Unit** で開けます。

| 作り方 | 保存するファイル | 組立で使う部分 |
|---|---|---|
| [P06 L字ブラケット](part-fan-bracket.md) | `Fan Bracket.watPart` | 中央の Ø74 の開口、立ち上がりの前面 |
| [P07 ファンフレーム](part-fan-frame.md) | `Fan Frame.watPart` | 内径 Ø74、軸径 Ø6、四隅の Ø4.5 の穴 |
| [P08 羽根車](part-impeller.md) | `Impeller.watPart` | 裏の Ø6.2 の止まり穴と、周りの平面 |
| [P09 六角穴付きねじ](part-socket-screw.md) | `Socket Screw.watPart` | 軸径 Ø4、頭の下の座面 |

長さは mm です。画像はクリックすると拡大できます。部品の加工順で面番号が変わることがあります。**部品名、位置、オレンジに変わる面の形**を画像と比べて選んでください。

## 組立を始める

1. **File → New Product** を選びます。ツリーには **Product** の1行だけが表示されます。
2. **Product** を選び **Insert → Existing Component…** で `Fan Bracket.watPart` を挿入します。
3. ツリーに増えた **Fan Bracket.1** の行をクリックします。
4. 右側の一番上にある碇の <img src="../assets/icons/assembly-fix.png" alt="" width="24"> **Fix** をクリックします。**Constraints** の下に **Fix.1** ができます。
5. 下部の **Assembly Design** の隣にある渦巻きの <img src="../assets/icons/assembly-update.png" alt="" width="24"> **Update** を押します。固定するのはこのブラケットだけです。
6. 左下の立方体アイコンの三角から **Front** を選びます。
7. 空白を左ドラッグして、足の長穴が見える程度に傾けます。X が右、Z が上、ブラケットの足が手前になる向きです。

[![中央の開口と下の長穴が見える向き。Fix.1 を適用したブラケット](../assets/tutorials/cooling-fan/bracket.jpg)](../assets/tutorials/cooling-fan/bracket.jpg)

## フレームを立てて横に仮置きする

1. **Product** を選び **Insert → Existing Component…** で `Fan Frame.watPart` を挿入します。最初はフレームがブラケットの足と重なります。
2. **Fan Frame.1** を選び、右端の十字矢印 <img src="../assets/icons/assembly-manipulation.png" alt="Manipulation" width="24"> **Manipulation** を開きます。**With respect to constraints** はオンです。
3. **Motion** を **Rotate about X** にして **Angle** を `90` にします。

フレームが立ち、軸が手前に向きます。まだ **OK** は押しません。

| 挿入した直後 | X 軸回りに +90° |
|---|---|
| [![ブラケットの足に重なるフレーム](../assets/tutorials/cooling-fan/insert-frame.jpg)](../assets/tutorials/cooling-fan/insert-frame.jpg) | [![Rotate about X に90度を入力し、フレームを立てた状態](../assets/tutorials/cooling-fan/rotate-frame.jpg)](../assets/tutorials/cooling-fan/rotate-frame.jpg) |

4. **Motion** を **Translate ZX** に切り替え、**Z** を `46`、**X** を `106` にします。フレームが右側に離れたら **OK** を押します。

**Translate ZX** の上の欄は Z、下の欄は X です。直前の回転は保持されます。

[![Z に46、X に106。フレームがブラケットの右側に離れている](../assets/tutorials/cooling-fan/place-frame.jpg)](../assets/tutorials/cooling-fan/place-frame.jpg)

ブラケットの穴中心は底から 46 mm です。X の 106 mm は両方の部品を選びやすくするための仮の移動量です。次の **Update** でフレームは中央に移ります。

## フレームの位置と向きを決める

### 開口の中心をそろえる

ここからは面を順に選びます。⌘ キーを押す必要はありません。

1. 右の碇のすぐ下の <img src="../assets/icons/assembly-coincidence.png" alt="" width="24"> **Coincidence** をクリックします。
2. ブラケットの大きな開口で、厚さ 3 mm の板を貫く**円筒状の内壁**をクリックします。**Element 1** が `Fan Bracket.1` になります。
3. フレームの大きな開口の**奥まで続く内壁**をクリックします。入口の浅い段は Ø76、奥の壁が Ø74 です。
4. オレンジが奥まで広がり、**Element 2** が `Fan Frame.1` であることを確認します。
5. **Orientation** は **Automatic** のまま **OK** を押します。フレームはまだ右側にあります。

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

1. ツリーで **Fan Bracket.1** と **Fan Frame.1** を展開します。
2. 右側の **Angle** を開き、ブラケットの **YZ plane**、フレームの **YZ plane** の順に選びます。
3. **Type** は **Parallel**、**Orientation** は **Automatic** のまま **OK** を押し、下部の **Update** で 3 つの拘束を反映します。
4. **Front** から少し傾けて4つの穴が重なることを確認します。**Fan Frame.1** を右クリックし **Properties** で **Position (mm)** が `0, 0, 46`、**Degrees of freedom** が `0` なら閉じます。

| YZ plane を2枚選んで Parallel | Update 後 |
|---|---|
| [![Angle の Type を Parallel にして YZ 平面を2枚選択](../assets/tutorials/cooling-fan/parallel.jpg)](../assets/tutorials/cooling-fan/parallel.jpg) | [![フレームがブラケットの前に取り付き、中央の軸が手前を向く](../assets/tutorials/cooling-fan/frame-mounted.jpg)](../assets/tutorials/cooling-fan/frame-mounted.jpg) |

## 羽根車を取り付ける

### 裏の穴に軸を通す

1. **Product** を選び、**Insert → Existing Component…** で `Impeller.watPart` を挿入します。
2. **Impeller.1** を選び **Manipulation** を開きます。**Motion** の **Rotate about X** で **Angle** を `90` にします。
3. 同じパネルで **Translate ZX** に切り替え、**Z** を `46`、**X** を `106` にして **OK** を押します。羽根車の中央のふたが手前、軸穴が奥を向きます。

[![羽根車がフレームの右側に並んだ状態。Translate ZX は Z が46、X が106](../assets/tutorials/cooling-fan/place-rotor.jpg)](../assets/tutorials/cooling-fan/place-rotor.jpg)

4. 右の **Coincidence** を押します。
5. フレームの中央をホイールかピンチで拡大します。
6. 細く突き出た **Ø6 の軸の円筒面**をクリックします。
7. 空白を左ドラッグして裏から見ます。
8. 羽根車の裏の中心付近を拡大します。
9. 中心の **Ø6.2 の穴の内壁**をクリックします。
10. **Element 1** は `Fan Frame.1`、**Element 2** は `Impeller.1` であることを確認します。
11. **OK** を押します。

| フレームの正面から | 羽根車の裏から |
|---|---|
| [![フレーム中央の細い軸の側面を選んだ状態](../assets/tutorials/cooling-fan/shaft.jpg)](../assets/tutorials/cooling-fan/shaft.jpg) | [![羽根車中央の止まり穴の内壁を選んだ状態](../assets/tutorials/cooling-fan/rotor-bore.jpg)](../assets/tutorials/cooling-fan/rotor-bore.jpg) |

### 軸方向の位置を決める

1. 標準視点の **Front** を選びます。
2. 右の **Contact** をクリックします。
3. フレームの中央で、軸の**根元を囲む輪状の平面**をクリックします。外径 24 mm の台の正面です。
4. 空白を左ドラッグして裏側に回ります。
5. 羽根車の軸穴を囲む**平らなリング**をクリックします。穴の底の小さな円は避けます。
6. **OK** を押します。
7. 下部の **Update** を押します。羽根車には **Angle** を追加せず、この2件で回転の自由度を残します。

| 軸の根元の平面 | 羽根車の裏の平面 |
|---|---|
| [![軸の根元にある外径24 mmの段の平面を選択](../assets/tutorials/cooling-fan/shoulder.jpg)](../assets/tutorials/cooling-fan/shoulder.jpg) | [![羽根車の軸穴を囲む外径27 mmの後端を選択](../assets/tutorials/cooling-fan/rotor-seat.jpg)](../assets/tutorials/cooling-fan/rotor-seat.jpg) |

8. **Front** で羽根車が枠の中に収まることを確認します。
9. ツリーの **Impeller.1** から **Properties** を開き、**Position (mm)** が `0, -14, 46`、**Degrees of freedom** が `1` なら閉じます。

[![7枚の羽根がフレームに収まった状態。手前には羽根車のふたが見える](../assets/tutorials/cooling-fan/rotor-mounted.jpg)](../assets/tutorials/cooling-fan/rotor-mounted.jpg)

軸の根元の段はブラケットから手前へ 6 mm、羽根車の裏から原点までは 8 mm です。したがって羽根車の原点は手前へ 14 mm の位置に来ます。ここでは −Y が手前です。

## ねじを4本取り付ける

### 1本目の向きと仮位置

1. **Product** を選び、**Insert → Existing Component…** から `Socket Screw.watPart` を挿入します。
2. **Socket Screw.1** を選び **Manipulation** を開きます。**Rotate about X** で **Angle** を `90` にします。
3. 同じパネルで **Translate ZX** を選び **Z** を `46`、**X** を `62` にして右側へ離します。
4. **Translate Y** で **Y** を `-38` にして手前へ引き出し、**OK** を押します。

[![手前右側に六角穴を手前に向けたねじを仮置き。最後に Translate Y が−38 mm](../assets/tutorials/cooling-fan/place-screw.jpg)](../assets/tutorials/cooling-fan/place-screw.jpg)

### 1本目に3つの拘束を付ける

1. 右側の **Coincidence** をクリックします。
2. 正面から見て左上のフレームの穴を拡大します。
3. **濃い色のフレーム側の内壁**をクリックします。奥にある銀色のブラケットの穴とは直径が異なります。
4. 右に仮置きしたねじを拡大します。
5. 細い軸の**長い円筒面**をクリックします。先端の斜面は避けます。
6. **Element 1** に `Fan Frame.1`、**Element 2** に `Socket Screw.1` が入ったら **OK** を押します。

| フレームの左上の取付穴 | ねじの軸 |
|---|---|
| [![フレームの手前側から Ø4.5 の穴の内壁を選択](../assets/tutorials/cooling-fan/hole.jpg)](../assets/tutorials/cooling-fan/hole.jpg) | [![ねじの Ø4 の軸の側面を選択](../assets/tutorials/cooling-fan/screw-axis.jpg)](../assets/tutorials/cooling-fan/screw-axis.jpg) |

7. 右側の **Contact** をクリックします。
8. フレームの手前で、四隅の穴を囲む**平らな角枠**をクリックします。
9. 空白を左ドラッグしてねじを裏側から見ます。
10. ねじを拡大します。
11. 頭の下の**軸を囲む輪状の平面**をクリックします。
12. **OK** を押します。

| フレームの手前の平面 | ねじ頭の座面 |
|---|---|
| [![フレーム前面で4穴を囲む面全体を選択](../assets/tutorials/cooling-fan/front-flange.jpg)](../assets/tutorials/cooling-fan/front-flange.jpg) | [![ねじ頭の裏の平面を選択](../assets/tutorials/cooling-fan/screw-seat.jpg)](../assets/tutorials/cooling-fan/screw-seat.jpg) |

13. **Front** に戻し、ツリーの **Fan Frame.1** と **Socket Screw.1** を展開します。
14. 右側の <img src="../assets/icons/assembly-angle.png" alt="Angle" width="24"> **Angle** を開き、フレームの **YZ plane**、ねじの **YZ plane** の順に選びます。
15. **Type** は **Parallel**、**Orientation** は **Automatic** にして **OK** を押し、**Update** を押します。

左上の穴にねじが付きます。**Parallel** で六角穴の向きがそろいます。

| 六角穴の向きを決める | 左上に1本目を取付 |
|---|---|
| [![フレームとねじの YZ plane を選び Parallel を指定](../assets/tutorials/cooling-fan/screw-parallel.jpg)](../assets/tutorials/cooling-fan/screw-parallel.jpg) | [![フレームの左上の穴に六角穴付きねじが収まった状態](../assets/tutorials/cooling-fan/screw-installed.jpg)](../assets/tutorials/cooling-fan/screw-installed.jpg) |

### 残り3本の位置

1. **Front** で空き穴を確認します。X が右、Z が上です。
2. `Socket Screw.watPart` をもう一度挿入し、[1本目と同じ向きに仮置き](#1本目の向きと仮位置)します。
3. **Socket Screw.2** に、今度は **右上** の穴を使って[同じ3つの拘束](#1本目に3つの拘束を付ける)を付けます。**Update** を押し、ねじを右クリックして **Properties** の **Position (mm)** を下表と照合します。
4. **Socket Screw.3** は右下、**Socket Screw.4** は左下で挿入から確認までを繰り返します。

| 配置名 | Front から見た穴 | Position (mm) の X, Y, Z |
|---|---|---|
| Socket Screw.1 | 左上 | −35, −25, 81 |
| Socket Screw.2 | 右上 | 35, −25, 81 |
| Socket Screw.3 | 右下 | 35, −25, 11 |
| Socket Screw.4 | 左下 | −35, −25, 11 |

## 拘束を確認して保存する

1. **Update** を押して **Constraints** を展開します。**Fix** 1 件、**Coincidence** 6 件、**Contact** 6 件、**Angle** 5 件の計 **18 件** を確認します。
2. ツリーの部品を1つずつクリックし、画面下の自由度を確認します。**Impeller.1** だけが **1 DOF**、ブラケット、フレーム、ねじ4本はそれぞれ **0 DOF** です。

[![18件の拘束を設定した直後の冷却ファン。各部品に拘束記号が重なって見える](../assets/tutorials/cooling-fan/constraints.jpg)](../assets/tutorials/cooling-fan/constraints.jpg)

3. ツリーの **Constraints** を選び、Space で記号をまとめて隠します。
4. 空白で選択を外し、**Front** から少し上へ回してブラケットの足とフレームの厚さを確認します。

**4部品と同じフォルダに保存します。** 移動するときは組立と部品を合わせた5ファイルを一緒に扱います。

5. **File → Save As…** を選び、作業フォルダに `Cooling Fan Unit.watProduct` として保存します。
6. **File → Close** で閉じ、**File → Open…** で組立を開き直して、7配置と羽根車の向きを確認します。

## 羽根車を回す

1. **Update** を押し、**Impeller.1** を選んで **Manipulation** を開きます。
2. **With respect to constraints** をオンにし、**Motion** で **Rotate about Y** を選びます。
3. **Angle** を `20` にしてプレビューを確認します。**Cancel** で元の角度に戻します。

組立では軸が Y 方向に通っています。プレビューで羽根車だけが回り、軸方向の位置とフレームやねじの位置は保たれます。

変更を残す場合は **OK** で確定して **File → Save** を選びます。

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

**回転中の羽根の速さを知りたいときは**、[S04 斜め軸ファン](simulation-inclined-fan.md) に進みます。開発版の **Simulation → Inclined Fan** では、この組立を傾けた状態で羽根車を回し、羽根上の点の速度と加速度を読み取ります。

[← A01 ボルトの組立](product-bolted-plate.md) · [組立の操作マニュアル](../manual/assembly.md) · [S01 片持ち梁の曲げ →](analysis-cantilever.md)

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
