"""Point, path and centroid results in the reference configuration.

Units are mm and MPa. Strain components are tensorial (epsilon_xy = gamma_xy/2).
Vector and tensor arrays are global. Scalar XYZ components can use local axes.
"""
from __future__ import annotations

import csv
from functools import cached_property
import json
from pathlib import Path

import numpy as np

from .facets import connectivity
from .interpolation import Locator, interpolate, mapped_centroids

_COMPONENTS = ("xx", "yy", "zz", "xy", "yz", "zx")
_I, _J = (0, 1, 2, 0, 1, 2), (0, 1, 2, 1, 2, 0)
FIELDS = ("displacement_x", "displacement_y", "displacement_z", "displacement_magnitude",
          *(f"stress_{v}" for v in _COMPONENTS), *(f"strain_{v}" for v in _COMPONENTS),
          "principal_stress_1", "principal_stress_2", "principal_stress_3", "von_mises")
CYLINDRICAL = ("radial_stress", "hoop_stress", "shear_stress")


def _xyz(point):
    point = np.asarray(point, dtype=float)
    if point.shape != (3,) or not np.all(np.isfinite(point)):
        raise ValueError("Specify three finite coordinates.")
    return point


def _unit(vector):
    norm = np.linalg.norm(vector)
    if not np.isfinite(norm) or norm <= 1.e-14:
        raise ValueError("Specify a nonzero direction and independent axes.")
    return vector/norm


def _axes(axes):
    axes = np.asarray(axes, dtype=float)
    if (axes.shape[-2:] != (3, 3) or not np.isfinite(axes).all()
            or not np.allclose(axes @ axes.swapaxes(-1, -2), np.eye(3), atol=1.e-9, rtol=0.)
            or (np.linalg.det(axes) < 0.).any()):
        raise ValueError("Local axes must be a right-handed orthonormal basis (one axis per row).")
    return axes


def transform_tensor(tensor, axes):
    """Q @ tensor @ Q.T, with each row of Q a local axis in global components."""
    q = _axes(axes)
    return q @ tensor @ q.swapaxes(-1, -2)


def cylindrical_axes(points, center=(0, 0, 0), normal=(0, 0, 1)):
    """Local radial, tangential and axial axes at one or many off-axis positions."""
    z = _unit(_xyz(normal))
    d = np.asarray(points, dtype=float) - _xyz(center)
    radial = d - (d @ z)[..., None] * z
    length = np.linalg.norm(radial, axis=-1)
    if np.any(length <= 1.e-14):
        raise ValueError("Radial stress is undefined on the cylinder axis.")
    radial /= length[..., None]
    return np.stack((radial, np.cross(z, radial), np.broadcast_to(z, d.shape)), axis=-2)


def _serial(value):
    if isinstance(value, np.ndarray):
        return _serial(value.tolist())
    if isinstance(value, np.generic):
        return _serial(value.item())
    if isinstance(value, list):
        return [_serial(v) for v in value]
    if isinstance(value, float) and not np.isfinite(value):
        return None
    return value


class Samples(dict):
    """Column arrays with element membership, hit status and actual coordinates."""

    def row(self, index):
        return {name: value[index] for name, value in self.items()}

    @staticmethod
    def _output(path):
        path = Path(path)
        if path.resolve().suffix.lower() in (".watpart", ".watproduct", ".watsim"):
            raise ValueError("Choose a separate data file to preserve CAD and simulation documents.")
        return path

    def export_json(self, path):
        with self._output(path).open("w", encoding="utf-8") as stream:
            json.dump({k: _serial(v) for k, v in self.items()}, stream, allow_nan=False)
        return Path(path)

    def export_csv(self, path):
        columns = {}
        for name, data in self.items():
            if name in ("xyz_mm", "requested_mm", "displacement"):
                for axis, v in zip("xyz", data.T):
                    columns[f"{name}_{axis}"] = v
            elif name == "elements":
                columns[name] = [" ".join(map(str, ids)) for ids in data]
            elif name == "axes":
                for i, u in enumerate("xyz"):
                    for j, v in enumerate("xyz"):
                        columns[f"axis_{u}_{v}"] = data[:, i, j]
            elif np.ndim(data) == 1:
                columns[name] = data
        with self._output(path).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(columns.keys())
            for values in zip(*columns.values(), strict=True):
                writer.writerow([_serial(v) for v in values])
        return Path(path)


