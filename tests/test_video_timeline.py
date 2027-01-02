"""Discrete simulation sampling, continuous camera interpolation and manual clocks."""
from dataclasses import replace
import numpy as np
import pytest

from watcad.video.manual import FrameClock, fit
from watcad.video.model import CameraPose, CameraPath, Keyframe
from watcad.video.timeline import Timeline, motion_indices, sample
from PySide6.QtGui import QImage

start = CameraPose((2., 0., 0.), (0., 0., 0.), (0., 0., 1.), 4.)
finish = replace(start, position=(0., 2., 0.), parallel_scale=16.)
path = CameraPath("x", "Camera Path.1", "motion", speed=.6, loop=True)
times = np.linspace(0., 1., 101)


def test_three_loops_at_slow_speed_and_compatible_realtime():
    movie = Timeline(path, times, True)
    expected = np.arange(0, 100, 2)
    assert path.frames == 150
    np.testing.assert_array_equal([movie.frame(i)[1] for i in range(150)], np.tile(expected, 3))
    np.testing.assert_array_equal(motion_indices(times+42, 50, 1, 50, True), expected)
    with pytest.raises(ValueError, match="velocities"):
        Timeline(path, times, False)
    with pytest.raises(ValueError, match="30 fps at 0.6"):
        Timeline(replace(path, speed=1), times, True)
    with pytest.raises(ValueError, match="between"):
        motion_indices(times, 60, 1, 60, False)
    with pytest.raises(ValueError, match="between"):
        motion_indices(np.delete(times, 4), 30, .6, 150, False)
    with pytest.raises(ValueError):
        motion_indices([0, 0], 30, .6, 1, True)
    indices = motion_indices(times, 30, .6, 150, False)
    assert set(indices[50:]) == {100}


def test_shortest_arc_with_logarithmic_zoom_and_scale():
    keys = (Keyframe(0, start, "Linear", scale=0), Keyframe(2, finish, scale=20))
    pose, scale = sample(keys, 1.)
    np.testing.assert_allclose(pose.position, (2**.5, 2**.5, 0), atol=1e-12)
    assert pose.parallel_scale == pytest.approx(8)
    assert scale == 10
    assert sample((replace(keys[0], transition="Hold"), keys[1]), 1.99) == (start, 0)
    assert sample(keys, 2) == (finish, 20)
    assert sample((replace(keys[0], transition="Smooth"), keys[1]), .5)[1] < 5
    clip = Timeline(replace(path, mode="results", keys=keys, duration=2))
    assert clip.frame(59) == (finish, None, 20)
    assert clip.frame(30)[2] == 10
    with pytest.raises(IndexError):
        clip.frame(60)


def test_hold_cut_uses_exact_output_time():
    keys = (Keyframe(0, start, "Hold"), Keyframe(4, finish))
    clip = Timeline(replace(path, mode="part", keys=keys))
    assert clip.frame(119)[0] == start
    assert clip.frame(120)[0] == finish


def test_signed_multiturn_orbit_world_pivot_continuity_and_json_roundtrip():
    camera = replace(start, position=(3., 0., 0.), focal_point=(1., 0., 0.))
    key = Keyframe(0, camera, "Orbit", angle=-720)
    p = replace(path, mode="part", keys=(key,))
    assert CameraPath.from_dict(p.to_dict()) == p
    keys = Timeline(p).keys
    quarter, _ = sample(keys, p.duration/8)
    np.testing.assert_allclose(quarter.position, (0, -3, 0), atol=1e-12)
    np.testing.assert_allclose(quarter.focal_point, (0, -1, 0), atol=1e-12)
    np.testing.assert_allclose(keys[-1].camera.position, camera.position, atol=1e-12)
    join = Timeline(replace(p, keys=(key, Keyframe(2., finish), Keyframe(3., start)))).keys
    np.testing.assert_allclose(sample(join, 2.)[0].position, sample(join, 2.-1e-10)[0].position, atol=1e-8)


@pytest.mark.parametrize("bad", [dict(width=103), dict(speed=float("nan")), dict(duration=-1),
                                   dict(name=""), dict(keys=()), dict(keys=path.keys*2),
                                   dict(display={"scale": float("inf")})])
def test_invalid_paths_fail_closed(bad):
    with pytest.raises(ValueError):
        replace(path, **bad)


def test_private_pause_and_backpressure():
    class Capture:
        protected = False

        def surfaces(self):
            return None if self.protected else []

        def frame(self, dialogs):
            assert not self.protected
            return object()

    clock, capture = FrameClock(10, 6), Capture()
    first = clock.next(0, capture)
    assert clock.next(.22, capture) is first
    assert clock.next(.22, capture) is not first
    assert clock.repeats == 1
    capture.protected = True
    assert clock.next(.25, capture) is None
    capture.protected = False
    assert clock.next(60.25, capture) is None
    assert clock.next(60.31, capture) is not None
    assert clock.captured == 4


def test_crop_preserves_aspect_and_native_pixels():
    image = QImage(200, 100, QImage.Format_RGB32)
    image.fill(0xffff0000)
    frame = fit(image, 200, 100, (0., 0., .5, 1.))
    assert frame.pixelColor(0, 0).name() == "#152331"
    assert frame.pixelColor(50, 0).name() == "#ff0000"


def test_slow_encoder_retains_real_samples_instead_of_freezing_first_frame():
    class Capture:
        def surfaces(self):
            return []

        def frame(self, dialogs):
            return self.now

    clock, capture = FrameClock(10, 8), Capture()
    recorded = []
    for i in range(8):
        capture.now = i * .21
        recorded.append(clock.next(capture.now, capture))
    # The sample obtained at 0.21 s belongs on frame 2. By the time that
    # frame can be sent, the wall clock already points at frame 4.
    assert recorded == [0., 0., .21, .21, .21, .21, .63, 1.47]
    assert clock.repeats == 4
