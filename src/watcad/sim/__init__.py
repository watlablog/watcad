"""Headless linear static analysis and 3-D rigid-body kinematics."""
from .part import Face, Part, load_part
from .result import Result, load_result
from .mesh_api import MeshSpecification, QualityReport
from .study import StaticStudy
from .document import SimulationDocument


def __getattr__(name):
    if name in ("MechanismModel", "KinematicsStudy", "KinematicsResult"):
        from . import mechanism
        return getattr(mechanism, name)
    raise AttributeError(name)


__all__ = [
    "Face", "Part", "load_part", "StaticStudy", "Result", "load_result",
    "SimulationDocument", "MeshSpecification", "QualityReport",
    "MechanismModel", "KinematicsStudy", "KinematicsResult",
]
