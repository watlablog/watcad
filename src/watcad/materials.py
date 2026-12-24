"""Part-wide isotropic materials. The public API is independent of Qt and VTK."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from sys import float_info
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .document import History, PartDocument


DEFAULT_DENSITY = 1000.0  # kg/m³, for mass estimates without an assigned material

# Retain these source IDs when extending the catalogue. The Part stores the
# actual working values as well as their provenance, never a live catalogue link.
_REFERENCES = {
    "SS400": "JFE Steel · Structural steel constants, §4-1",
    "SUS304": "Japan Stainless Steel Association · Q7 and physical properties",
    "A5052": "Kabuku Connect · A5052 material selection guide",
}


@dataclass(frozen=True)
class Material:
    """Density in kg/m³, Young's modulus in GPa, dimensionless Poisson's ratio."""

    name: str
    density: float
    young_modulus_gpa: float
    poisson_ratio: float
    preset_id: str
    reference: str | None = None

    def __post_init__(self):
        if not isinstance(self.preset_id, str) or self.preset_id not in _REFERENCES:
            raise ValueError("Unknown material preset.")
        if self.reference is None:
            object.__setattr__(self, "reference", _REFERENCES[self.preset_id])
        elif (not isinstance(self.reference, str) or not self.reference.strip()
              or not self.reference.isprintable() or len(self.reference) > 256):
            raise ValueError("Invalid material reference.")
        if (not isinstance(self.name, str) or not self.name.strip() or not self.name.isprintable()
                or len(self.name) > 128):
            raise ValueError("Enter a material name of 1 to 128 printable characters.")
        for key in ("density", "young_modulus_gpa", "poisson_ratio"):
            value = getattr(self, key)
            if type(value) not in (int, float) or not -float_info.max <= value <= float_info.max:
                raise ValueError("Material properties must be finite numbers.")
            object.__setattr__(self, key, float(value))
        if self.density <= 0 or self.young_modulus_gpa <= 0:
            raise ValueError("Density and Young's modulus must be positive.")
        if not -1 < self.poisson_ratio < .5:
            raise ValueError("Poisson's ratio must be greater than −1 and less than 0.5.")

    @property
    def modified(self) -> bool:
        return self != preset(self.preset_id)


# Representative room-temperature properties. See docs/manual/materials.md.
_PRESETS = {
    "SS400": Material("SS400", 7850., 205., .30, "SS400"),
    "SUS304": Material("SUS304", 7930., 193., .30, "SUS304"),
    "A5052": Material("A5052", 2680., 68., .33, "A5052"),
}


def presets() -> tuple[Material, ...]:
    """Return immutable defaults in the same order as Apply Material."""
    return tuple(_PRESETS.values())


def preset(identifier: str) -> Material:
    if not isinstance(identifier, str) or identifier not in _PRESETS:
        raise ValueError("Unknown material preset.")
    return _PRESETS[identifier]


def to_record(material: Material) -> dict:
    return asdict(material)


def from_record(record: dict) -> Material:
    if not isinstance(record, dict) or set(record) != {
        "name", "density", "young_modulus_gpa", "poisson_ratio", "preset_id", "reference"
    }:
        raise ValueError("Invalid material definition.")
    if record["reference"] is None:
        raise ValueError("Invalid material reference.")
    return Material(**record)


def density_for(document: PartDocument) -> float:
    return document.material.density if document.material is not None else DEFAULT_DENSITY


def set_material(history: History, material: Material | None) -> bool:
    """Assign, replace, or clear the material as one undoable, geometry-free edit."""
    from .measurement import inertia

    if material is not None and not isinstance(material, Material):
        raise ValueError("Select a material or use None to clear the assignment.")
    if history.document.material == material:
        return False
    draft = history.draft()
    draft.material = material
    # Only refresh linked mass properties. A previous geometry build may have
    # cached results for an older set of annotations. Never replay those here.
    results = {}
    for record in draft.measures:
        if record["kind"] == "inertia" and not record["fixed"] and not record["error"]:
            results[record["id"]] = inertia(draft, history.snapshot, record["targets"])
    history.commit(draft, dict(history.snapshot, measure_results=results))
    return True


def mass_properties(history: History, *, body_id: int | None = None) -> dict:
    """Measure the Part or a single Body using the current validated geometry.

    The results use mm, mm², mm³, kg/m³, kg and kg·mm², as in Measure Inertia.
    """
    from .measurement import inertia

    if body_id is not None and (type(body_id) is not int or body_id < 0):
        raise ValueError("Select a valid Body ID.")
    target = {"kind": "part"} if body_id is None else {"kind": "body", "id": body_id}
    return inertia(history.document, history.snapshot, [target])
