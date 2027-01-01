import numpy as np

from watcad.rendering import BASIS, CAMERA, rasterize, rasterize_view


def test_custom_view_preserves_color_and_culls_back_faces():
    mesh = {"points": [[-1., -1., 0.], [1., -1., 0.], [0., 1., 0.]],
            "triangles": [[0, 1, 2]], "face_normals": [[0., 0., 1.]]}
    bounds = np.array([2., 1.])
    colors = [[.1, .2, .3]]
    image = rasterize_view(mesh, 100, np.eye(3), -bounds, bounds, colors, background=1)
    assert image.shape == (50, 100, 3)
    np.testing.assert_array_equal(image[25, 50], colors[0])
    np.testing.assert_array_equal(image[0, 0], np.ones(3))
    back = rasterize_view(mesh, 100, np.diag([-1., 1., -1.]), -bounds, bounds, colors)
    np.testing.assert_array_equal(back, np.ones_like(image))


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
