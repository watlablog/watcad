"""KIN-001…016. Build the test mechanisms through the public API, in SI."""
from dataclasses import dataclass
from math import sqrt, tau

import numpy as np

from . import analytical
from .diagrams import schematic


def _slider(m, study, reverse):
    # Ground O, crank pin B directly above O, connecting rod BC and slider C.
    x = sqrt(.2**2 - .05**2)
    crank = m.add_body("Crank")
    rod = m.add_body("Rod", position_m=(0, .05, 0))
    piston = m.add_body("Piston", position_m=(x, 0, 0))
    spin = m.revolute("Spin", m.ground, crank)
    m.revolute("Pin B", crank, rod, origin_m=(0, .05, 0))
    m.revolute("Pin C", rod, piston, origin_m=(x, 0, 0))
    slide = m.prismatic("Slide", m.ground, piston, axis=(1, 0, 0))
    if reverse:
        study.drive(slide, z=.25-x)  # reaches outer dead centre at t = 1
    else:
        study.drive(spin, rz=60)


def _four_bar(m, study, double):
    crank = m.add_body("Crank")
    study.drive(m.revolute("Spin", m.ground, crank), rz=60)
    # The two loops share a crank, but have opposite signed assembly branches.
    # At t=0 both fixed pivots and the crank pin lie on the X axis.
    links = [(.18, .16, .12)]
    if double:
        links.append((-.15, .14, .10))
    for i, (d, rod, arm) in enumerate(links, 1):
        x = (d**2 - .04**2 + rod**2 - arm**2) / (2*(d-.04))
        y = sqrt(rod**2 - (x-.04)**2)
        coupler = m.add_body(f"Rod {i}", position_m=(.04, 0, 0))
        rocker = m.add_body(f"Rocker {i}", position_m=(d, 0, 0))
        m.revolute(f"B{i}", crank, coupler, origin_m=(.04, 0, 0))
        m.revolute(f"C{i}", coupler, rocker, origin_m=(x, y, 0))
        m.revolute(f"D{i}", m.ground, rocker, origin_m=(d, 0, 0))
        m.add_marker(f"Point {i}", coupler, position_m=(x-.04, y, 0))


def _transmission(m, study, number):
    a = m.add_body("Input shaft")
    spin = m.revolute("Input", m.ground, a)
    b = m.add_body("Follower")
    if number == 6:
        out = m.revolute("Output", m.ground, b, origin_m=(.06, 0, 0))
        m.gear("External", spin, out, 20, 40)
        study.drive(spin, rz=120)
    elif number == 7:
        out = m.prismatic("Output", m.ground, b, axis=(1, 0, 0))
        m.rack_and_pinion("Rack", spin, out, .025, sign=-1)
        study.drive(spin, rz=60)
    elif number == 8:
        out = m.prismatic("Output", m.ground, b)
        m.screw("Screw", spin, out, .008)
        study.drive(spin, rz=180)
    else:
        # The two shafts are supported by bearings. A universal joint by
        # itself would have two independent inputs, not a Cardan transmission.
        m.revolute("Output", m.ground, b, axis=(.5, 0, sqrt(3)/2))
        m.universal("Cross", a, b, x_axis=(1, 0, 0), axis=(0, 0, 1))
        study.drive(spin, rz=60)


