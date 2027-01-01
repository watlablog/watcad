[← Python Console とコード履歴](python.md) · [操作マニュアル](../README.md) · [WATCAD の導入](../../README.md#インストール)

# Python Script Editor で技術計算をする

**Tools > Python Script Editor** で、WATCAD 本体に一時コードのタブを開きます。白紙からでも NumPy、SciPy、Matplotlib で計算できます。部品の寸法や材料、組立の重心、解析結果を読み取り、設計を変更したときにも同じ計算で比較できます。

本体のタブは**スクリプトごとに 1 つ**です。タブ内の **Editor** でコードを書き、**Output** でグラフや数値表を大きく表示します。実行しても画面は切り替わりません。**Return to Document** で参照元の文書に戻れます。

- [チュートリアル　片持ち梁の理論たわみと FEM を比較する](../tutorials/python-cantilever.md)
- [計算とグラフの例](#1-ばねと質量から固有振動数を求める)
- [複数の図を見比べる](#複数の図を見比べる)
- [文書のツリーに保存する](#文書のツリーに保存する)
- [モデルの値を読み取る](#モデルの値を読み取る)
- [解析結果を調べる](#解析結果を調べる)
- [グラフと数値表を残す](#グラフと数値表を残す)
- [計算結果をレポートに載せる](#計算結果をレポートに載せる)
- [フォルダの整理とコピー](#フォルダの整理とコピー)
- [ファイルの保存先を決める](#ファイルの保存先を決める)
- [作図用の Python Console](python.md)

> [!WARNING]
> スクリプトは利用者の権限でファイルの読書き、ネットワーク通信、外部プログラムの起動ができます。**Run Once** を押す前にコードと **Working Folder** を確認し、信頼できるコードだけを実行してください。**Stop** で停止しても、すでに上書きされたファイルは元に戻りません。

## 1. ばねと質量から固有振動数を求める

1. **Tools > Python Script Editor** を開きます。
2. **Editor** のコード欄に次の例を入力します。ばね定数は 1,000 N/m、質量は 2 kg です。

```python
import numpy as np

m = 2.0
k = 1000.0
f = np.sqrt(k / m) / (2 * np.pi)
print(f"Natural frequency = {f:.3f} Hz")
```

3. **Run** を押します。確認が出たら内容を読み、実行する場合は **Run Once** を押します。
4. **Editor** 下部の **Console** に `Natural frequency = 3.559 Hz` と表示されます。**Console** をクリックすると出力欄を折りたためます。

自分で入力したコードはアプリ起動後の初回に確認します。文書を開き直したときや、コピー、取込、貼り付けをしたコードは、編集後や選択実行でも毎回 **Run Once** で確認します。ファイルの読込、ツリーのダブルクリック、保存では実行されません。

## 2. 時間に対する変位をグラフにする

上のコードの末尾に続けて入力し、**Run** で全体を実行します。初期変位 1 mm、初速度 0、減衰なしの運動を SciPy で計算します。

```python
from scipy.integrate import solve_ivp
import matplotlib.pyplot as plt

def motion(t, y):
    x, v = y
    return [v, -k * x / m]

t = np.linspace(0, 1, 501)
sol = solve_ivp(motion, (0, 1), [1.0, 0.0], t_eval=t)
plt.plot(sol.t, sol.y[0])
plt.xlabel("Time [s]")
plt.ylabel("Displacement [mm]")
plt.grid()
plt.show()
```

**Completed** が出たら **Output** に切り替えます。上段に 1 秒間に約 3.56 回振動する波形、下段の **Console** に固有振動数が表示されます。初回は Matplotlib がフォント情報を準備するため、少し時間がかかります。

## 複数の図を見比べる

上の例の末尾に次の 4 行を追加し、もう一度 **Run** を押します。**Output** で下にスクロールすると、変位と速度のグラフを続けて読めます。上下の境目はドラッグで動かせます。

図があるときは、下段の **Console**／**Values** パネル右上の **Collapse** を押すと、ヘッダーだけを残してグラフの表示領域が広がります。同じ位置の **Show** で出力欄を再表示できます。

```python
plt.plot(sol.t, sol.y[1])
plt.xlabel("Time [s]")
plt.ylabel("Velocity [mm/s]")
plt.show()
```

図をクリックし、画面下部の <img src="../assets/icons/fit-all.png" alt="Fit All" width="24"> **Fit All** を押すと、選んだ 1 枚が縦横比を保ったまま **Output** の上段に収まります。ほかの図の拡大率は変わりません。

| 操作 | 結果 |
|---|---|
| ホイール ／ **◀**・**▶** | 上下にスクロール ／ 前後の図へ移動 |
| ⌘ または Ctrl ＋ ホイール ／ 左ドラッグ | ポインターを中心に拡大縮小 ／ 図の中を移動 |
| 下部の **Fit All** ／ **View → Fit All** ／ 図の上の **Fit All** | 選択中の図全体を表示 |
| **Fit Width** ／ **100%** | 幅に合わせる ／ 原寸に戻す |
| 図をクリックして **Save PNG** | 選んだ図の全体を元の解像度で保存 |

図は静止画像です。軸の目盛りを変えるにはコード側で表示範囲を指定して再実行します。`plt.show()` は開いている図を取り込んで閉じ、次の行に進みます。コードから `plt.savefig("wave.png")` で保存する場合は `plt.show()` の直前に書いてください。正常終了時には開いたままの図も取り込みます。

再実行中は **Previous Run** が付いた前回の図を見ながら、下段の **Console** で今回のログを追えます。新しい図は正常終了時に入れ替わります。停止・エラーの後は **Full Run** で前回の成功結果に戻れます。図を作らずに正常終了したときも、表示中の古い図には **Previous Run** が付きます。

### NumPy の画像を表示する

**Editor** の **New** で別の一時タブを開き、次の例を実行します。**Output** に、横方向に赤、縦方向に緑が強くなる画像が表示されます。

```python
import numpy as np

y, x = np.mgrid[0:1:240j, 0:1:480j]
wcad.publish_image(np.stack((x, y, np.zeros_like(x)), axis=-1))
```

`wcad.publish_image()` に渡すのは、形が `(高さ, 幅, 3)` の RGB または `(高さ, 幅, 4)` の RGBA 配列です。各成分には `uint8` の 0～255、または浮動小数点の 0～1 を使います。Matplotlib と併用する場合は、先に表示したいグラフで `plt.show()` を呼んでから画像を渡します。

## 文書のツリーに保存する

### 試したコードを部品に残す

1. **File > New Part** で部品を作成します。開いている部品も使えます。
2. 固有振動数を計算したタブの **Editor** に戻り、上部の **Document** で部品を選びます。白紙から開いたタブの初期値は **No document** です。
3. **Add to Tree…** を押します。**Name** に「固有振動数の試算」と入力し、**Location** で **PartBody** を選んで **OK** を押します。
4. 同じタブに登録先が表示されます。ここでコードを変更して **Run** を押すと、登録したスクリプトが更新されます。**⌘S** で部品を保存します。
5. **Return to Document** を押し、ツリーの **PartBody → Python Scripts** を展開します。「固有振動数の試算」をダブルクリックすると、同じタブの **Editor** に戻ります。

ツリーの位置は計算の目的を整理するために使います。たとえば **PartBody** の下に置いても、例の質量 `m` はコードで入力した 2 kg のままです。次節のように梁を登録してその質量を使うには `m = wcad.refs["beam"].mass_kg` と書きます。

### 新しく書く

文書のタブで **Insert > Python Script** を選び、名前と配置先を確定します。ツリーに空のスクリプトが追加され、専用のタブが開きます。空のままでも保存できます。配置先にフォルダがなければ自動で作成し、1 つならそこに追加します。複数あれば **Choose a folder** で選びます。

| 文書 | フォルダを置ける場所 |
|---|---|
| Part | 部品直下、PartBody、各 Body、ShapeSet |
| Product | 組立直下、子組立、部品の配置。個々の配置に置いたコードは組立に保存 |
| Simulation | 解析文書直下、各解析ケース、Mesh、ケースごとの Results |

Simulation で参照先の部品が見つからず **Read only** と表示された場合は、コードの編集・実行前に **Relink…** で部品との参照を修復します。

### 編集、実行、保存を使い分ける

| 登録先があるときの操作 | ツリーとファイルへの反映 |
|---|---|
| **Apply** | 編集した全文を文書に反映。ファイルへの書き込みは次の保存時 |
| **Run** | 実行確認後に全文を反映してから実行。エラーや **Stop** でも反映済みのコードは残る |
| **Run Selection** | 選択範囲だけを試す。文書への反映は保留 |
| 登録先の文書を **Save** | その文書に属する各スクリプトの未反映分もまとめて保存。コードの実行はなし |
| **Editor** で **⌘S** ／ **Ctrl+S** | 登録先に反映して保存。Part と Simulation が同じタブなら両方を保存 |
| **Output** を表示中 | 閲覧専用。通常の保存は無効。文書を保存するときは **Editor** または **Return to Document** で戻る |
| **Export…** | コードを UTF-8 の `.py` に書き出す。文書への反映は保留 |

> [!TIP]
> 値を試すだけなら **Run Selection** を使います。そのまま文書を保存すると、選択範囲の外を含む編集内容も残ります。試した変更を残したくないときは、保存前にエディタで元に戻してください。

**Tools > Python Script Editor** から書いた一時コードは **Add to Tree…** で登録するまで文書に入りません。一時コードの **⌘S** は **Export…** です。別の `.py` を読み込むには **Import…** を使います。

## モデルの値を読み取る

**Help > Samples > Parts** の **Cantilever Beam** で、梁の長さ・幅・高さを読み取ってみます。エディタには `wcad` が用意されています。追加の `import` は不要です。

1. 梁の部品を表示した状態で **Tools > Python Script Editor** を選びます。**Document** に梁の文書名が表示されます。
2. **References** の **Add Reference…** で **PartBody** を選び、**Python alias** に `beam` と入力します。
3. 一覧で `beam` を選んで **Insert** を押すと、次の 1 行目が入ります。残りを追記して **Run** を押します。

```python
beam = wcad.refs["beam"]
low, high = beam.bounds_mm
print("XYZ [mm]", high - low)
wcad.publish("Beam mass", beam.mass_kg, "kg")
```

**Output** の **Console** で XYZ 方向の長さが 200、20、10 mm、**Values** で質量が 0.314 kg になることを確認します。`bounds_mm` は座標軸に平行な外接ボックスの最小点と最大点です。

- ツリーの右クリックで **Insert Python Reference** を選ぶと、同じ文書を参照する編集先に挿入します。候補が複数あれば選び、なければその文書用の一時タブが開きます。**Copy Python Reference** は参照式をコピーします。
- [Windowed Mode](windows.md) で文書と **Editor** を並べると、ツリーの要素を同じ文書のコード欄にドラッグできます。
- **Insert Property…** で、選択要素に使える寸法や物性値を選んで挿入できます。
- `beam` はこのスクリプト内の別名です。要素名を変えても同じ要素を指します。**Rebind…** は別名を維持して対象を選び直し、**Remove** は参照登録だけを解除します。削除した別名を使う行はコード側も修正してください。

| 実行する文書 | 読み取れるデータの例 |
|---|---|
| Part | `wcad.part.volume_mm3`、各 Body、加工、スケッチ寸法、ShapeSet の幾何、保存済み計測 |
| Product | `wcad.product.mass_kg`、各配置の姿勢、材料、重心、慣性テンソル。部品の配置を `bolt` として登録すると `wcad.refs["bolt"].part.features` で元の部品の加工を参照可能。組立に更新待ちがあれば **Update** を実行 |
| Simulation | `wcad.sim.studies`、解析ケースごとの材料・荷重・拘束・結果、参照元の `wcad.part` |

登録済みのコードは登録先の文書、一時コードは **Document** で指定した文書を使います。タブを切り替えても参照元は変わりません。一時コードで **Document** を変更した場合、別の部品の同名要素には自動接続しません。**Rebind…** で参照先を選び直してください。

## 解析結果を調べる

**完成例を見る**には **Help > Samples > Python Scripts > Beam Deflection Comparison** を開き、展開されたツリーで **Python Output** をダブルクリックします。**Editor** で保存されたコードを読めます。

**自分で 1 点を調べる**ときは、スクリプトを追加する前の解析を使います。

1. **Help > Samples > Simulation > Cantilever Bending** を開きます。
2. **Tools > Python Script Editor** を選び、**Add Reference…** で `Beam · 100 N` の解析ケースを選び、別名を `study` にします。
3. **References** で `study` を選び、**Include Numerical Data** にチェックを入れます。次のコードを実行します。

```python
study = wcad.refs["study"]
result = study.result
print("Young's modulus [MPa]", study.material.young_modulus_mpa)
print("Reaction [N]", result.reaction_N)
tip = result.probe((200, 10, 5))
if tip["valid"]:
    wcad.publish("Tip Uz", tip["displacement_z"], "mm")
```

先端中央の Z 変位は約 −0.77567 mm です。最大変位の大きさ `result.max_displacement_mm` は約 0.77622 mm です。評価位置と成分が異なるので値も異なります。

**Insert Result…** で必要なコードを挿入できます。合計反力・最大変位・最大ミーゼス応力の取得は **Include Numerical Data** をオフのまま使えます。Probe、Path、要素中心値、節点・要素の配列を挿入すると、そのケースの数値データが自動でオンになります。自分でコードを書く場合は必要なケースだけオンにしてください。

- 座標は変形前のモデルで指定します。Probe や Path で範囲外の点は `valid` が偽、評価値は `NaN` になります。
- 形状や荷重を変更した直後は `study.result` を取得できません。Simulation で対象ケースを再解析し、エディタで **Run** を押します。
- [取得できるプロパティ、配列の形と単位](../development/python-scripts.md#読み取り専用-api)

## グラフと数値表を残す

1. 結果表に載せる値は、コードに `wcad.publish("Tip Uz", value, "mm")` のように書きます。名前は 1 回の実行で重複させず、数値を 1 つずつ渡します。単位は表示用です。換算はコード内で行ってください。
2. **Keep Results** をオンにし、全文を **Run** します。一時コードなら **Add to Tree…** で登録します。直前の全文実行が成功し、文書・コード・参照・入力値が同じなら、その結果も引き継げます。
3. 文書を保存して開き直し、ツリーでスクリプトの下の **Python Output** をダブルクリックします。**Output** の **Full Run** が開き、再実行せずに保存済みの図・ログ・数値表を確認できます。

**Keep Results** の初期状態はオフです。オンで成功した全文実行の結果があるときだけ、ツリーに **Python Output** が 1 行追加されます。保存するのは直近の成功分です。**Run Selection**、エラー、**Stop** では更新しません。オフにして **Apply** すると保存対象から外れ、次の文書保存で結果がファイルから消えます。

一時コードや **Keep Results** がオフのときも、タブを閉じるまでは **Output** を使えます。**Full Run** は全文実行、**Temporary Result** は **Run Selection** の結果です。ツリーから **Python Output** を開くと、直前に選択実行していても **Full Run** が表示されます。

| 表示 | 確認すること |
|---|---|
| **Not Executed** | このスクリプトに保存済みの結果がありません。 |
| **Up to date** | コードと WATCAD から読み取った入力が計算時と一致しています。 |
| **Update Required** | スクリプトと **Python Output** に黄色い渦巻きが付きます。コードや読み取った値を確認し、必要なら先に再解析してから **Run** を押します。 |
| **Unapplied Changes** | コードや参照設定などに未反映の変更があります。変更を元に戻すと、結果の状態表示も元に戻ります。 |
| **Broken Reference** | **References** で赤く表示された対象を **Rebind…** で選び直します。 |
| **Environment Mismatch** | **Environment** で Python・WATCAD・ライブラリなどの版を確認します。 |

計算中の編集はその回の入力に反映されません。文書の変更時も自動実行されません。外部の CSV ファイルやネットワーク上のデータを使う場合は、変更後に自分で再実行してください。

### 計算結果をレポートに載せる

1. [ばねの変位をグラフにしたコード](#2-時間に対する変位をグラフにする) を文書に登録します。末尾の `plt.show()` を次の 2 行に置き換えます。

```python
wcad.publish("Natural frequency", f, "Hz", key="frequency")
wcad.publish_figure(plt.gcf(), name="displacement")
```

2. **Keep Results** をオンにし、**Run** で全文を実行します。
3. **Return to Document** で戻り、同じ文書で **Insert > Markdown Document** を選びます。**References…** の **Source** にこのスクリプト、**Alias** に `spring` を指定し、**Output** で数値を選んで **Insert** を押します。
4. 挿入した式を含む本文を次のように整えます。**Preview** で「固有振動数は 3.559 Hz です。」と変位のグラフが表示されます。

```markdown
固有振動数は {{ spring.values.frequency:.3f unit }} です。

{{ spring.figures["displacement"] }}
```

`key` を付けた数値は表示名を変えても、`name` を付けた図は順番を変えても同じ式で参照できます。NumPy 画像にも `wcad.publish_image(image, name="mode_shape")` のように名前を付けられます。数値だけを挿入するときは **Python Output** の **Values** を右クリックし、**Copy Markdown Reference** でコピーして本文に貼り付ける方法もあります。

- [表や図を挿入して HTML に書き出す](reports.md#python-の結果を参照する)
- [設計変更後に計算結果を更新する](report-update.md)

## フォルダの整理とコピー

- **Insert > Python Scripts** でフォルダを追加します。同じ場所に名前を変えて複数作れます。空のフォルダも保存できます。
- 右クリックの **Properties…** で **Name** と **Description** を編集し、**Updated (UTC)** で更新日時を確認できます。スクリプトの **Revision** はコードや参照設定を変更して反映したときに進みます。
- 同じ文書内では、フォルダの中央にドロップすると中に移り、行の上下に合わせると並べ替えられます。スクリプトはフォルダ内に置きます。Body などの直下ではフォルダは他の要素の後ろにまとまります。
- 別の文書に複製するときは、フォルダやスクリプトを選んで **⌘C**、貼り付け先の文書で配置先を選んで **⌘V** を押します。コピー元を後から編集しても、貼り付け先には影響しません。
- フォルダを **Delete** すると中のスクリプトも削除されます。中身があれば本数と名前を確認します。まとめて戻すには本体の **Undo** を 1 回使います。
- Body、ShapeSet、組立の配置、ケース、Mesh などの配置先を削除すると、そこにあったフォルダは文書直下に移ります。ケースを消した場合は **Results** の下にあったコードも残ります。

| モデルや解析の操作 | コードの扱い |
|---|---|
| Body や ShapeSet の履歴付きコピー | 配下のフォルダとコードも独立して複製。**As Result** は形状のみ |
| Part を Product に挿入 | 部品を参照し、Part 内のコードは元の部品に保持 |
| 解析ケースを複製 | ケースと Results 配下を複製。共有する Mesh のコードは元の 1 組を使用 |
| Mesh を複製、またはケース専用に分ける | Mesh 配下も独立して複製 |

コピーでは参照と **Keep Results** の設定も複製し、結果はコピー先で再実行して作ります。一緒に複製した要素には参照先を付け替えます。文書一式の **Save As** では保存済み結果も引き継ぎます。

## ファイルの保存先を決める

**Working Folder** が `open("data.csv")` や `plt.savefig("wave.png")` の基準です。表示されたパスを選択してコピーできます。

| 設定 | 使用するフォルダ |
|---|---|
| **Auto**、登録済みのコード | 登録先の `.watPart`、`.watProduct`、`.watSim` と同じフォルダ |
| **Auto**、一時コード | **Document** と同じフォルダ。初期値はタブを作成したときに表示していた文書 |
| **Auto**、文書が未保存または **No document** | スクリプトのタブごとの一時フォルダ |
| **Browse…** で指定 | 選んだフォルダ。登録済みのコードごとに変更でき、**Auto** で戻せる |

実行中にタブを切り替えても、その回の出力先は変わりません。

**Working Folder** はデータの読込先と書出し先を決めます。Python は隔離モード（`-I`）で起動するため、同じフォルダに置いた `.py` は自動では `import` の検索対象に入りません。

## 選択実行と停止

- **Run Selection** は選択した部分だけを実行します。毎回新しい Python プロセスを使うため、例の後半だけを実行すると `np` などが未定義になります。必要な `import` と変数定義も含めて選んでください。
- **Find** で検索・置換ができます。構文エラーや実行時エラーは **Editor** の **Console** とコードの該当行を確認します。**Clear** でこの出力欄を消せます。
- 一度に実行できるのは WATCAD 全体で 1 本です。自動停止時間はありません。計算中も CAD を操作し、別のスクリプトを編集したり結果を読んだりできます。本体下部で実行中の名前と経過時間を確認し、**Stop** で停止できます。

### タブを閉じる

- タブの **×** または **⌘W** ／ **Ctrl+W** で閉じます。未反映の編集は **Apply**、**Discard**、**Cancel** から選びます。一時コードは **Export…** で書き出すか、登録先があれば **Add to Tree…** で残せます。
- 実行中のタブを閉じるには **Stop and Close** を選びます。計算を続けるには **Cancel** を押します。
- 登録先の文書を閉じると、保存・破棄の確認後、その文書のスクリプトタブも閉じます。実行中のタブだけは一時コードに切り替わり、計算を続けます。以降の結果は閉じた文書に書き込まれません。**File > Close All** でも一時タブは残ります。
- アプリ終了時は、実行中の計算の停止と未保存コードを確認します。一時フォルダに残った出力を持ち出すには **Copy Files…** で保存先を選びます。新しい `WATCAD-Output-…` サブフォルダにコピーされます。不要な場合は **Discard** を選びます。

## 実行環境と制限

**Environment** で WATCAD と同じ Python 実行環境やライブラリの版を確認できます。`wcad` はエディタが実行時に用意します。**Export…** した `.py` には参照設定や結果を含めません。

- `input()` は入力を待たずにエラーになります。値をコードに書いてください。
- ソースは 1 本あたり UTF-8 で 1 MiB までです。1 文書に保存できるフォルダとスクリプトは合計 10,000 項目まで、名前・説明・ソースの合計は 64 MiB までです。
- 出力表示は最大 1 MiB または 10,000 行で、短時間の大量出力は途中が省略される場合があります。
- 図は Matplotlib と NumPy の画像を合わせて 1 回に最大 10 枚、1 辺 4,096 ピクセル、RGBA 換算で合計 64 MiB まで。上限を超えたら画像の寸法や `figsize` を小さくするか、図を分けて実行します。
- スクリプト 1 本の参照は最大 1,024 件、1 回の **Values** は最大 4,096 件です。Part・Product への保存時は [ファイル形式ごとの容量制限](files.md#読込や上書きに失敗したとき) も確認してください。

> [!IMPORTANT]
> **Keep Results** で保存した出力・図・数値・実行環境は文書を渡した相手も閲覧できます。ファイルパスや機密データを出力した場合は、共有前にコードと保存結果を確認してください。

[ショートカット](shortcuts.md#python-script-editor) · [実行の仕組み](../development/python-scripts.md)
