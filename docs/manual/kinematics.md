# 剛体の運動を計算する Kinematics

[操作マニュアル](../README.md) · [開発環境の準備](../development/build.md) · [計算方法と今後の設計](../development/mechanism-analysis.md)

> [!IMPORTANT]
> **開発版の機能です。** 公開版 0.1.0 には含まれません。解析を再開するときは **.watSim** を開きます。組立の **.watProduct** と参照先の部品も一緒に保管してください。

回転数や直動速度を与えると、ジョイントと伝達比に従って、各剛体と評価点の位置・速度・加速度を時刻ごとに求められます。質量や材料は省略できます。必要なモータートルクや軸受反力の計算は今後の対象です。

[冷却ファンで試す](#冷却ファンで試す) · [再生とコマ送り](#3d-で再生して同じ時刻の数値を読む) · [保存と再開](#保存と再開) · [ケースの比較](#ケースを複製して比較する) · [Python Scripts と Markdown](#回転数を-python-scripts-で確かめmarkdown-に残す) · [理論値との照合](#理論値と比較する)

## 計算済みの例から始める

**Help → Samples → Simulation** で次のどちらかを開き、**Kinematics.1** の **Results · Up to date** をダブルクリックします。**Play** を押すと、保存済みの 101 コマを再生できます。

- [S04 斜め軸ファン](../tutorials/simulation-inclined-fan.md)　**Inclined Fan** で負方向の回転角を読み、回転数を変えて速さと加速度を比べます。
- [S05 スライダークランク](../tutorials/simulation-slider-crank.md)　**Slider Crank** で回転を往復運動に変えるジョイントの働きを確かめます。

次の練習では **Products** の **Cooling Fan Unit** を使い、組立から解析条件を設定します。

## 冷却ファンで試す

**毎分 120 回転で 0.5 秒間に何回転するか**を、組立済みの羽根車で確かめます。0.25 秒の姿勢と回転角を確認し、計算の根拠をグラフと文章で残します。

### 羽根車だけを解析に入れる

1. **Help → Samples → Products → Cooling Fan Unit** を開きます。自分で組み立てる場合は [A02 冷却ファンを組み立てる](../tutorials/product-cooling-fan.md) を参照してください。
2. **Start → Simulation** を選びます。組立が更新待ちなら **Assembly Design** で **Update** を実行してから切り替えます。同じ 3D 画面に **Simulation** ツリーが表示されます。
3. **Insert → Mechanism Analysis → Kinematics…** を開きます。以降のコマンドはこのメニューか右側のツールバーから選べます。
4. **Mechanism** を **New mechanism** にし、**Clear** を押します。**Impeller.1** だけにチェックを付けて **OK** を押します。

**Mechanism.1** に剛体とジョイントを登録し、**Kinematics.1** に駆動条件と計算時間を設定します。今回は固定台 **Ground** に直接羽根車を取り付けます。フレームやねじは画面に残りますが、計算の対象外です。組立拘束は初期配置を決めるために使い、運動中のつながりはここで定義します。

### 形状を選んで回転軸を決める

1. 3D 画面で中央のハブを斜め前から見ます。羽根の間に見える**ハブ外周の円筒面**をクリックします。羽根の付け根にある直径 27 mm の面です。前面の同心円の縁も使えます。
2. 選択表示に **Impeller.1** と **Cylinder**（円の縁なら **Line**）が出たことを確認します。選びにくいときは同じ場所を右クリックし、**Other Selection…** から対象を選びます。**Esc** で選択を解除できます。
3. **Joint…** を開き、**Type** は **Revolute**、**Definition** は **Selected** で始まる項目にします。**Parent body** が **Ground**、**Child body** が **Impeller.1** であることを確認します。
4. **World direction** が世界座標の Y 軸と平行であることを確認し、**OK** を押します。ツリーで **Joint.1** を選ぶと局所座標軸が表示されます。

**Rz はジョイントの局所 Z 軸まわりの回転です。** ここでは局所 Z 軸がファンの軸に沿うため、世界座標で軸が Y 方向でも Rz だけを指定します。正方向は局所 Z 軸に対する右ねじの向きです。

### 回転数と時間を指定する

1. **Drive…** を開き、**Joint** に **Joint.1 · Revolute** を選びます。**Enable this drive** と **Rz** にチェックを入れ、**Angular velocity** を **rpm**、**Rz** を `120` にして **OK** を押します。
2. **Calculation Settings…** を開き、**Start (s)** を `0`、**End (s)** を `0.5`、**Output interval (s)** を `0.01`、**Max. internal step (s)** を `0.005` にして **OK** を押します。出力間隔は数値を記録する間隔、内部刻みは計算を進める時間幅の上限です。
3. **Check Mechanism** を押します。初期状態の診断で **Ready**、**Mechanism DOF 1**、**Remaining DOF 0** なら、回転の自由度が 1 つあり、指定した速度で運動が決まります。
4. 診断を閉じ、**Run Kinematics** を押します。計算中は視点を変更できます。停止するときは進捗バーの **Stop** または **Esc** を押します。
5. **Kinematics.1** が **Up to date** になったら、ケースを選び、**Insert → Mechanism Analysis → Calculation Summary** を開きます。

開始と終了を含めて **51 samples** です。羽根車の **ω (rad/s)** は約 **12.5664** です。毎秒 $120/60=2$ 回転、角速度は $4\pi$ rad/s なので、0.5 秒でちょうど 1 回転します。

表は出力した時刻の中での**各剛体原点の最大値**を世界座標で示します。各列はベクトルの大きさで、値にポインターを合わせるとその時刻が分かります。羽根車の原点は軸上にあるため、回転中でも並進速度はほぼゼロです。羽根先の速さは下の Python 例で調べられます。

## 3D で再生して同じ時刻の数値を読む

[冷却ファンの例](#冷却ファンで試す) で、羽根車が半回転した瞬間を確認します。元のケース **Kinematics.1** は 120 rpm で 0.5 秒間回り、0.01 秒ごとに結果を記録しています。

1. ツリーで **Kinematics.1 → Results · Up to date** をダブルクリックします。ケースを選んで **Insert → Mechanism Analysis → Playback…** からも開けます。右下のパネルは先頭の **0 s · 1 / 51** で一時停止しています。
2. 倍率を **0.25×** にして **Play** を押すと、1 回転を 2 秒かけて見られます。**Repeat** で繰り返します。途中で止めて姿勢を見るには **Pause** を押します。
3. スライダーを **0.25 s · 26 / 51** に合わせます。**◀** と **▶** で記録した時刻を 1 コマずつ戻したり進めたりできます。表示が混み合うときは **Values** で表を折りたたみます。
4. パネル上部で **Joint · Joint.1** を選びます。**Rz (rad)** 行の **Δq** は約 **3.14159**、**v** は約 **12.5664 rad/s** です。最後のコマでは羽根車が元の姿勢に戻り、**Δq** は約 **6.28319** になります。
5. **Body · Impeller.1** に切り替えます。**ω (rad/s)** は世界座標で表すため、軸が Y 方向なら Y 成分の大きさが約 **12.5664** です。符号はジョイントの局所 Z 軸の向きで決まります。各セルにポインターを合わせると、さらに細かい桁まで確認できます。
6. **Stop** または **Esc** でパネルを閉じ、組立の確定姿勢に戻します。再生中の姿勢は Product に書き込まれません。

| 表の対象 | 数値の意味 |
|---|---|
| Body・Marker | 剛体の原点または評価点の位置・開始時刻からの変位（mm）、速度、加速度、角速度、角加速度を世界座標で示します。姿勢はクォータニオンの X、Y、Z、W 順です。 |
| Revolute・Prismatic・Cylindrical・Universal | ジョイントの局所座標で、値 **q**、開始時刻からの変化 **Δq**、速度 **v**、加速度 **a** を示します。直動は m、回転は rad が基準です。Universal の 2 行は各関節角の変化を表します。 |
| Spherical・Free | 親側のジョイント座標系で相対姿勢、角速度、角加速度を示します。Free には相対位置とその変化、速度、加速度もあります。 |
| Rigid | 自由度が 0 です。運動は Body または Marker で確認します。 |

パネルで Marker や Joint を選ぶと、その時刻の局所座標軸がモデル上に表示されます。**Values** を折りたたむと座標軸も隠れます。

再生倍率を変えても Drive や計算値は変わりません。再生中は経過時間に合わせてコマを飛ばすことがあります。各時刻の確認にはコマ送りを使ってください。速い回転が逆回転や静止に見える場合は **Output interval (s)** を小さくして再計算すると、より細かく動きを追えます。

機構に含めなかった部品は静止し、非表示の部品はそのままです。再生中も視点を変えられます。隠れ線の破線は再生中だけ省略します。別のツリー項目の選択や表示スタイルの変更で再生を終了します。**Update Required** の場合は現在の設定と参照先を確認し、**Run Kinematics** で再計算してから再生してください。

## 保存と再開

1. **File → Save** を選びます。上の冷却ファンサンプルを初めて保存するときは、新しいフォルダ名を `Cooling` とします。そこに `Cooling.watSim` と `Cooling.watProduct`、`Parts` 内に各部品が保存されます。
2. タブを閉じ、**File → Open** で `Cooling.watSim` を開きます。**Results** をダブルクリックし、再計算せずに羽根車の動きを確認できます。`Cooling.watProduct` だけを開くと **Assembly Design** から始まります。
3. 駆動条件の違う設計案を元のファイルに上書きしたくない場合は **File → Save As…** を使います。組立と解析の両方に新しいファイル名を指定します。部品は元のファイルを共有します。部品も独立させる場合は [Save Management の Propagate Directory](files.md#参照先を切り替えるフォルダごと複製する) を使います。

**参照する組立を移動した場合**は、解析を開いて **Insert → Mechanism Analysis → Relink Product…** で元の `.watProduct` を選び、再接続後に保存します。文書 ID が異なる組立には接続できません。再接続するまで前回の数値は **Calculation Summary** で確認できます。部品が見つからない場合は **Assembly Design** で参照を修復し、**Update** を押してください。

## ケースを複製して比較する

1. **Kinematics.1** を右クリックして **Duplicate** を選びます。複製先は機構を共有し、独立した Drive と時間設定を持ちます。
2. **Kinematics.2 → Drives → Drive.1** をダブルクリックし、**Rz** を `60` rpm に変更して確定します。
3. **Kinematics.2** を選び、**Run Kinematics** を押します。新しい **Results** で角速度が約 **6.28319 rad/s** になり、元のケースの結果は変わらないことを確認します。

| 目的 | 操作 |
|---|---|
| 同じ機構に別の駆動条件を一から設定する | **Kinematics…** の **Mechanism** で既存機構を選びます。新しいケースの Drive は空です。 |
| すべての参照ケースで機構を変更する | **Mechanism.1** 配下で要素を直接ダブルクリックします。影響する計算結果に **Update Required** が付きます。 |
| 1 ケースだけジョイントや歯車比を変更する | ケースを右クリックして **Edit Mechanism Element…** を選びます。編集後の確認で **Make Independent** を選ぶと複製と参照変更をまとめて Undo できます。**Update Shared** は表示された全ケースに反映します。 |
| 先に機構を独立させる | ケースの右クリックで **Make Mechanism Independent** を選びます。機構だけを複製する場合は **Mechanism.1 → Duplicate** を使います。 |

## 機構の設定と再計算

- **Add Rigid Bodies…** で部品の配置を追加します。同じ Part の別配置を別の剛体として扱えます。固定する部品は **Rigid** で Ground につなぎます。
- **Marker…** で部品上の座標系を作ります。**Joint…** の **Existing markers** で 2 つの剛体から 1 つずつ選ぶと両端の位置と向きを個別に指定できます。**World frame** では共通の原点と軸を世界座標で指定します。
- **Coupling…** で **Gear**、**Rack and Pinion**、**Screw** を設定します。入力側の回転と出力側の回転または直動を結び、1 つの Drive から運動を伝えられます。
- **Drive…** のチェックを外した成分は未指定です。チェックを付けて `0` を入れた成分は初期値を維持します。球面と Free の回転は 3 成分一括で指定するか、すべて未指定にします。単位を変更すると入力値も換算されます。

**Start → Assembly Design** に戻っても、同じ Product タブを開いている間は機構が残ります。組立や元の Part を編集したら **Update** で確定し、再び **Simulation** に切り替えます。

保存済みの Product と解析をまとめて複製するには [Save As](#保存と再開) を使います。複製先では同じ部品の別配置を区別し、対応する剛体と Marker を引き継ぎます。

| 表示 | 対応 |
|---|---|
| **Update Required** | **Check Mechanism** で初期姿勢を確認し、**Run Kinematics** で再計算します。 |
| **Missing Reference** | 対象部品を置き換えた場合は **Rigid Bodies** 内の剛体を右クリックして **Reassign Occurrence…** を選びます。形状へのリンクが切れた Marker は、新しい形状を選んでから編集し、**Definition** で選択形状を指定し直します。 |
| **Under-driven** / **Disconnected Body** | 未指定の自由度や Ground につながっていない部品を確認し、必要な Drive または Joint を追加します。 |
| **Inconsistent Constraint** | 表示されたずれを見て Assembly Design で配置を修正するか、Joint の両端を指定し直します。 |

計算を停止した場合やエラーが起きた場合も、直前に成功した数値は残ります。**Previous successful run** と表示された値は現在の設定での計算結果とは限りません。

## 回転数を Python Scripts で確かめ、Markdown に残す

冷却ファンの例で、羽根車が 0.5 秒で何回転したかを計算します。**120 rpm は 1 秒に 2 回転**なので、回転角の変化を 1 回転分の角度で割ると `1.000` になるはずです。

### 計算済みケースから角度を取り出す

1. **Simulation** ツリーで **Kinematics.1** が **Up to date** になっていることを確認し、ケースを選びます。
2. **Insert → Python Script** を選び、名前を `Fan rotation` にして **OK** を押します。
3. **References → Add Reference…** で **Kinematics.1** の **case** を選びます。別名を `fan` にし、**Include Numerical Data** にチェックを入れます。
4. 次のコードを入力します。ジョイント名を変更した場合は、計算時の名前に合わせて `Joint.1` を置き換えます。

```python
import numpy as np
import matplotlib.pyplot as plt

result = wcad.refs["fan"].result
angle = result.joint("Joint.1").angle
turns = (angle - angle[0]) / (2 * np.pi)

fig, ax = plt.subplots()
ax.plot(result.time, turns)
ax.set(xlabel="Time [s]", ylabel="Rotation [rev]")
ax.grid(True)
wcad.publish("Net rotation", turns[-1], "rev", key="turns")
wcad.publish_figure(fig, name="rotation")
```

5. **Keep Results** をオンにし、**Run** で全文を実行します。貼り付けたコードは内容を確認してから **Run Once** を押します。
6. **Output** でグラフが原点から右上がりの直線になり、**Values** で最終時刻の回転量が 1 回転になることを確認します。負の回転速度を入力すると回転量も負になります。

**Insert Result…** では、計算時の剛体・マーカー・ジョイントを一覧から選ぶと、ID を使った式が挿入され、数値配列の読み込みが有効になります。**Include Numerical Data** はケースごとの設定です。チェックを外しても `result.samples` や `result.joints` などの概要は参照できます。

| Python での指定 | 得られるデータ |
|---|---|
| `wcad.sim.studies`、`wcad.sim.active_study` | 解析ケースの一覧と現在のケース。特定ケースを追うときは別名で参照 |
| `wcad.product` | 参照元 Product の組立情報。配置の座標は CAD と同じ mm |
| `result.time` | 各出力時刻の配列（s） |
| `result.body("Impeller.1")`、`result.marker("Marker.1")` | 各時刻の `position`、`displacement`（m）、`velocity`（m/s）、`acceleration`（m/s²）、`angular_velocity`（rad/s）、`angular_acceleration`（rad/s²）、`quaternion`（x, y, z, w）。既定は世界座標 |
| `result.joint("Joint.1")` | 一般化座標 `q`、速度 `v`、加速度 `a`。回転ジョイントの `angle` は rad、直動ジョイントの `displacement` は m |

### 回転量とグラフをレポートに引用する

機構解析の画面では **Capture View** を使えません。ここでは **Keep Results** で保存したグラフを引用します。

1. **Return to Document** で元の **Simulation** に戻り、**Insert → Markdown Document** を選びます。名前を `Fan report` にして **OK** を押します。
2. **References…** の **Source** で **Fan rotation** を選び、**Alias** を `motion` にします。**Output** から **Net rotation** を選び、**Number format** を `.3f` にして **Insert** を押します。これでレポートに別名が登録されます。
3. 本文を次のように整え、**Preview** で数値とグラフを確認します。

```markdown
## 羽根車の回転量

計算終了時の回転量は {{ motion.values.turns:.3f }} 回転だった。

{{ motion.figures.rotation }}
```

4. **Apply** で反映し、文書を保存します。次回は `.watSim` を開き、ツリーの **Python Output** と **Fan report** をそれぞれダブルクリックします。保存済みの出力はコードを再実行せずに確認できます。

試しに **Drive** を 60 rpm に変えると、前の数値と図は残り、**Update Required** が付きます。**Run Kinematics** で解析し直し、**Fan rotation** を **Run** してからレポートを確認してください。回転量が `0.500` に変わります。設計条件の変更に対する考察は本文に追記してください。

[Python Scripts の操作](python-scripts.md) · [Markdown の編集と HTML 出力](reports.md)

## 斜めの軸を毎分 120 回転させる

ここからは開発環境の Python で実行します。標準検証モデル KIN-003 の評価半径は 120 mm です。S04 の実際の羽根車では 30 mm なので、同じ回転数でも速さと向心加速度はこの例の 4 分の 1 になります。

羽根車の軸を世界座標の (0, 3, 4) 方向に取り、軸から 120 mm の先端を追います。回転の正方向は右ねじです。下の例は負方向に 1 秒で 2 回転します。

```python
import numpy as np
from watcad.sim.mechanism import MechanismModel, KinematicsStudy

m = MechanismModel("Fan")
center = (.01, .02, -.03)  # 世界座標 [m]
rotor = m.add_body("Rotor", position_m=center)
spin = m.revolute("Spin", m.ground, rotor, origin_m=center, axis=(0, 3, 4))
tip = m.add_marker("Tip", rotor, position_m=(.12, 0, 0))  # 剛体の局所座標 [m]

case = KinematicsStudy(m).time(end_s=1., output_step_s=.01, max_step_s=.005)
drive = case.drive(spin, rz=-120)
check = case.diagnose()
print(check.status, check.mechanism_dof, check.remaining_dof)
result = case.solve()
point = result.marker(tip)
print(result.joint(spin).angle[-1] / (2*np.pi))
print(np.linalg.norm(point.velocity[0]), np.linalg.norm(point.acceleration[0]))
```

`Ready 1 0` は機構の自由度が 1、駆動指定後は 0 という意味です。最後の累積回転数は −2、先端の速さは約 1.508 m/s、向心加速度の大きさは約 18.95 m/s² です。終端では姿勢が初期姿勢に戻っても、回転数は残ります。

- `result.time` は秒単位です。開始時刻から出力間隔ごとに並び、最後に終了時刻が入ります。
- `result.body(rotor)` と `result.marker(tip)` は `position`、`displacement`、`velocity`、`acceleration`、`angular_velocity`、`angular_acceleration` を各時刻の XYZ 順で返します。`quaternion` は xyzw 順です。
- `result.marker(tip, relative_to=rotor)` は羽根車に乗って観測した量です。この点は羽根車上に固定され、相対速度は 0 です。`result.marker(tip, expressed_in=rotor)` は絶対速度などを羽根車の軸に沿って成分表示します。
- `result.joint(spin)` の `angle` は rad、`angular_velocity` は rad/s、`angular_acceleration` は rad/s² です。直動量は `displacement` で取り出せます。全成分は `q`、`v`、`a` で参照します。
- 要素の指定にはハンドル、ID、計算時に一意の名前が使えます。同名の部品を複数置くときは ID を使います。結果の配列を加工するときは `.copy()` で複製します。

## 回転だけを指定してピストンを往復させる

クランク半径 50 mm、連接棒 200 mm、初期角 90° の例です。B がクランクピン、C がピストンピンです。最後の直動ジョイントで機構が閉じます。

```python
from math import sqrt
from watcad.sim.mechanism import MechanismModel, KinematicsStudy

m = MechanismModel("Slider crank")
x0 = sqrt(.2**2 - .05**2)
crank = m.add_body("Crank")
rod = m.add_body("Rod", position_m=(0, .05, 0))
piston = m.add_body("Piston", position_m=(x0, 0, 0))
spin = m.revolute("Spin", m.ground, crank)
m.revolute("B", crank, rod, origin_m=(0, .05, 0))
m.revolute("C", rod, piston, origin_m=(x0, 0, 0))
slide = m.prismatic("Slide", m.ground, piston, origin_m=(x0, 0, 0), axis=(1, 0, 0))

case = KinematicsStudy(m).time(end_s=1., output_step_s=.01, max_step_s=.005)
case.drive(spin, rz=60)
result = case.solve()
x_mm = result.body(piston).position[:, 0] * 1000
print(x_mm.min(), x_mm.max(), x_mm.max() - x_mm.min())
```

ピストンの X 座標は 150〜250 mm、ストロークは 100 mm です。回転側から駆動するため、ピストン速度が一瞬 0 になる両死点も通過します。逆にピストンを一定の非ゼロ速度で死点まで押すと、有限のクランク角速度では追従できず `Drive Singularity` で止まります。

## 入力を変えて比較する

直前の例を続けて使います。まずケースだけを複製し、回転数を半分にします。

```python
slow = case.duplicate("Half speed")
slow.set_drive(spin, rz=30)
print(m.affected_cases)
slow_result = slow.solve()
print(slow_result.joint(spin).angle[-1])  # π rad
```

- 回転の既定は rpm、直動は m/s です。`rotation_unit="deg/s"` や `"rad/s"`、`translation_unit="mm/s"` も選べます。`drive.values(rotation_unit="deg/s")` で同じ指定を別単位で読み出せます。
- `drive` は独立した入力を追加します。`set_drive` は指定した Drive の成分一式を置き換えます。同じ関節に複数あるときは Drive の ID を渡します。`enabled=False` で値を残したまま無効化できます。成分を省略すると未指定、0 の指定は初期値の保持です。
- 機構も変えるときは `with slow.edit_mechanism(mode="fork") as draft:` 内で `draft.edit(要素, ...)` を呼びます。複製と参照変更を `slow.undo()` でまとめて戻せます。`mode="shared"` は共有元を更新し、取り消しは `m.undo()` です。
- `case.status` が `Update Required` または `Error` の間、`case.last_result` は以前の成功分です。現条件で再計算してから採用してください。計算失敗時は `MechanismError.diagnostics` に時刻、原因、関係する要素と対処の案内が入ります。

## 理論値と比較する

開発環境のリポジトリ直下で実行します。

```sh
.venv/bin/watcad verify kinematics --quick
.venv/bin/watcad verify kinematics --full
```

Quick は動作確認です。Full は 16 モデルについて内部刻みと出力間隔を変えた 3 条件を比較し、全件の合否を判定します。出力先は末尾の `Report` 行で確認できます。`--output` で既存の空でないフォルダを選ぶと、その下に新しいフォルダを作ります。

| ファイル | 読み方 |
|---|---|
| `report.html` | 機構図、条件、式、実線の理論値と丸印の計算値、最大誤差、判定。単体で閲覧可能 |
| `inputs.json` | 各条件を再構成できる SI 入力 |
| `summary.json` | 実行環境、判定条件、入力識別情報、所要時間、異常終了を含む結果 |
| `metrics.csv` | 各量のピーク、最大誤差、条件間の変化と判定 |
| `history.csv` | 各時刻・各成分の理論値と計算値 |
| `convergence.csv` | 内部刻みごとの拘束残差、反復履歴、ランク、自由度、警告 |

Full の出力フォルダ内で、スライダークランクの最も細かい条件を再計算できます。

```python
import json
from pathlib import Path
from watcad.sim.mechanism import validate_spec

inputs = json.loads(Path("inputs.json").read_text(encoding="utf-8"))
study = validate_spec(inputs["KIN-004"]["output"]["trajectory"])
print(study.diagnose().status)
print(study.solve().body("Piston").position[-1])
```

入力の復元だけでは計算は始まりません。KIN-016 の `trajectory` は 0.75 秒までの正常区間、`terminal` は 1 秒の死点を含む独立した診断用の入力です。