def _build(number, name):
    from ...sim.mechanism import MechanismModel, KinematicsStudy

    m = MechanismModel(name)
    study = KinematicsStudy(m, name=name).time(end_s=1.)
    if number == 1:
        slide = m.add_body("Slide", position_m=(.02, 0, 0))
        study.drive(m.prismatic("Travel", m.ground, slide, axis=(1, 0, 0)),
                    z=125, translation_unit="mm/s")
    elif number in (2, 3):
        centre = (0, 0, 0) if number == 2 else (.01, .02, -.03)
        axis = (0, 0, 1) if number == 2 else (0, 3, 4)
        rotor = m.add_body("Rotor", position_m=centre)
        spin = m.revolute("Spin", m.ground, rotor, origin_m=centre, axis=axis)
        m.add_marker("Tip", rotor, position_m=(.08 if number == 2 else .12, 0, 0))
        study.drive(spin, rz=180 if number == 2 else -120)
    elif number in (4, 16):
        _slider(m, study, number == 16)
    elif number in (5, 15):
        _four_bar(m, study, number == 15)
    elif number in (6, 7, 8, 9):
        _transmission(m, study, number)
    elif number == 10:
        a, b, c = (m.add_body(link) for link in ("Base", "Arm", "Wrist"))
        study.drive(m.revolute("Yaw", m.ground, a), rz=42)
        study.drive(m.revolute("Pitch", a, b, origin_m=(.2, 0, 0), axis=(0, 1, 0)), rz=-30)
        study.drive(m.revolute("Roll", b, c, origin_m=(.33, 0, 0), axis=(1, 0, 0)), rz=18)
        m.add_marker("Tip", c, position_m=(.33, .08, 0))
    elif number in (11, 12):
        body = m.add_body("Moving", quaternion=(0, 1, 0, 1))
        joint = m.free if number == 12 else m.spherical
        travel = dict(x=.10, y=-.04, z=.03) if number == 12 else {}
        study.drive(joint("Joint", m.ground, body, x_axis=(1, 0, 0)),
                    rx=tau/3, ry=2*tau/3, rz=2*tau/3, rotation_unit="rad/s", **travel)
        # Two independent vectors determine the rotation even at a half turn.
        m.add_marker("Point 1", body, position_m=(.09, 0, 0))
        m.add_marker("Point 2", body, position_m=(0, .06, 0))
    elif number == 13:
        spindle = m.add_body("Spindle")
        m.add_marker("Tip", spindle, position_m=(.08, 0, 0))
        study.drive(m.cylindrical("Slide and spin", m.ground, spindle), z=.025, rz=-60)
    elif number == 14:
        carriage = m.add_body("Carriage")
        rotor = m.add_body("Rotor")
        m.add_marker("Observer", rotor, position_m=(.03, 0, 0))
        m.add_marker("Target", carriage, position_m=(.12, .02, 0))
        study.drive(m.revolute("Spin", m.ground, rotor), rz=60)
        study.drive(m.prismatic("Slide", m.ground, carriage, axis=(0, 1, 0)), z=.06)
    else:
        raise ValueError("Unknown KIN model.")
    return study


def _fields(record, *, suffix="", angular=False, travel=False):
    keys = analytical.ANGULAR if angular else analytical.LINEAR
    fields = {}
    for key in keys:
        values = np.asarray(getattr(record, "displacement" if travel and key == "position" else key))
        fields[key+suffix] = values[:, None] if angular or travel else values
    return fields


@dataclass(frozen=True)
class Case:
    number: int
    name: str
    conditions: str
    formula: str
    error: str | None = None
    duration: float = 1.

    @property
    def id(self):
        return f"KIN-{self.number:03d}"

    @property
    def diagram(self):
        return schematic(self.number, self.name)

    def build(self):
        return _build(self.number, self.id)

    def reference(self, t):
        return analytical.reference(self.number, t)

    def actual(self, result):
        n = self.number
        if n in (2, 3, 13):
            spin = result.joint("Slide and spin" if n == 13 else "Spin")
            data = _fields(result.marker("Tip"))
            data.update(_fields(spin, angular=True))
            if n == 13:
                data.update(_fields(spin, travel=True, suffix="2"))
            return data
        if n in (1, 4, 7, 8):
            body = {1: "Slide", 4: "Piston", 7: "Follower", 8: "Follower"}[n]
            return _fields(result.body(body))
        if n in (6, 9, 16):
            joint = "Spin" if n == 16 else "Output"
            return _fields(result.joint(joint), angular=True)
        if n in (5, 11, 12, 15):
            data = _fields(result.marker("Point 1"))
            if n != 5:
                data.update(_fields(result.marker("Point 2"), suffix="2"))
            if n == 12:
                data.update(_fields(result.body("Moving"), suffix="3"))
            return data
        if n == 14:
            relative = result.marker("Target", relative_to="Observer")
            components = result.marker("Target", expressed_in="Observer")
            return {**_fields(relative), **_fields(components, suffix="2")}
        return _fields(result.marker("Tip"))


