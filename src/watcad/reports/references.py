"""Resolve only explicitly bound, retained outputs. Never interpret a Python expression."""
from datetime import datetime
from functools import partial
import json
import math
import re

from .render import Resolved, expressions

_NAME = r'(?P<alias>[^\W\d]\w*)'
_KEY = r'(?:\.(?P<key>[^\W\d]\w*)|\[(?P<index>\d{1,6}|"(?:[^"\\]|\\.)*")\])?'
_FORMAT = r'(?:\s*[:|]\s*(?P<fmt>,?(?:\.\d{1,2})?[efgEFG%])(?P<unit>\s+unit)?)?'
_SCRIPT = re.compile(_NAME + r'\.(?P<kind>values|figures|executed_at|elapsed_s|status)' + _KEY + _FORMAT)
_CAPTURE = re.compile(r'captures\[("(?:[^"\\]|\\.)*")\]')


def number(value, fmt=None, unit="", with_unit=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid numeric output.")
    fmt = fmt or ".8g"
    if fmt.endswith("%") and unit == "%":
        return format(value, fmt[:-1] + "f") + "%"
    if fmt.endswith("%") and not math.isfinite(value * 100.):
        raise ValueError("Percentage out of range.")
    return format(value, fmt) + (f" {unit}" if with_unit and unit and not fmt.endswith("%") else "")


def _local(stamp):
    return datetime.fromisoformat(stamp).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


def figure_png(plot):
    from .images import from_rgba
    return from_rgba(*plot).data


def outputs(entry):
    """List choices for the insert dialog. Stable scalar keys, exact labels, or figure slots."""
    if entry.result and entry.keep_results:
        result = entry.result
        names = json.loads(result.metadata).get("outputs", {})
        keys = {v: k for k, v in names.get("values", {}).items()}
        for i, (name, _, unit) in enumerate(result.values):
            suffix = "." + keys[i] if i in keys else "[" + json.dumps(name, ensure_ascii=False) + "]"
            yield f"Value · {name}  {unit}", ".values" + suffix
        if result.values:
            yield "Table · All values", ".values"
        for name in names.get("figures", {}):
            yield "Figure · " + name, ".figures[" + json.dumps(name, ensure_ascii=False) + "]"
        for i in range(len(result.plots)):
            yield f"Figure · Index {i}", f".figures[{i}]"
        for kind in ("executed_at", "elapsed_s", "status"):
            yield kind, "." + kind


def _published(result, match, state, meta):
    kind, key, index, spec, unit = match.group("kind", "key", "index", "fmt", "unit")
    mapping = meta.get("outputs", {}).get(kind, {})
    if index is not None:
        index = json.loads(index)
    if kind == "values":
        if key is None and index is None and not spec:
            return Resolved(table=(("Name", "Value", "Unit"),
                                   *((k, number(v), u) for k, v, u in result.values)))
        if key is not None:
            i = mapping[key]
        else:
            i = next(i for i, row in enumerate(result.values) if row[0] == index)
        _, value, label = result.values[i]
        return Resolved(text=number(value, spec, label, unit), tooltip=label)
    if kind == "figures" and not spec:
        i = index if type(index) is int else mapping[key or index]
        return Resolved(image=partial(figure_png, result.plots[i]))
    if index is None and key is None:
        if kind == "elapsed_s":
            return Resolved(text=number(meta["elapsed_s"], spec, "s", unit))
        if kind == "executed_at" and not spec:
            return Resolved(text=_local(meta["time"]))
        if kind == "status" and not spec:
            return Resolved(text=state)
    raise ValueError("Unsupported output selector.")


class Resolver:
    """Immutable inputs captured on the GUI thread, safe to render asynchronously."""

    def __init__(self, library, entry, scripts, states=None):
        self.library, self.entry, self.scripts = library.copy(), entry, scripts.copy()
        self.bindings = {b.alias: b for b in entry.bindings}
        self.states = dict(states or {})
        self.metadata = {}

    def preview_inputs(self):
        """Compare bound results and image revisions without reading image data."""
        assets = {use.asset for use in self.entry.usages}
        targets = []
        for binding in self.entry.bindings:
            uid = binding.target
            if binding.kind == "capture":
                item = self.library.captures.get(uid)
                if item:
                    assets.add(item.asset)
            else:
                item = self.scripts.items.get(uid)
            targets.append((binding, item, self.states.get(uid, "Up to date")))
        return self.entry.usages, targets, {uid: self.library.assets.get(uid) for uid in assets}

    def __call__(self, expr, occurrence=-1):
        from dataclasses import replace
        try:
            if expr.startswith("asset://"):
                uid = expr[8:]
                asset = self.library.assets.get(uid)
                if not asset:
                    return Resolved(error="Missing Asset · " + uid)
                stamp = asset.created_at
                if 0 <= occurrence < len(self.entry.usages):
                    use = self.entry.usages[occurrence]
                    if use.asset == uid:
                        stamp = use.inserted_at
                return Resolved(image=partial(bytes, asset.blob), tooltip="Inserted · " + _local(stamp))
            capture = _CAPTURE.fullmatch(expr)
            match = _SCRIPT.fullmatch(expr)
            if not capture and not match:
                return Resolved(error="Unsupported reference · " + expr[:128])
            alias = json.loads(capture[1]) if capture else match["alias"]
            if not alias.isidentifier() or len(alias) > 128:
                return Resolved(error="Broken Reference · Invalid alias")
            binding = self.bindings.get(alias)
            if not binding or not binding.target or binding.kind != ("capture" if capture else "script"):
                return Resolved(error="Broken Reference · Rebind " + alias)
            uid = binding.target
            state = self.states.get(uid, "Up to date")
            if capture:
                view = self.library.captures[uid]
                result = self("asset://" + view.asset)
                if result.image:
                    result = replace(result, tooltip="Captured · " + _local(view.updated_at))
            else:
                entry = self.scripts.items[uid]
                if entry.kind != "script":
                    return Resolved(error="Broken Reference · Rebind " + alias)
                if not entry.keep_results or not entry.result:
                    return Resolved(error=f"Not Executed · Enable Keep Results and run {alias}.")
                if uid not in self.metadata:
                    self.metadata[uid] = json.loads(entry.result.metadata)
                result = _published(entry.result, match, state, self.metadata[uid])
            return result if state == "Up to date" or result.error else replace(result, error=f"{state} · {alias}")
        except (KeyError, IndexError, TypeError, ValueError, StopIteration, OverflowError, OSError):
            return Resolved(error=f"Broken Reference · Missing or invalid output {expr[:128]}")

    def status(self):
        stale = ""
        for expr in dict.fromkeys(expressions(self.entry.source)):
            error = self(expr).error
            if error:
                state = error.partition(" · ")[0]
                if state in ("Update Required", "Running", "Environment Mismatch"):
                    stale = state
                else:
                    return state if state in ("Missing Asset", "Broken Reference", "Not Executed") else "Error"
        return stale or "Up to date"
