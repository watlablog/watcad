"""Linear static analysis. No GUI or mesher is imported by the headless API."""
from .part import Face, Part, load_part
from .result import Result, load_result
from .mesh_api import MeshSpecification, QualityReport
from .study import StaticStudy
from .document import SimulationDocument

__all__ = ["Face", "Part", "load_part", "StaticStudy", "Result", "load_result", "SimulationDocument", "MeshSpecification", "QualityReport"]