CASES = (
    Case(1, "等速直線運動", "X 案内、初期位置 20 mm、速度 125 mm/s。", "x = 0.02 + 0.125t, a = 0"),
    Case(2, "等速円運動", "半径 80 mm、Z 軸、180 rpm。先端点と累積角を評価。",
         "θ = 6πt, p = 0.08(cos θ, sin θ, 0), a = −(6π)²p"),
    Case(3, "斜め軸ファン", "中心 O = (10, 20, −30) mm、軸 (0, 3, 4)、半径 120 mm、−120 rpm。先端点と累積角を評価。",
         "θ = −4πt, p = O + 0.12(cos θ, 0.8 sin θ, −0.6 sin θ)"),
    Case(4, "スライダークランク", "r = 50 mm, L = 200 mm、初期角 π/2、60 rpm。両死点を通過。",
         "θ = π/2 + 2πt, x = r cos θ + √(L² − r² sin²θ)"),
    Case(5, "四節リンク", "r = 40, d = 180, L = 160, b = 120 mm、60 rpm。上側の交点 C を追跡。",
         "B = r exp(i2πt), h = (1 + (L² − b²)/|d−B|²)/2, C = B + (d−B)(h + i√(L²/|d−B|² − h²))"),
    Case(6, "平歯車", "平行な Z 軸、外歯車 20 歯 → 40 歯、120 rpm。",
         "θ₂ = −(20/40)·4πt = −2πt"),
    Case(7, "ラック＆ピニオン", "ピッチ半径 25 mm、60 rpm、ラックは −X 方向。",
         "x = −0.025·2πt"),
    Case(8, "ボールねじ", "リード 8 mm、180 rpm、ナットは +Z 方向。",
         "z = 0.008·(6πt)/(2π)"),
    Case(9, "自在継手", "交差角 β = 30°、入力 60 rpm。両軸を軸受で支持し、出力は従動。",
         "θ = 2πt, ψ = unwrap(atan2(sin θ, cos β cos θ)), ψ′ = 2π cos β/(1 − sin²β cos²θ)"),
    Case(10, "3D 多関節アーム", "Z → Y → X の順に 42, −30, 18 rpm。先端点を評価。",
         "p = Rz[0.20 ex + Ry(0.13 ex + Rx·0.08 ey)]"),
    Case(11, "球面ジョイント", "初期姿勢 Ry(90°)、軸 n = (1,2,2)/3、60 rpm。点 1, 2 は局所 X, Y 上 90, 60 mm。",
         "p = n(n·p₀) + (p₀ − n(n·p₀))cos(2πt) + (n × p₀)sin(2πt)"),
    Case(12, "Free Joint", "初期姿勢 Ry(90°)、n = (1,2,2)/3、60 rpm、v = (100, −40, 30) mm/s。"
         "系列 1, 2 は局所 X, Y 上 90, 60 mm の点、3 は剛体原点。",
         "p = vt + Rot(n, 2πt) Ry(π/2) p_local"),
    Case(13, "円筒ジョイント", "半径 80 mm、−60 rpm、Z 方向 25 mm/s。先端点と累積角、系列 2 で軸方向の変位を評価。",
         "θ = −2πt, z = 0.025t, p = (0.08 cos θ, 0.08 sin θ, z)"),
    Case(14, "移動座標系", "観測点は半径 30 mm、60 rpm。系列 1 は相対運動、2 は絶対量の成分表示。",
         "p = 0.12 + i(0.02 + 0.06t), u = exp(−i2πt), r = up − 0.03, v₁ = r′, v₂ = up′"),
    Case(15, "複数閉ループ", "共通クランク r = 40 mm、60 rpm。固定支点 d, 連接棒 L, 腕 b は (180,160,120), (−150,140,100) mm。",
         "B = r exp(i2πt), h = (1 + (L² − b²)/|d−B|²)/2, C₁,₂ = B + (d−B)(h ± i√(L²/|d−B|² − h²))"),
    Case(16, "スライダークランク逆駆動", "r = 50, L = 200 mm。x₀ = √(L²−r²) から 1 s で x = L+r。死点で非零速度を要求。",
         "x = x₀ + (L+r−x₀)t, Δθ = acos((r² + x² − L²)/(2rx)) − π/2, dx/dθ = 0 at t = 1 s",
         "Drive Singularity"),
)
