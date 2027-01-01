# 剛体の運動を計算する Kinematics

[操作マニュアル](../README.md) · [開発環境の準備](../development/build.md) · [計算方法と今後の設計](../development/mechanism-analysis.md)

> **開発版の Python API・CLI 用です。** 公開版 0.1.0 にこの機能は含まれません。以下は開発環境の Python で実行します。WATCAD 内の作図用 Python Console、Simulation のメニュー、Product からの取込は対象外です。

回転数や直動速度を与えると、ジョイントと伝達比に従って、各剛体と評価点の位置・速度・加速度を時刻ごとに求められます。質量や材料は省略できます。必要なモータートルクや軸受反力の計算は今後の対象です。

## 斜めの軸を毎分 120 回転させる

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
