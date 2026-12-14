import numpy as np

from watcad.rendering import BASIS, CAMERA, rasterize


def test_depth_buffer_is_independent_of_triangle_submission_order():
    # Identical projections at different depths must show the nearer triangle,
    # regardless of draw order (the failure mode of a painter-only renderer).
    screen = np.array([[10, 0, 1], [40, 0, 1], [25, 20, 1]], dtype=float)
    near = screen.copy()
    near[:, 2] = 4
    points = np.concatenate((screen @ BASIS.T, near @ BASIS.T))
    far_normal = CAMERA
    near_normal = CAMERA + np.array([.1, 0, 0])
    near_normal /= np.linalg.norm(near_normal)
    mesh = {"points": points, "triangles": [[0, 1, 2], [3, 4, 5]],
            "face_normals": [far_normal, near_normal], "edges": []}
    first, _ = rasterize(mesh, width=160)
    mesh["triangles"].reverse()
    mesh["face_normals"].reverse()
    second, _ = rasterize(mesh, width=160)
    np.testing.assert_array_equal(first, second)
    assert (first < .9).any()