def _fields(data, axes=None, cylindrical=None):
    n = len(data["valid"])
    disp, stress, strain = (data[name] for name in ("displacement", "stress", "strain"))
    if cylindrical is not None:
        local = transform_tensor(stress, cylindrical)
        data.update(zip(CYLINDRICAL, (local[:, 0, 0], local[:, 1, 1], local[:, 0, 1])))
    if axes is not None:
        q = np.broadcast_to(_axes(axes), (n, 3, 3))
        disp = (q @ disp[..., None])[..., 0]
        stress = q @ stress @ q.transpose(0, 2, 1)
        strain = q @ strain @ q.transpose(0, 2, 1)
        data["axes"] = q
    principal = np.full((n, 3), np.nan)
    valid = data["valid"]
    principal[valid] = np.linalg.eigvalsh(stress[valid])[:, ::-1]
    vm = np.linalg.norm(principal - np.roll(principal, 1, axis=1), axis=1)/np.sqrt(2.)
    data.update(zip(FIELDS, (*disp.T, np.linalg.norm(disp, axis=1),
                             *stress[:, _I, _J].T, *strain[:, _I, _J].T,
                             *principal.T, vm), strict=True))
    return data


def _count(samples):
    if not isinstance(samples, (int, np.integer)) or not 2 <= samples <= 100_000:
        raise ValueError("Choose 2 to 100,000 samples.")
    return samples


class EvaluationPath:
    def __init__(self, source, xyz, *, angle=None, distance=None, rays=None, tolerance=None,
                 cylindrical=None):
        self.source = source
        self.xyz = xyz
        self.angle = angle
        self.distance = distance
        self.rays = rays
        self.tolerance = tolerance
        self.cylindrical = cylindrical

    def evaluate(self, field=None, *, element=None, axes=None):
        """Sample all fields, checking the requested scalar for this path type.

        The default averages incident tensors before computing invariants.
        Supply an element index to retrieve its one-sided trace.
        """
        if field is not None and field not in FIELDS and not (
                self.cylindrical is not None and field in CYLINDRICAL):
            raise ValueError(f"Unknown field for this path: {field}.")
        xyz = self.xyz
        if self.rays is not None:
            xyz = self.source.locator.surface(self.source.mesh, xyz, self.rays, self.tolerance)
        data = self.source.sample(xyz, element)
        data["requested_mm"] = self.xyz
        data["distance_mm"] = self.distance
        if self.angle is not None:
            data["angle_deg"] = self.angle
        return _fields(data, axes, self.cylindrical)


