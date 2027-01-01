"""Read-only value views in the script process. No live CAD objects or callbacks."""

from collections.abc import Mapping
import json
from numbers import Real

from .figures import ImageWriter, install_capture
from .records import encode, validate_values


class _View:
    __slots__ = ("_api", "_raw", "_path")

    def __init__(self, api, raw, path):
        self._api, self._raw, self._path = api, raw, path

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name in self._raw:
            return self._api._wrap(self._raw[name], (*self._path, name))
        case = self._raw.get("$case")
        if case and self._api._records[f"case:{case}"].get("kind") == "Kinematics":
            if name in ("time", "body", "joint", "marker"):
                return getattr(self._api._numeric(case), name)
            raise AttributeError(f"Kinematics result has no property {name!r}.")
        if case and name in ("arrays", "path", "probe", "centroids", "evaluate"):
            numerical = self._api._numeric(case)
            if name == "evaluate" and "$evaluation" in self._raw:
                self._api._read((*self._path, "$evaluation"))
                return lambda: numerical.evaluate(self._raw["$evaluation"])
            if name != "evaluate":
                return getattr(numerical, name)
        raise AttributeError(f"{self._path[0]} has no property {name!r}.")

    def __getitem__(self, name):
        return getattr(self, name)

    def __repr__(self):
        self._api._read(self._path)
        return f"<{self._raw.get('name', self._path[0])}: " + ", ".join(
            k for k in self._raw if not k.startswith("$")) + ">"


class _References(Mapping):
    def __init__(self, api, aliases):
        self._api, self._aliases = api, aliases

    def __getitem__(self, alias):
        self._api._read(("@refs", alias))
        if alias not in self._aliases:
            raise KeyError(f"Add {alias!r} in References before running this script.")
        return self._api._target(self._aliases[alias])

    def __iter__(self):
        self._api._read(("@refs",))
        return iter(self._aliases)

    def __len__(self):
        self._api._read(("@refs",))
        return len(self._aliases)


class ScriptAPI:
    """One run of wcad. Record actual reads, including dynamic indexing."""

    def __init__(self, folder, *, capture_plots=False):
        self._folder = folder
        self._images = ImageWriter(folder)
        self._finish_images = (install_capture(folder, self._images) if capture_plots
                               else self._images.finish)
        path = folder / "inputs.json"
        payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self._records = payload.get("records", {})
        self._folders = payload.get("folders", {})
        self._prepared = {}
        self._reads, self._values = set(), {}
        self._keys, self._names = {}, {}
        self.refs = _References(self, payload.get("aliases", {}))

    def _read(self, path):
        if len(self._reads) >= 8192:
            # Bound the report even for scripts enumerating an entire assembly.
            self._reads = {("*",)}
        if ("*",) not in self._reads:
            self._reads.add(path)

    def _target(self, key):
        if key not in self._records:
            raise RuntimeError(f"{key} is unavailable. Check the document and Rebind in References.")
        record = self._records[key]
        if "$error" in record:
            raise RuntimeError(record["$error"])
        if "$revision" in record:
            self._read((key, "$revision"))
        self._read((key, "@exists"))
        return _View(self, record, (key,))

    @property
    def part(self):
        return self._target("part")

    @property
    def product(self):
        return self._target("product")

    @property
    def sim(self):
        return self._target("sim")

    def _wrap(self, value, path):
        if isinstance(value, dict):
            if "$error" in value:
                raise RuntimeError(value["$error"])
            if "$ref" in value:
                self._read(path)
                return self._target(value["$ref"])
            if "$array" not in value:
                return _View(self, value, path)
            import numpy as np
            self._read(path)
            array = np.asarray(value["$array"])
            array.flags.writeable = False
            return array
        if isinstance(value, list):
            self._read((*path, "@order"))
            return tuple(self._wrap(v, (*path, i)) for i, v in enumerate(value))
        self._read(path)
        return value

    def _numeric(self, uid):
        self._target(f"results:{uid}")
        if uid not in self._folders:
            name = self._records[f"case:{uid}"]["name"]
            raise RuntimeError(f"Enable Include Numerical Data for {name} in References, then run again.")
        if uid not in self._prepared:
            directory = self._folder / self._folders[uid]
            if self._records[f"case:{uid}"].get("kind") == "Kinematics":
                from .mechanism import load_motion
                self._prepared[uid] = load_motion(directory)
            else:
                from .simulation import NumericalResult
                self._prepared[uid] = NumericalResult(directory)
        return self._prepared[uid]

    def publish(self, name, value, unit="", *, key=None):
        """Add one scalar to the Values table. Nothing is written to the CAD model."""
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError("Publish a real scalar, not a sequence or a Boolean.")
        row = (name, float(value), unit)
        validate_values((row,))
        if name in self._values or len(self._values) >= 4096:
            raise ValueError("Use a unique name for each of at most 4096 values.")
        if key is not None:
            if not isinstance(key, str) or not key.isidentifier() or len(key) > 128 or key in self._keys:
                raise ValueError("Use a unique identifier as the value key.")
            self._keys[key] = len(self._values)
        self._values[name] = row

    def _check_name(self, name):
        if name is not None and (not isinstance(name, str) or not name.strip() or not name.isprintable()
                                 or len(name.encode()) > 256 or name in self._names):
            raise ValueError("Choose a unique, nonempty figure name.")

    def publish_figure(self, fig, *, name=None):
        """Publish a named Matplotlib snapshot and remove it from the pyplot show queue."""
        self._check_name(name)
        self._images.publish_figure(fig)
        if name is not None:
            self._names[name] = self._images.count - 1

    def publish_image(self, image, *, name=None):
        """Append a NumPy RGB(A) image, uint8 or floating point in [0, 1]."""
        self._check_name(name)
        self._images.publish_image(image)
        if name is not None:
            self._names[name] = self._images.count - 1

    def _finish(self):
        self._finish_images()
        report = dict(values=list(self._values.values()), reads=sorted(self._reads, key=repr))
        if self._keys or self._names:
            report["outputs"] = dict(values=self._keys, figures=self._names)
        with (self._folder / "published.json").open("x", encoding="utf-8") as stream:
            stream.write(encode(report))
