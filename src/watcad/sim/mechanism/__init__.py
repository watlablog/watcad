"""Headless rigid-body mechanism definitions and prescribed 3-D kinematics."""
from .adapters import Capabilities, SolverAdapter
from .cases import ConstantVelocity, Drive, KinematicsStudy
from .compiler import CompiledMechanism, MechanismCompiler
from .diagnostics import Diagnostic, MechanismError
from .kinematics import NativeKinematics, diagnose, solve
from .model import DOFS, Body, Coupling, Joint, Marker, MechanismModel
from .results import KinematicsResult
from .specification import validate_intent, validate_spec

RigidBody = Body

__all__ = [
    "Capabilities", "SolverAdapter", "NativeKinematics", "Body", "CompiledMechanism", "ConstantVelocity", "Coupling", "DOFS",
    "Diagnostic", "Drive", "Joint", "KinematicsResult", "KinematicsStudy",
    "Marker", "MechanismCompiler", "MechanismError", "MechanismModel", "RigidBody",
    "diagnose", "solve", "validate_intent", "validate_spec",
]
