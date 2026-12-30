"""Run in WATCAD's Python Script Editor with beam, study_100 and study_50 in References."""
import matplotlib.pyplot as plt
import numpy as np

# X runs along the beam. The transverse force points down along Z.
beam = wcad.refs["beam"]
low, high = beam.bounds_mm
L, b, h = high - low
if not np.isclose(beam.volume_mm3, L * b * h, rtol=1e-7):
    raise ValueError("Select a solid rectangular beam aligned with X, Y and Z.")
I = b * h**3 / 12  # second moment of area about the Y axis in mm⁴
y, z = (low[1:] + high[1:]) / 2
start, end = [low[0], y, z], [high[0], y, z]


def check_end(condition, kind, center):
    if (condition.type != kind or len(condition.faces) != 1
            or not np.allclose(condition.faces[0].center_mm, center)
            or not np.isclose(condition.faces[0].area_mm2, b * h)):
        raise ValueError(f"Expected a {kind} on the entire end face at X = {center[0]:g} mm.")


fig, ax = plt.subplots(figsize=(9, 5.2), layout="constrained")
for alias, color, marker in [("study_100", "#087E83", "o"), ("study_50", "#C55B17", "s")]:
    study = wcad.refs[alias]
    if len(study.restraints) != 1 or len(study.loads) != 1:
        raise ValueError("Use one clamp and one distributed force per study.")
    check_end(study.restraints[0], "clamp", start)
    check_end(study.loads[0], "force", end)
    Fx, Fy, Fz = study.loads[0].vector_N
    if Fx != 0 or Fy != 0 or Fz >= 0:
        raise ValueError("The free-end force must point along negative Z.")

    # Evaluate the same 101 centerline points for FEM and Euler–Bernoulli theory.
    line = study.result.path.line(start, end, samples=101)
    data = line.evaluate("displacement_z")
    if not data["valid"].all():
        raise ValueError("The centerline must stay inside the mesh.")
    x, fem = data["distance_mm"], data["displacement_z"]
    E = study.material.young_modulus_mpa  # N/mm²
    theory = Fz * x**2 * (3 * L - x) / (6 * E * I)

    error = 100 * abs(fem[-1] - theory[-1]) / abs(theory[-1])
    # Stable report keys identify the two reference cases independently of their display names.
    key = alias.removeprefix("study_") + "N"
    wcad.publish(f"{study.name} / Theory tip Uz", theory[-1], "mm", key=f"theory_{key}")
    wcad.publish(f"{study.name} / FEM tip Uz", fem[-1], "mm", key=f"fem_{key}")
    wcad.publish(f"{study.name} / Absolute difference", error, "%", key=f"error_{key}")
    print(f"{study.name}   Fz = {Fz:g} N   E = {E:g} MPa")
    print(f"  Tip Uz   theory {theory[-1]:.6f} mm   FEM {fem[-1]:.6f} mm   difference {error:.3f}%")

    # The two curves nearly coincide. Show one FEM marker every five points.
    ax.plot(x, theory, color=color, lw=2, label=f"{-Fz:g} N  theory")
    ax.plot(x, fem, color=color, marker=marker, markevery=5, markerfacecolor="white",
            markeredgewidth=1.5, markersize=5, lw=0, label=f"{-Fz:g} N  FEM")
    ax.annotate(f"{fem[-1]:.4f} mm", (L, fem[-1]), xytext=(9, 0),
                textcoords="offset points", va="center", color=color, weight="bold")

ax.set_title(f"Cantilever deflection     /     {L:g} × {b:g} × {h:g} mm", loc="left",
             pad=16, fontsize=16, color="#243443", weight="bold")
ax.set(xlabel="Distance from clamp  [mm]", ylabel="Centerline displacement Uz  [mm]")
ax.set_xlim(-.015 * L, 1.21 * L)
ax.spines[["top", "right"]].set_visible(False)
ax.grid(color="#D8E1E8", linewidth=.7)
ax.legend(loc="lower left", ncols=2, framealpha=1, edgecolor="#D8E1E8")
wcad.publish_figure(fig, name="deflection")
