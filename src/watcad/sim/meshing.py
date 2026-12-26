"""Conforming tetrahedra from the final PartBody BRep, in millimetres."""
from __future__ import annotations

from threading import Lock

import numpy as np

_GMSH_LOCK = Lock()  # the Gmsh API owns process-global state
_MAX_REL_VOLUME_ERROR = .01
_MAX_REL_AREA_ERROR = .02


class MeshQualityError(ValueError):
    """Diagnostics from a rejected candidate. Never publish it as a usable mesh."""

    def __init__(self, message, **diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


class _MeshQualityError(MeshQualityError):
    """A finer boundary may allow Gmsh to fit valid cells."""


def _check_surface(source, metrics):
    """Reject open, multiply covered or inconsistently wound input before Gmsh."""
    xyz = np.asarray(source["points"], dtype=float)
    tri = np.asarray(source["triangles"], dtype=np.int64)
    faces = np.asarray(source["triangle_face_ids"], dtype=np.int64)
    regions = source["regions"]
    count = metrics["face_count"]
    members = [i for region in regions for shell in region["shells"] for i in shell]
    if (len(regions) != metrics["solid_count"] or sorted(members) != list(range(count))
            or not np.array_equal(np.unique(faces), np.arange(count)) or len(tri) != len(faces)):
        raise ValueError("The analysis surface does not cover every PartBody face and solid.")
    if not np.isfinite(xyz).all() or tri.min() < 0 or tri.max() >= len(xyz):
        raise ValueError("Invalid analysis surface coordinates.")
    edges = tri.ravel() * len(xyz) + tri[:, [1, 2, 0]].ravel()
    reverse = (edges % len(xyz)) * len(xyz) + edges // len(xyz)
    if len(np.unique(edges)) != len(edges) or not np.array_equal(np.sort(edges), np.sort(reverse)):
        raise ValueError("The analysis surface is open or inconsistently oriented. Try a smaller mesh size.")
    return xyz, tri, faces


def _tetrahedralize(gmsh, xyz, tri, faces, regions, size, field=None):
    model = gmsh.model
    model.add("WATCAD PartBody")
    mesh = model.mesh
    for name, value in (("General.Terminal", 0), ("General.NumThreads", 1),
                        ("Mesh.MeshOnlyEmpty", 1), ("Mesh.MeshSizeMin", size), ("Mesh.MeshSizeMax", size)):
        gmsh.option.setNumber(name, value)

    # Every discrete surface retains its BRep face tag, including cylindrical
    # walls and inner shells. Shared nodes must only be inserted once.
    nfaces = faces.max() + 1
    for i in range(nfaces):
        model.addDiscreteEntity(2, i + 1)
    mesh.addNodes(2, 1, np.arange(1, len(xyz) + 1), xyz.ravel())
    offsets = np.cumsum(np.bincount(faces))[:-1]
    for tag, group in enumerate(np.split(tri[faces.argsort(kind="stable")], offsets), 1):
        mesh.addElementsByType(tag, 2, [], group.ravel() + 1)
    mesh.reclassifyNodes()
    volumes = []
    for region in regions:
        # SMLib orders the enclosing shell first. Subsequent loops bound voids.
        loops = [model.geo.addSurfaceLoop([i + 1 for i in shell]) for shell in region["shells"]]
        volumes.append(model.geo.addVolume(loops))
    model.geo.synchronize()
    if field is not None:
        field.apply(gmsh)
    mesh.generate(3)
    if field is not None and field.curved and "Netgen" in gmsh.option.getString("General.BuildOptions"):
        # Very flat tetrahedra between two curved boundary triangles tend
        # to invert when the mids are projected. Improve the straight mesh
        # before elevation; exact distributions are checked again below.
        tags = mesh.getElementsByType(4)[0]
        if len(tags) and np.min(mesh.getElementQualities(tags, "minSICN")) < .05:
            mesh.optimize("Netgen", force=True)

    # Gmsh may renumber nodes and further subdivide tagged triangles. Read
    # back those labels, never infer a face by distance to a CAD centroid.
    node_tags, coords, _ = mesh.getNodes()
    order = node_tags.argsort()
    node_tags = node_tags[order]

    def elements(kind, tags, width):
        chunks = [mesh.getElementsByType(kind, tag)[1].reshape(-1, width) for tag in tags]
        if not all(len(c) for c in chunks):
            raise ValueError("Gmsh omitted a PartBody face or solid. Try a smaller mesh size.")
        values = np.concatenate(chunks)
        ids = np.searchsorted(node_tags, values)
        if ids.max() >= len(node_tags) or not np.array_equal(node_tags[ids], values):
            raise ValueError("A Gmsh element references a missing node.")
        return ids, np.repeat(np.arange(len(tags)), [len(c) for c in chunks])

    tets, solids = elements(4, volumes, 4)
    triangles, labels = elements(2, range(1, nfaces + 1), 3)
    return coords.reshape(-1, 3)[order], tets, solids, triangles, labels


def _boundary(tets, triangles, labels, solids, regions):
    # Positive tetrahedra guarantee this winding points away from material,
    # also on cavities, so pressure always has an unambiguous direction.
    facets = tets[:, [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]].reshape(-1, 3)
    keys, indices, counts = np.unique(np.sort(facets), axis=0, return_index=True, return_counts=True)
    exterior = counts == 1
    tagged = np.sort(triangles)
    order = np.lexsort(tagged.T[::-1])
    if counts.max() > 2 or not np.array_equal(keys[exterior], tagged[order]):
        raise ValueError("The tetrahedral boundary does not match the CAD surface. Try a smaller mesh size.")
    indices = indices[exterior]
    owners = np.empty(labels.max() + 1, dtype=int)
    for rid, region in enumerate(regions):
        for shell in region["shells"]:
            owners[shell] = rid
    if not np.array_equal(owners[labels[order]], solids[indices // 4]):
        raise ValueError("A surface was assigned to the wrong solid.")
    return facets[indices], labels[order]


def _quality(points, tets, solids, triangles, labels, part, regions, projected=False):
    a, b, c, d = points[tets].transpose(1, 0, 2)
    volumes = np.einsum("ij,ij->i", b - a, np.cross(c - a, d - a)) / 6
    if not np.isfinite(volumes).all() or volumes.min() <= 0 or len(np.unique(tets)) != len(points):
        raise _MeshQualityError("The mesh has inverted or degenerate elements or unused nodes. "
                                "Try a different mesh size.")
    # Tetrahedral mean ratio is 1 for a regular tetrahedron and tends to 0
    # for a flattened element, independently of model and mesh scale.
    squared = sum(np.sum((x - y)**2, axis=1) for x, y in
                  ((a, b), (a, c), (a, d), (b, c), (b, d), (c, d)))
    minimum = float(np.min(12 * (3 * volumes)**(2 / 3) / squared))
    if minimum < 1e-5:
        raise _MeshQualityError("Nearly flat tetrahedra detected. Try a different mesh size.")
    cad_volume = part.snapshot["bodies"][0]["metrics"]["volume"]
    volume = float(volumes.sum())
    region_volumes = np.asarray([r["volume"] for r in regions])
    errors = np.abs(np.bincount(solids, weights=volumes) / region_volumes - 1)
    volume_error = abs(volume / cad_volume - 1)
    if not projected and max(volume_error, errors.max()) > _MAX_REL_VOLUME_ERROR:
        raise _MeshQualityError("Mesh volume differs from the CAD solid by more than 1%. "
                                "Try a smaller mesh size.")
    a, b, c = points[triangles].transpose(1, 0, 2)
    areas = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    errors = np.abs(np.bincount(labels, weights=areas) / [face.area_mm2 for face in part.faces] - 1)
    if not np.all(np.isfinite(errors)) or (not projected and errors.max() > _MAX_REL_AREA_ERROR):
        face = part.faces[errors.argmax()]
        raise _MeshQualityError(f"Mesh area differs from CAD face F{face.index + 1} by more than 2%. "
                                "Try a smaller mesh size.", elements=len(tets), vertices=len(points),
                                max_face_area_error=float(errors.max()) if np.isfinite(errors).all() else None)
    return dict(volume_mm3=volume, cad_volume_mm3=cad_volume, volume_error=volume_error,
                max_face_area_error=float(errors.max()), min_quality=minimum, solid_count=len(regions))


def conflicts(part, spec):
    """Check global/local Sag vs. exact counts without requiring a live CAD handle."""
    from .sizing import Sizing
    return Sizing(part, spec).conflicts


def _mesh(gmsh, part, size, surface_size, progress, sizing=None, projected=False):
    progress(f"Tessellating PartBody faces at {surface_size:g} mm…")
    source = part.context.analysis_surface(0, surface_size)
    xyz, tri, faces = _check_surface(source, part.snapshot["bodies"][0]["metrics"])
    regions = source["regions"]
    progress(f"Meshing {len(regions)} solid(s) at {size:g} mm…")
    with _GMSH_LOCK:
        if gmsh.isInitialized():
            raise RuntimeError("Close the existing Gmsh session before starting a WATCAD mesh.")
        gmsh.initialize(readConfigFiles=False, interruptible=False)
        try:
            if sizing is None:
                result = _tetrahedralize(gmsh, xyz, tri, faces, regions, size)
            else:
                from .mesh_boundary import remesh, verify_distributions

                progress("Applying mesh specifications to CAD boundaries…")
                xyz, tri, faces, tracked, field = remesh(gmsh, xyz, tri, faces, sizing)
                _check_surface(dict(source, points=xyz, triangles=tri, triangle_face_ids=faces),
                               part.snapshot["bodies"][0]["metrics"])
                result = _tetrahedralize(gmsh, xyz, tri, faces, regions, size, field)
        except Exception as exc:
            raise ValueError(f"Gmsh could not mesh PartBody at {size:g} mm. {exc}") from exc
        finally:
            gmsh.finalize()
    points, tets, solids, triangles, labels = result
    triangles, labels = _boundary(tets, triangles, labels, solids, regions)
    quality = _quality(points, tets, solids, triangles, labels, part, regions, projected)
    if projected:
        quality["region_volumes"] = [r["volume"] for r in regions]
    quality.update(size_mm=size, surface_size_mm=surface_size)
    if sizing is not None:
        quality["distributions"] = verify_distributions(points, triangles, sizing, tracked)
    return dict(points=points, tets=tets, triangles=triangles, regions=solids,
                face_ids=np.array([f.index for f in part.faces])[labels], quality=quality)


def generate_mesh(part, size_mm, progress=print, *, spec=None, _projecting=False):
    """Return oriented, zero-based arrays and quality metrics for all PartBody solids."""
    size = float(size_mm)
    if not np.isfinite(size) or size <= 0:
        raise ValueError("Mesh size must be finite and positive in mm.")
    projected = bool(_projecting and spec and spec.get("order") == 2 and spec.get("geometry") == "curved")
    sizing = None
    if spec and (spec.get("local") or spec.get("sag_mm") or spec.get("min_size_mm")
                 or spec.get("max_size_mm") or not spec.get("curvature", True)
                 or spec.get("growth", 1.3) != 1.3
                 or (spec.get("geometry") == "curved" and
                     any(f.kind == "cylinder" for f in part.faces))):
        from .sizing import Sizing
        sizing = Sizing(part, spec)
        size = sizing.size
        if sizing.conflicts:
            c = sizing.conflicts[0]
            raise ValueError(f"{c['name']}: Requested {c['requested']} divisions, sag requires "
                             f"{c['minimum']}. Choose a priority.")
    metrics = part.snapshot["bodies"][0]["metrics"]
    if not metrics or not metrics["manifold"] or not metrics["solid_count"]:
        raise ValueError("Meshing requires a closed, manifold PartBody.")
    # Bound the native mesher's initial workload before allocating. Include
    # surface area and span for thin-walled and very slender parts.
    span = np.ptp(metrics["bounds"], axis=0).max()
    minimum = max((metrics["volume"] / 20000)**(1/3), (metrics["area"] / 35000)**.5, span / 20000)
    if size < minimum:
        raise ValueError(f"Estimated mesh too large. Increase mesh size to at least {minimum*1.01:.3g} mm.")
    try:
        import gmsh
    except (ImportError, OSError) as exc:
        raise RuntimeError("Gmsh is unavailable. Install WATCAD with the sim extra.") from exc

    try:
        return _mesh(gmsh, part, size, size, progress, sizing, projected)
    except _MeshQualityError as exc:
        if .8 * size < minimum:
            raise
        progress(f"{exc} Retrying once with a finer surface at the same volume target.")
    return _mesh(gmsh, part, size, .8 * size, progress, sizing, projected)
