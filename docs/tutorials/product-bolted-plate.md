[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)

# A01　4穴プレートにボルトを取り付ける ｜ Bolted Plate

**初級 · Assembly Design**　WATCAD の白紙画面から始めます。**Help → Samples** で板とボルトを開き、**ツリーの最上段をコピーして、新しい Product に貼り付けます。** 部品を作図したり、先に保存したりする必要はありません。

ボルトは1回コピーして4か所に配置します。プレートを固定し、穴と軸を合わせ、頭の座面を板に当てたら、組立を `Assembly.watProduct` として保存します。最後に、**完成した Product も同じ操作で別の Product に配置**してみましょう。

[![組み立てたプレートと4本のボルト。左の Constraints に固定1件と軸合わせ・接触の4組が並ぶ](../assets/tutorials/bolted-plate/complete.jpg)](../assets/tutorials/bolted-plate/complete.jpg)

[サンプルを開く](#サンプルから板とボルトを開く) · [コピーと貼り付け](#組立を始める) · [仮配置](#1本目を反転して板から離す) · [軸合わせ](#穴と軸を合わせる) · [接触](#頭の座面を当てる) · [残りの3本](#残りの3本を取り付ける) · [保存](#保存して開き直す) · [組立ごと貼り付ける](#完成した組立を別の-product-に貼り付ける)

すでに部品ファイルがある方は [保存済みファイルから挿入する方法](#保存済みファイルから挿入する) も使えます。

## サンプルから板とボルトを開く

1. WATCAD を起動し、メニューの **Help → Samples** を選びます。
2. **Parts** の **Four-Hole Plate** の画像をクリックします。左上のツリーの最上段に **Plate** と表示されます。
3. もう一度 **Help → Samples** を開き、**Parts** の **Simple Bolt** をクリックします。今度は **Bolt** が開きます。
4. 画面上部のタブで板とボルトを切り替えてみましょう。両方とも開いたままにします。

| Four-Hole Plate の最上段は **Plate** | Simple Bolt の最上段は **Bolt** |
|---|---|
| [![左上のツリーで XY plane の上にある Plate](../assets/tutorials/four-hole-plate/complete.jpg)](../assets/tutorials/four-hole-plate/complete.jpg) | [![左上のツリーで XY plane の上にある Bolt](../assets/tutorials/simple-bolt/complete.jpg)](../assets/tutorials/simple-bolt/complete.jpg) |
| 100 × 60 × 10 mm の板に直径 6 mm の貫通穴が4つ | 全長 20 mm、軸径 5.7 mm。下側の頭は直径 10 mm、厚さ 4 mm |

> [!TIP]
> [サンプル一覧の見方](../manual/samples.md)　**Parts** には組み立てる前の部品があります。**Products → Bolted Plate** は完成見本です。サンプルは開くたびに独立したコピーになるので、ボルトは1回だけ開きます。

## 組立を始める

**コピー元の最上段 → Copy → 貼り付け先の Product → Paste** が基本操作です。以下では Mac の **⌘C** と **⌘V** を使います。Ctrl キーを使う環境では **Ctrl+C** と **Ctrl+V**、メニューでは **Edit → Copy** と **Edit → Paste** です。

| コピー元のツリー最上段 | 貼り付け先 | 追加されるもの |
|---|---|---|
| 部品の **Plate** | 新規組立の **Product** | 板1枚 `Plate.1` |
| 部品の **Bolt** | 同じ組立の **Product** | 貼り付けるたびにボルト1本 `Bolt.1` 〜 `Bolt.4` |
| 完成した組立の **Assembly** | 別の組立の **Product** | 板とボルトをまとめた子組立 `Assembly.1` |

1. **File → New Product** を選びます。**Assembly Design** に切り替わり、左上に **Product** が1行だけ現れます。
2. `Plate.watPart` のタブに切り替え、ツリー最上段の **Plate** をクリックして **⌘C** を押します。`PartBody` を選ぶと [Body のコピー](../manual/body-copy.md) になります。
3. `Product.watProduct` のタブに戻り、ツリー最上段の **Product** をクリックして **⌘V** を押します。
4. **Product** の下に **Plate (Plate.1)** が現れたことを確認します。括弧内の **Plate.1** は、この組立の中での配置名です。

| 新規 Product | プレートを1枚挿入 |
|---|---|
| [![部品をまだ挿入していない Product のツリー](../assets/tutorials/bolted-plate/new-product.jpg)](../assets/tutorials/bolted-plate/new-product.jpg) | [![最初の配置 Plate.1 を選択した状態](../assets/tutorials/bolted-plate/insert-plate.jpg)](../assets/tutorials/bolted-plate/insert-plate.jpg) |

## プレートを固定する

1. ツリーの **Plate (Plate.1)** をクリックします。
2. 右端の組立ツールの一番上にある碇の <img src="../assets/icons/assembly-fix.png" alt="" width="24"> **Fix** をクリックします。ツリーの **Constraints** に **Fix.1** が入ります。
3. 画面下部で **Assembly Design** の右にある渦巻きの <img src="../assets/icons/assembly-update.png" alt="" width="24"> **Update** をクリックします。これでプレートの位置と向きが決まります。

[![固定が適用されたプレート。中央に碇の記号、ツリーに Fix.1](../assets/tutorials/bolted-plate/fixed.jpg)](../assets/tutorials/bolted-plate/fixed.jpg)

**Update を押すタイミング**　拘束を作ると、下部の渦巻きが黄色になります。板を固定した後は、ボルト1本につき **Coincidence** と **Contact** を続けて登録してから、まとめて **Update** を押します。

## 1本目を反転して板から離す

1. `Bolt.watPart` のタブに切り替え、ツリー最上段の **Bolt** をクリックして **⌘C** を押します。
2. 組立のタブに戻り、ツリー最上段の **Product** をクリックして **⌘V** を1回押します。**Bolt (Bolt.1)** が板の角に重なり、太い頭が下を向いています。

### ボルトを仮配置する

1. ツリーの **Bolt.1** を選んで右側の十字矢印 <img src="../assets/icons/assembly-manipulation.png" alt="Manipulation" width="24"> **Manipulation** を開きます。**With respect to constraints** はオンのままです。
2. **Motion** を **Rotate about X** にし、**Angle** に `180` を指定します。細い軸が下を向いたら、同じパネルで移動を続けます。
3. **Translate X** で X を `-18`、次に **Translate Z** で Z を `24` にします。ボルトが板の横に離れたら **OK** を押します。

| 挿入した直後 | 回転と移動を順に入力 |
|---|---|
| [![左手前の板の角に頭が下を向いたボルトが追加された状態](../assets/tutorials/bolted-plate/insert-bolt.jpg)](../assets/tutorials/bolted-plate/insert-bolt.jpg) | [![Rotate about X の180度、Translate X の−18 mmに続けて Translate Z に24 mmを入力](../assets/tutorials/bolted-plate/manipulation.jpg)](../assets/tutorials/bolted-plate/manipulation.jpg) |

**Motion** を変えるたびに直前の移動が引き継がれます。ここでの X、Z の移動量は面を選びやすくするための仮の値です。取付位置は次の2つの拘束で決まります。

## 穴と軸を合わせる

1. 右の碇のすぐ下の <img src="../assets/icons/assembly-coincidence.png" alt="" width="24"> **Coincidence** をクリックします。
2. 空白を左ドラッグして、左手前の穴の中が見える向きにします。
3. ホイールかピンチで X = 10、Y = 10 mm の穴を拡大します。
4. 穴の中の**円筒の壁**をクリックします。**Element 1** に `Plate.1` の面が入ります。
5. ボルトの**細い軸の側面**をクリックします。**Element 2** に `Bolt.1` の面が入り、両方の円筒面がオレンジになります。
6. **Orientation** は **Automatic** のまま **OK** を押します。ツリーに **Coincidence.1** が追加されます。まだボルトは板から離れています。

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

6. 下部の **Update** を押します。頭が板に着き、軸が穴を貫通します。
7. **Bolt.1** を右クリックして **Properties** を開き、**Position (mm)** が `10, 10, 14`、**Degrees of freedom** が `1` と確認して閉じます。

Z = 14 は、ボルトの原点である頭の上面の高さです。残った自由度はボルト自身の軸を中心にした回転です。

[![最初の穴に座ったボルト。座面とプレートの間に隙間がない](../assets/tutorials/bolted-plate/seated.jpg)](../assets/tutorials/bolted-plate/seated.jpg)

## 残りの3本を取り付ける

1. 左下の立方体アイコンを展開して **Top** を選び、下表の空いている穴を確認します。X は右、Y は上です。
2. **Isometric** に戻し、ツリー最上段の **Product** をクリックして **⌘V** を1回押します。先ほどコピーした **Bolt** が **Bolt.2** として追加されます。[1本目と同じように反転・仮配置](#ボルトを仮配置する)します。
3. **Bolt.2** は左上の穴で[軸を合わせ](#穴と軸を合わせる)、[座面を当て](#頭の座面を当てる)て **Update** を押します。**Properties** で下表の位置と比べます。
4. **Product → ⌘V** で1本ずつ追加し、**Bolt.3** は右下、**Bolt.4** は右上の穴で仮配置から更新までを繰り返します。

> [!TIP]
> **3本をまとめて仮配置した場合**は、**Coincidence** をダブルクリックすると連続入力できます。穴と軸を1組ずつ選び、毎回 **OK** で確定します。3組目を確定したら **Esc** で終了します。次に **Contact** も同じ手順で3組の座面を指定し、連続入力を終了して **Update** を押します。すでに1本ずつ拘束を付けた場合は、この操作は不要です。

**4本とも同じ部品を参照します。** 部品の形状は共通で、組立での位置と拘束は1本ごとに設定できます。途中で別の部品をコピーした場合は、**Bolt** タブの最上段をもう一度コピーします。

| 配置名 | Top での位置 | 穴の中心 X, Y (mm) | Update 後の Position (mm) |
|---|---|---|---|
| Bolt.1 | 左下 | 10, 10 | 10, 10, 14 |
| Bolt.2 | 左上 | 10, 50 | 10, 50, 14 |
| Bolt.3 | 右下 | 90, 10 | 90, 10, 14 |
| Bolt.4 | 右上 | 90, 50 | 90, 50, 14 |

## 保存して開き直す

1. ツリーの **Constraints** を開き、**Fix** 1 件、**Coincidence** と **Contact** 各 4 件の計 9 件を確認します。
2. **Isometric** で全体を見て **Update** を押し、赤い「！」が出ていないことを確認します。
3. 組立のタブで **File → Save** を選びます。**Save Referenced Documents** が表示されたら、板とボルトの名前を確認して **Save** を押します。
4. 保存先を聞かれた部品は、同じ作業フォルダに `Plate.watPart`、`Bolt.watPart` として保存します。ボルトの保存は1回です。すでに保存済みで変更のない部品は、この手順を飛ばせます。
5. 組立の保存先に同じフォルダを選び、`Assembly.watProduct` として保存します。別の場所へ渡すときは、3ファイルを一緒に移してください。
6. **File → Close** で組立を閉じ、**File → Open…** で保存した `Assembly.watProduct` を開きます。

**ボルトが4本とも残っていれば成功です。** 裏側から軸の先端も確認します。

7. ツリーの **Constraints** を選んで Space で記号を隠します。空白の左ドラッグで裏を見ると、軸が4か所とも **6 mm** 出ています。
8. もう一度 **Constraints** を選んで Space で記号を表示します。

[![裏面から見た4本のボルト。座面から16 mmの軸が板厚10 mmを貫く](../assets/tutorials/bolted-plate/underside.jpg)](../assets/tutorials/bolted-plate/underside.jpg)

[![組立では軸を下に向け、座面から突き出る長さ16 mmのうち10 mmを穴に入れる](../assets/tutorials/simple-bolt/dimensions.svg)](../assets/tutorials/simple-bolt/dimensions.svg)

## 完成した組立を別の Product に貼り付ける

今度は、板とボルトの位置関係を保ったまま、5点をまとめて別の組立に入れます。親の組立から見たこのひとまとまりを**子組立（サブアセンブリ）**と呼びます。

1. 開き直した `Assembly.watProduct` のツリー最上段 **Assembly** だけをクリックして **⌘C** を押します。右クリックの **Copy** も使えます。
2. **File → New Product** でもう1つ組立を作ります。
3. 新しい組立のツリー最上段 **Product** をクリックして **⌘V** を押します。
4. **Assembly (Assembly.1)** の左の三角を押して展開します。下のように板1枚とボルト4本が入っていれば成功です。

```text
Product
└─ Assembly (Assembly.1)
   ├─ Plate (Plate.1)
   ├─ Bolt (Bolt.1)
   ├─ Bolt (Bolt.2)
   ├─ Bolt (Bolt.3)
   └─ Bolt (Bolt.4)
```

5. **Assembly.1** を選んで **Manipulation** を開き、**Motion** を **Translate X** にします。X に `15` mm を入力し、板と4本のボルトが一緒に動くことを確認します。**Cancel** で元の位置に戻します。

親は `Assembly.watProduct` を参照します。板とボルトを結ぶ9件の拘束は子組立に残ります。編集するときは **Assembly.1** をダブルクリックし、子組立のタブで変更します。親のタブに戻ったら **Update** を押します。

> [!NOTE]
> 未保存の Product もコピーできます。親を保存するときに、未保存の部品と子組立の保存先を順に指定します。自分自身や、自分を含む組立は貼り付けられません。

## 保存済みファイルから挿入する

**Insert → Existing Component…** は、ディスクに保存してある **部品（`.watPart`）や組立（`.watProduct`）** をファイル選択画面から挿入するコマンドです。元のファイルをタブで開いておく必要はありません。すでに貼り付けた部品をここで再び挿入すると、配置が1つ増えます。

自作の [P01 4穴プレート](../manual/tutorial.md) と [P02 簡易ボルト](part-simple-bolt.md) を使う場合は、板厚を 10 mm に戻してから次の手順で始めます。

1. **File → New Product** を選び、ツリー最上段の **Product** をクリックします。
2. **Insert → Existing Component…** を選び、`Plate.watPart` を開きます。[プレートを固定する](#プレートを固定する) の手順で **Fix** と **Update** を実行します。
3. **Product** を選び直し、**Insert → Existing Component…** で `Bolt.watPart` を開きます。[ボルトを仮配置する](#ボルトを仮配置する) から先へ進みます。
4. 2〜4本目も **Insert → Existing Component…** で同じ `Bolt.watPart` を1本ずつ挿入します。途中から **⌘V** を使う場合は、先に **Bolt.1** をダブルクリックして部品タブを開き、ツリー最上段の **Bolt** をコピーします。

完成した組立を挿入する場合も同じです。新しい **Product** を選び、**Insert → Existing Component…** で `Assembly.watProduct` を開くと、[組立ごと貼り付けた場合](#完成した組立を別の-product-に貼り付ける)と同じ階層になります。

## 困ったとき

| 症状 | 確認と直し方 |
|---|---|
| **Paste** が選べない | 部品タブで **Plate** または **Bolt** の最上段だけを選んでコピーし、組立タブで **Product** を選び直します。 |
| 拘束を作ったのに部品が動かない | **OK** で定義を閉じてから、画面下部の **Update** を押します。 |
| 頭と板の間に隙間ができた | **Contact.1** をダブルクリックします。**Element 2** をクリックし、頭の下の輪状の座面を選び直して **OK** → **Update** を押します。 |
| 前のボルトを選んでしまう | **Clear** で欄を空にし、先に板、次に板から離れたボルトを選びます。欄の部品名も確認します。 |
| 開き直したら赤い「！」が付いた | 部品のファイル名や場所を変えた場合は対象行を右クリックし、**Relink…** で元の部品ファイルを選んで **Update** を押します。 |

## 練習問題

プレートの厚さを 10 mm から 12 mm にすると、ボルトの頭の上面の高さと、裏に出る軸の長さはそれぞれいくつになりますか。

<details>
<summary>答えと確認方法</summary>

**頭の上面は Z = 16 mm、裏に出る長さは 4 mm** です。座面は板の上面に接しているので `12 + 4 = 16` mm、座面から軸の先までは 16 mm なので `16 − 12 = 4` mm です。

1. `Assembly.watProduct` のタブに戻ります。**Plate.1** をダブルクリックし、部品タブで **Pad.1** の **Length** を `12` に変更して **OK** を押します。
2. 組立タブに戻り **Update** を押します。**Bolt.1** の **Properties** で **Position (mm)** が `10, 10, 16`、自由度が `1` のままか確認します。
3. プレートのタブで **Edit → Undo** を使って板厚を 10 mm に戻し、組立で再び **Update** を押します。

</details>

[← P09 六角穴付きねじ](part-socket-screw.md) · [P02 簡易ボルト](part-simple-bolt.md) · [組立の操作マニュアル](../manual/assembly.md) · [A02 冷却ファン →](product-cooling-fan.md)

[WATCADの導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [操作マニュアル](../README.md)
