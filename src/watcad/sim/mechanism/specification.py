"""Declarative SI inputs for review by Python/AI clients. No execution or live edits.

References are IDs, never display names. This is an exchange format for a
single draft study, independent of the multi-study document format.
"""
from uuid import UUID

import numpy as np

from .cases import KinematicsStudy, _drive
from .model import (COUPLING_PARAMETERS, DOFS, Body, Joint, Marker, MechanismModel,
                    _coupling, _mass, _name, _number, _pose, _updated)


def validate_intent(case, *, mechanism_id, mechanism_version, case_id, case_version, mode):
    """Check the live edit target; return the affected case IDs and names for review."""
    if mode not in ("shared", "fork"):
        raise ValueError("An explicit shared or fork edit mode is required.")
    if (mechanism_id, mechanism_version, case_id, case_version) != (
            case.model.id, case.model.version, case.id, case.version):
        raise ValueError("The target mechanism or case changed. Review the proposal again.")
    return case.model.affected_cases if mode == "shared" else ((case.id, case.name),)


def _identity(item):
    return dict(id=item.id, name=item.name)


def model_spec(model):
    return dict(
        **_identity(model), version=model.version, ground_id=model.ground.id,
        bodies=[dict(**_identity(b), pose=b.pose.tolist(), instance_id=b.instance_id,
                     mass_kg=b.mass_kg, center_m=None if b.center_m is None else list(b.center_m),
                     inertia_kg_m2=None if b.inertia_kg_m2 is None else [list(row) for row in b.inertia_kg_m2])
                for b in model.bodies.values()],
        markers=[dict(**_identity(m), body_id=m.body_id, pose=m.pose.tolist())
                 for m in model.markers.values()],
        joints=[dict(**_identity(j), kind=j.kind, a=j.a, b=j.b) for j in model.joints.values()],
        couplings=[dict(**_identity(c), kind=c.kind, joint1=c.terms[1][0], joint2=c.terms[0][0],
                        parameters=dict(zip(COUPLING_PARAMETERS[c.kind], c.parameters)))
                   for c in model.couplings.values()],
    )


def case_spec(case):
    return dict(
        **_identity(case), version=case.version, mechanism_id=case.model.id,
        start_s=case.start_s, end_s=case.end_s, output_step_s=case.output_step_s,
        max_step_s=case.max_step_s,
        drives=[dict(**_identity(d), joint_id=d.joint_id, enabled=d.enabled,
                     law="constant_velocity", rates=dict(d.law.components)) for d in case.drives.values()],
    )


def study_spec(case):
    return dict(schema=1, kind="kinematics", units="SI", mechanism=model_spec(case.model), case=case_spec(case))


def _fields(record, expected):
    if type(record) is not dict or record.keys() != set(expected):
        raise ValueError("Expected exactly these fields: " + ", ".join(expected))
    return record


def _uuid(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("Use a canonical UUID.")
    return value


def _records(records, fields, seen):
    if type(records) is not list or len(records) > 10_000:
        raise ValueError("Expected a list of at most 10000 mechanism records.")
    for item in records:
        _fields(item, ("id", "name", *fields))
        if _uuid(item["id"]) in seen:
            raise ValueError("Duplicate persistent ID.")
        seen.add(item["id"])
        _name(item["name"])
        yield item


def _matrix(value, n):
    if (type(value) is not list or len(value) != n
            or any(type(row) is not list or len(row) != n for row in value)):
        raise ValueError(f"Expected a {n} × {n} matrix.")
    return [[_number(v) for v in row] for row in value]


def _reference(items, uid):
    if _uuid(uid) not in items:
        raise ValueError(f"Missing reference to {uid}.")
    return items[uid]


def validate_spec(spec):
    """Construct a detached, typed study from plain data. Solving is a separate operation."""
    _fields(spec, ("schema", "kind", "units", "mechanism", "case"))
    if (type(spec["schema"]) is not int or spec["schema"] != 1
            or spec["kind"] != "kinematics" or spec["units"] != "SI"):
        raise ValueError("Expected a version 1 kinematics specification in SI units.")
    seen = set()
    model = _read_model(spec["mechanism"], seen)
    return _read_case(spec["case"], model, seen)


def _read_model(record, seen):
    definition, = _records([record], ("version", "ground_id", "bodies", "markers", "joints", "couplings"), seen)
    model = MechanismModel(definition["name"])
    bodies = []
    for b in _records(definition["bodies"], ("pose", "instance_id", "mass_kg", "center_m", "inertia_kg_m2"), seen):
        center, inertia = b["center_m"], b["inertia_kg_m2"]
        if center is not None and (type(center) is not list or len(center) != 3):
            raise ValueError("Expected three centre-of-mass coordinates.")
        props = _mass(b["mass_kg"], center, None if inertia is None else _matrix(inertia, 3))
        bodies.append(Body(b["id"], b["name"], _pose(_matrix(b["pose"], 4)), b["instance_id"], *props))
    bodies = _updated({}, *bodies)
    ground = _reference(bodies, definition["ground_id"])
    if (not np.array_equal(ground.pose, np.eye(4)) or ground.name != "Ground"
            or any(v is not None for v in (ground.instance_id, ground.mass_kg, ground.center_m, ground.inertia_kg_m2))):
        raise ValueError("Ground must be the fixed world frame.")
    markers = _updated({}, *(Marker(m["id"], m["name"], _uuid(m["body_id"]), _pose(_matrix(m["pose"], 4)))
                             for m in _records(definition["markers"], ("body_id", "pose"), seen)))
    joints = []
    for j in _records(definition["joints"], ("kind", "a", "b"), seen):
        if _name(j["kind"]) not in DOFS:
            raise ValueError("Unsupported joint type.")
        joints.append(Joint(j["id"], j["name"], j["kind"], _uuid(j["a"]), _uuid(j["b"])))
    joints = _updated({}, *joints)
    couplings = []
    for c in _records(definition["couplings"], ("kind", "joint1", "joint2", "parameters"), seen):
        keys = COUPLING_PARAMETERS.get(_name(c["kind"]))
        if not keys:
            raise ValueError("Unsupported coupling type.")
        params = _fields(c["parameters"], keys)
        couplings.append(_coupling(c["id"], c["name"], c["kind"], _reference(joints, c["joint1"]),
                                   _reference(joints, c["joint2"]), tuple(params[k] for k in keys)))
    model._apply(dict(id=definition["id"], version=_uuid(definition["version"]),
                      _ground=ground.id, bodies=bodies, markers=markers,
                      joints=joints, couplings=_updated({}, *couplings)))
    return model


def _read_case(record, model, seen):
    times = ("start_s", "end_s", "output_step_s", "max_step_s")
    data, = _records([record], ("version", "mechanism_id", *times, "drives"), seen)
    if data["mechanism_id"] != model.id:
        raise ValueError("The case must refer to this mechanism.")
    case = KinematicsStudy(model, data["name"])
    drives = []
    for d in _records(data["drives"], ("joint_id", "enabled", "law", "rates"), seen):
        if d["law"] != "constant_velocity" or type(d["rates"]) is not dict:
            raise ValueError("Expected constant velocity components.")
        drives.append(_drive(d["id"], d["name"], _reference(model.joints, d["joint_id"]),
                             d["enabled"], "rad/s", "m/s", d["rates"]))
    case._apply(dict(id=data["id"], version=_uuid(data["version"]), drives=_updated({}, *drives),
                     **{key: _number(data[key]) for key in times}))
    return case
