"""Conforming local refinement on patches without a single planar chart."""
from collections import defaultdict

import numpy as np


def _split(xyz, tri, labels, split):
    """Split every marked edge on both incident triangles, retaining orientation."""
    cells, owners = [], []
    for t, owner in zip(tri, labels, strict=True):
        a, b, c = t
        ab, bc, ca = (split.get((min(i, j), max(i, j))) for i, j in ((a, b), (b, c), (c, a)))
        count = sum(m is not None for m in (ab, bc, ca))
        if count == 0:
            cells.append(t)
        elif count == 3:
            cells.extend(((a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)))
        else:
            # Rotate a single marked edge to AB, or two to AB and BC.
            while ab is None or ca is not None:
                a, b, c = b, c, a
                ab, bc, ca = bc, ca, ab
            if bc is None:
                cells.extend(((a, ab, c), (ab, b, c)))
            else:
                cells.append((ab, b, bc))
                if np.linalg.norm(xyz[ab]-xyz[c]) <= np.linalg.norm(xyz[bc]-xyz[a]):
                    cells.extend(((a, ab, c), (ab, bc, c)))
                else:
                    cells.extend(((a, ab, bc), (a, bc, c)))
        owners.extend([owner] * (count + 1))
    return np.asarray(cells), np.asarray(owners)


def refine(xyz, tri, labels, sizing, charts):
    """Preserve trims on pierced cylinders and freeform patches.

    Split the native triangulation before chart meshing. A midpoint on two
    different CAD faces belongs to their common trimmed edge, so both sides
    acquire exactly one node there. March until every marked chord is resolved.
    """
    for _ in range(14):
        pairs = tri[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        pairs.sort(axis=1)
        faces = np.repeat(labels, 3)
        order = np.lexsort(pairs.T)
        left, right = order[::2], order[1::2]
        needs = ~np.isin(faces[left], list(charts)) | ~np.isin(faces[right], list(charts))
        groups = defaultdict(list)
        for i, j in zip(left[needs], right[needs], strict=True):
            a, b = faces[i], faces[j]
            if a == b:
                groups["face", a].append(i)
            else:
                owner = sizing.owner(a, b, xyz[pairs[i]])
                if owner is not None:
                    groups["edge", owner].append(i)

        split, new = {}, []
        for (kind, index), ids in groups.items():
            if kind == "face":
                h = sizing.sizes.get(("face", index))
                sag = sizing.sags.get(("face", index), sizing.sag)
            else:
                targets = [("edge", index), *(("face", f) for f in sizing.adjacent[index])]
                h = min((sizing.sizes[k] for k in targets if k in sizing.sizes), default=None)
                sag = sizing.edge_sag(index)
            if h is None and sag is None:
                continue
            ij = pairs[ids]
            first, last = xyz[ij].transpose(1, 0, 2)
            mids = .5 * (first + last)
            projected = np.asarray(sizing.part.context.project_mesh(kind, index, mids.tolist()))
            marked = np.zeros(len(ij), dtype=bool)
            if h is not None:
                marked |= np.linalg.norm(last-first, axis=1) > h * 1.3
            if sag is not None:
                marked |= np.linalg.norm(projected-mids, axis=1) > sag
            for edge, point in zip(ij[marked], projected[marked], strict=True):
                split[tuple(edge)] = len(xyz) + len(new)
                new.append(point)
        if not new:
            return xyz, tri, labels
        if len(xyz) + len(new) > 120000:
            raise ValueError("Refined CAD surface too large. Increase local size or sag.")
        xyz = np.vstack((xyz, new))
        tri, labels = _split(xyz, tri, labels, split)
    raise ValueError("Unable to satisfy the local size or sag on a trimmed surface.")
