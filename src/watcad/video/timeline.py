"""Continuous camera, discrete simulation. Never interpolate a mechanism solution."""
from bisect import bisect_right
from dataclasses import replace
import math

import numpy as np
from scipy.spatial.transform import Rotation, Slerp

from .model import CameraPose


def _basis(camera):
    z = np.subtract(camera.position, camera.focal_point, dtype=float)
    distance = np.linalg.norm(z)
    z /= distance
    x = np.cross(camera.up, z)
    x /= np.linalg.norm(x)
    return np.column_stack((x, np.cross(z, x), z)), distance


def orbit(camera, axis, degrees):
    """Rotate the eye, target and up vector rigidly around the saved world pivot."""
    pivot = np.array(camera.rotation_center)
    rot = Rotation.from_rotvec(np.asarray(axis) * (math.radians(degrees) / np.linalg.norm(axis)))

    def point(v):
        return tuple(float(x) for x in pivot + rot.apply(v - pivot))

    return replace(camera, position=point(camera.position), focal_point=point(camera.focal_point),
                   up=tuple(float(x) for x in rot.apply(camera.up)))


def resolve_orbits(keys):
    """An orbit specifies the end view, even for an angle larger than a full turn."""
    resolved = []
    for key in keys:
        if resolved and resolved[-1].transition == "Orbit":
            a = resolved[-1]
            key = replace(key, camera=orbit(a.camera, a.axis, a.angle))
        resolved.append(key)
    return tuple(resolved)


def _interpolate(a, b, f):
    def blend(x, y):
        return tuple(float((1-f)*u + f*v) for u, v in zip(x, y))

    ma, da = _basis(a)
    mb, db = _basis(b)
    orientation = Slerp([0, 1], Rotation.from_matrix([ma, mb]))(f).as_matrix()
    target = blend(a.focal_point, b.focal_point)
    eye = target + orientation[:, 2] * ((1-f)*da + f*db)
    zoom = math.exp((1-f)*math.log(a.parallel_scale) + f*math.log(b.parallel_scale))
    return CameraPose(tuple(map(float, eye)), target, tuple(map(float, orientation[:, 1])), zoom,
                      blend(a.rotation_center, b.rotation_center))


def sample(keys, t):
    """Interpolate between resolved keys. Hold the first and last outside their segment."""
    i = bisect_right(keys, t, key=lambda k: k.time) - 1
    a = keys[max(0, i)]
    if i < 0 or i == len(keys)-1 or t == a.time or a.transition == "Hold":
        return a.camera, a.scale
    b = keys[i+1]
    f = (t-a.time)/(b.time-a.time)
    if a.transition == "Smooth":
        f = f*f*(3-2*f)
    camera = (orbit(a.camera, a.axis, f*a.angle) if a.transition == "Orbit"
              else _interpolate(a.camera, b.camera, f))
    scale = None if a.scale is None or b.scale is None else (1-f)*a.scale + f*b.scale
    return camera, scale


def motion_indices(times, fps, speed, frames, loop):
    times = np.asarray(times, dtype=float)
    if (times.ndim != 1 or len(times) < 2 or not np.isfinite(times).all()
            or not (np.diff(times) > 0).all()):
        raise ValueError("Check the saved kinematics times.")
    elapsed = times-times[0]
    step = speed / fps
    duration = elapsed[-1]
    tol = min(1.e-8, np.diff(elapsed).min()*1.e-5)
    if loop and abs(round(duration/step)*step-duration) > tol:
        raise ValueError("The loop must span a whole number of video frames.")
    target = np.arange(frames) * step
    if loop:
        target %= duration
        target[duration - target <= tol] = 0
    else:
        target = np.minimum(target, duration)
    # Search both sides to allow for roundoff only. Do not truncate or round an
    # incompatible time to the nearest solved pose, including a short final step.
    indices = np.searchsorted(elapsed, target-tol)
    if (indices >= len(times)).any() or np.any(np.abs(elapsed[indices]-target) > tol):
        raise ValueError("A video frame falls between saved poses.")
    return indices


def compatible_rates(times, frames, loop):
    options = []
    for fps in (30, 50, 60, 25, 24):
        for speed in (1., .6, .5, .25, .3, 1.2, 2.):
            try:
                motion_indices(times, fps, speed, frames, loop)
            except ValueError:
                continue
            options.append(f"{fps} fps at {speed:g}×")
            break
    return options


class Timeline:
    def __init__(self, path, times=None, loopable=False):
        self.path = path
        keys = path.keys
        if keys[-1].transition == "Orbit" and keys[-1].time < path.duration:
            keys += (replace(keys[-1], time=path.duration, transition="Hold"),)
        self.keys = resolve_orbits(keys)
        self.indices = None
        if path.mode == "motion":
            if path.loop and not loopable:
                raise ValueError("Loop requires matching start and end poses and velocities.")
            try:
                self.indices = motion_indices(times, path.fps, path.speed, path.frames, path.loop)
            except ValueError as error:
                options = compatible_rates(times, path.frames, path.loop)
                hint = " Try " + " or ".join(options[:3]) + "." if options else " Check the source time step."
                raise ValueError(str(error) + hint) from None

    def camera_time(self, i):
        if not 0 <= i < self.path.frames:
            raise IndexError(i)
        # Keep timed cuts on their requested frame. Show the end pose on the
        # last frame without shifting earlier keys or resampling kinematics.
        return self.path.duration if i and i == self.path.frames-1 else i / self.path.fps

    def frame(self, i):
        pose, scale = sample(self.keys, self.camera_time(i))
        return pose, None if self.indices is None else int(self.indices[i]), scale