class Paths:
    """Geometry queries shared by headless analysis and interactive results."""

    def __init__(self, result):
        self.mesh, self.arrays = result.mesh, result.arrays
        self.metrics = result.metrics

    @cached_property
    def locator(self):
        return Locator(self.arrays["nodes"], connectivity(self.arrays))

    def points(self, points):
        xyz = np.array(points, dtype=float)
        if (xyz.ndim != 2 or xyz.shape[1] != 3 or not 1 <= len(xyz) <= 100_000
                or not np.isfinite(xyz).all()):
            raise ValueError("Supply a sequence of finite 3D points in mm.")
        distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(xyz, axis=0), axis=1))]
        return EvaluationPath(self, xyz, distance=distance)

    def line(self, start, end, samples=101):
        return self.points(np.linspace(_xyz(start), _xyz(end), _count(samples)))

    def circle(self, center, radius, normal=(0, 0, 1), samples=361, **options):
        return self.arc(center, radius, normal, 0., 360., samples, **options)

    def arc(self, center, radius, normal=(0, 0, 1), start_deg=0., end_deg=90., samples=91,
            *, x_axis=None, surface=False, tolerance_mm=None):
        """Sample a nominal arc, optionally intersecting nearby mesh surfaces radially.

        Surface mode searches up to 10% of the radius by default. A missing ray
        intersection stays invalid. The nominal arc length parameter is preserved.
        """
        if (not np.isfinite([radius, start_deg, end_deg]).all() or radius <= 0.
                or start_deg == end_deg):
            raise ValueError("Specify a positive radius and distinct finite angles.")
        z = _unit(_xyz(normal))
        if x_axis is None:
            x_axis = (1., 0., 0.) if abs(z[0]) < .999999 else (0., 1., 0.)
        y = _unit(np.cross(z, _xyz(x_axis)))
        x = np.cross(y, z)
        angles = np.linspace(start_deg, end_deg, _count(samples))
        t = np.deg2rad(angles)
        rays = np.cos(t)[:, None]*x + np.sin(t)[:, None]*y
        xyz = _xyz(center) + radius*rays
        tol = .1*radius if tolerance_mm is None else tolerance_mm
        if not np.isfinite(tol) or tol < 0. or tol >= radius:
            raise ValueError("Surface tolerance must lie in [0, radius).")
        return EvaluationPath(self, xyz, angle=angles, distance=radius*np.abs(t-t[0]),
                              rays=rays if surface else None, tolerance=tol,
                              cylindrical=cylindrical_axes(rays, normal=z))

    def sample(self, xyz, element=None):
        locator = self.locator
        if element is not None and (
                not isinstance(element, (int, np.integer)) or not 0 <= element < len(locator.cells)):
            raise ValueError("Choose a valid zero-based element ID.")
        members = [[] for _ in xyz]
        u = np.full_like(xyz, np.nan)
        strain = np.full((len(xyz), 3, 3), np.nan)
        indices = np.flatnonzero(np.isfinite(xyz).all(axis=1))
        for start in range(0, len(indices), 1024):
            ids = indices[start:start+1024]
            query, cells, local = locator.locate(xyz[ids])
            if element is not None:
                use = (cells == element)
                query, cells, local = query[use], cells[use], local[use]
            if not len(cells):
                continue
            nodes = locator.cells[cells]
            value, eps = interpolate(locator.nodes[nodes], self.arrays["displacement_mm"][nodes], local)
            for q, k in zip(ids[query], cells, strict=True):
                members[q].append(int(k))
            unique, first, count = np.unique(query, return_index=True, return_counts=True)
            u[ids[unique]] = np.add.reduceat(value, first, axis=0)/count[:, None]
            strain[ids[unique]] = np.add.reduceat(eps, first, axis=0)/count[:, None, None]
        material = self.metrics["material"]
        young = material["young_modulus_gpa"] * 1000.
        nu = material["poisson_ratio"]
        hydro = nu/(1.-2*nu)*np.trace(strain, axis1=1, axis2=2)
        stress = young/(1.+nu)*(strain + hydro[:, None, None]*np.eye(3))
        return Samples(valid=np.isfinite(u[:, 0]), xyz_mm=xyz, elements=members, displacement=u,
                       stress=stress, strain=strain,
                       method=np.full(len(xyz), "Element Interpolation" if element is not None
                                      else "Element Interpolation (incident mean)"))

    def centroids(self):
        ids = connectivity(self.arrays)
        n = len(ids)
        xyz, volume = mapped_centroids(self.arrays["nodes"][ids])
        s = self.arrays["stress_MPa"]
        stress = np.empty((n, 3, 3))
        stress[:, _I, _J] = stress[:, _J, _I] = s
        material = self.metrics["material"]
        young = material["young_modulus_gpa"] * 1000.
        nu = material["poisson_ratio"]
        strain = ((1.+nu)*stress - nu*np.trace(stress, axis1=1, axis2=2)[:, None, None]*np.eye(3))/young
        nodal = self.arrays["displacement_mm"][ids]
        u = (nodal.mean(axis=1) if ids.shape[1] == 4 else
             .25*nodal[:, 4:].sum(axis=1) - .125*nodal[:, :4].sum(axis=1))
        return _fields(Samples(valid=np.ones(n, bool), xyz_mm=xyz, requested_mm=xyz, volume_mm3=volume,
                               elements=[[i] for i in range(n)], displacement=u, stress=stress, strain=strain,
                               method=np.full(n, "Element Centroid")))
