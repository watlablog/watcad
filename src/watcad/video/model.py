"""Camera paths are document annotations. Images and local filenames never enter the file."""
from dataclasses import asdict, dataclass, field
import json
from math import isfinite

from ..viewdata import VIEW_MODES

FPS = (24, 25, 30, 50, 60)
CODECS = ("H.264", "MPEG-4")
TRANSITIONS = ("Smooth", "Linear", "Hold", "Orbit")
MODES = ("part", "product", "setup", "mesh", "results", "motion")

Vector = tuple[float, float, float]


def _number(x):
    return type(x) in (int, float) and abs(x) < 1e30 and isfinite(x)


def _vector(value):
    if not isinstance(value, (tuple, list)) or len(value) != 3 or not all(map(_number, value)):
        raise ValueError("Invalid camera vector.")
    return tuple(value)


@dataclass(frozen=True)
class CameraPose:
    position: Vector = (0., 0., 1.)
    focal_point: Vector = (0., 0., 0.)
    up: Vector = (0., 1., 0.)
    parallel_scale: float = 1.
    rotation_center: Vector = (0., 0., 0.)

    def __post_init__(self):
        for k in ("position", "focal_point", "up", "rotation_center"):
            object.__setattr__(self, k, _vector(getattr(self, k)))
        x, y, z = (a-b for a, b in zip(self.position, self.focal_point))
        u, v, w = self.up
        if (not _number(self.parallel_scale) or self.parallel_scale <= 0 or
                max(abs(y*w-z*v), abs(z*u-x*w), abs(x*v-y*u)) < 1e-12):
            raise ValueError("Invalid camera direction or zoom.")


@dataclass(frozen=True)
class Keyframe:
    time: float
    camera: CameraPose
    transition: str = "Smooth"
    axis: Vector = (0., 0., 1.)
    angle: float = 360.
    scale: float | None = None

    def __post_init__(self):
        object.__setattr__(self, "axis", _vector(self.axis))
        if (not isinstance(self.camera, CameraPose) or not _number(self.time) or self.time < 0
                or self.transition not in TRANSITIONS or not _number(self.angle) or abs(self.angle) > 36000
                or max(map(abs, self.axis)) < 1e-12
                or self.scale is not None and (not _number(self.scale) or not 0 <= self.scale <= 1.e6)):
            raise ValueError("Invalid camera keyframe.")


def validate_output(width, height, fps, duration, codec):
    if any(type(n) is not int or n % 2 or not 64 <= n <= 8192 for n in (width, height)) or width*height > 16777216:
        raise ValueError("Use even dimensions from 64 to 8192 pixels, up to 16 megapixels.")
    if type(fps) is not int or fps not in FPS or codec not in CODECS:
        raise ValueError("Unsupported frame rate or codec.")
    if not _number(duration) or not 1/fps <= duration <= 3600:
        raise ValueError("Duration must be between one frame and one hour.")


def _display(mode, data):
    """Accept only view parameters. No filenames or unbounded arbitrary settings."""
    if mode in ("part", "product", "motion"):
        style = data.get("style", "edges")
        if set(data) - {"style"} or not isinstance(style, str) or style not in VIEW_MODES:
            raise ValueError("Invalid video rendering style.")
    else:
        allowed = {"show_setup", "labels", "plane"}
        if mode == "results":
            allowed.update(("edges", "reference", "scale", "field", "transparency", "limits"))
        if set(data) - allowed or any(type(data.get(k, False)) is not bool
                                     for k in ("show_setup", "labels", "edges", "reference")):
            raise ValueError("Invalid simulation display settings.")
        if "plane" in data:
            plane = data["plane"]
            if (not isinstance(plane, (tuple, list)) or len(plane) != 2
                    or max(map(abs, _vector(plane[1]))) < 1.e-10):
                raise ValueError("Invalid section plane.")
            _vector(plane[0])
        if "limits" in data:
            limits = data["limits"]
            if (not isinstance(limits, (tuple, list)) or len(limits) != 2
                    or not all(map(_number, limits)) or limits[0] >= limits[1]):
                raise ValueError("Invalid comparison range.")
        field = data.get("field", "Displacement [mm]")
        scale = data.get("scale", 1.)
        opacity = data.get("transparency", 75)
        if (not isinstance(field, str) or not field.strip() or len(field) > 128 or not field.isprintable()
                or not _number(scale) or not 0 <= scale <= 1.e6
                or type(opacity) is not int or not 0 <= opacity <= 100):
            raise ValueError("Invalid video result settings.")
    return json.loads(json.dumps(data, allow_nan=False))


@dataclass(frozen=True)
class CameraPath:
    id: str
    name: str
    mode: str
    keys: tuple[Keyframe, ...] = (Keyframe(0., CameraPose()),)
    case_id: str = ""
    mesh_id: str = ""
    display: dict = field(default_factory=dict)
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration: float = 5.
    codec: str = CODECS[0]
    speed: float = 1.
    loop: bool = False

    def __post_init__(self):
        if (not all(isinstance(s, str) and len(s) <= 256 and s == s.strip() and s.isprintable()
                    for s in (self.id, self.name, self.case_id, self.mesh_id))
                or not self.id or not self.name or self.mode not in MODES):
            raise ValueError("Invalid camera path name, ID or source.")
        validate_output(self.width, self.height, self.fps, self.duration, self.codec)
        if (not _number(self.speed) or not 0 < self.speed <= 100 or type(self.loop) is not bool
                or not isinstance(self.display, dict)):
            raise ValueError("Invalid playback speed or display settings.")
        object.__setattr__(self, "display", _display(self.mode, self.display))
        if (not isinstance(self.keys, tuple) or not 1 <= len(self.keys) <= 4096
                or not all(isinstance(k, Keyframe) for k in self.keys)
                or any(b.time <= a.time for a, b in zip(self.keys, self.keys[1:]))
                or self.keys[-1].time > self.duration):
            raise ValueError("Use distinct keyframe times inside the video duration.")
        if self.mode == "results" and any(k.scale is None for k in self.keys):
            raise ValueError("Set a deformation scale for each result keyframe.")

    @property
    def frames(self):
        return round(self.fps * self.duration)

    def to_dict(self):
        # Canonicalise tuple-valued vectors and nested style settings for JSON.
        return json.loads(json.dumps(asdict(self), allow_nan=False))

    @classmethod
    def from_dict(cls, data):
        try:
            if not isinstance(data, dict) or set(data) != set(cls.__dataclass_fields__):
                raise ValueError("Invalid camera path fields.")
            raw = data["keys"]
            if not isinstance(raw, list) or len(raw) > 4096:
                raise ValueError("Invalid camera keys.")
            keys = []
            for k in raw:
                if set(k) != set(Keyframe.__dataclass_fields__) or set(k["camera"]) != set(CameraPose.__dataclass_fields__):
                    raise ValueError("Invalid keyframe fields.")
                keys.append(Keyframe(**{**k, "camera": CameraPose(**k["camera"])}))
            return cls(**{**data, "keys": tuple(keys)})
        except (KeyError, TypeError, OverflowError, RecursionError) as exc:
            raise ValueError("Invalid camera path data.") from exc
