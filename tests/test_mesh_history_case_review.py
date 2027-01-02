"""Phase 0 eligibility and result reuse on fully enumerated TET boundaries.

Inspections and nodal results here are synthetic, not numerical solver output.
"""
from dataclasses import replace

import pytest

from watcad.materials import preset
from watcad.sim.mesh_history import codec
from watcad.sim.mesh_history.analysis import AnalysisResult, Case, Condition, SolverSupport
from watcad.sim.mesh_history.definition import MeshDefinition
from watcad.sim.mesh_history.diagnostics import fingerprint
from watcad.sim.mesh_history.quality import ElementCheck, GeneratedMesh, Quality
from watcad.sim.mesh_history.state import MeshState, Snapshot
from watcad.sim.mesh_history.topology import Element, ElementGroup, MeshTopology, OrientedFace


STEEL = preset("SS400")
TET4_CASE = Case("load", (("A", STEEL), ("B", STEEL)), (
    Condition("fix", "clamp", ("fixed",)),
    Condition("pressure", "pressure", ("loaded",), (200.,)),
), "displacement", "tetra order 2")


def two_region_tets():
    """Two children of the same loaded CAD face have areas 0.495 and 0.005 mm²."""
    points = ((0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.), (.99, 0., 0.))
    elements = (Element("a", "block", "A", (0, 4, 2, 3)), Element("b", "block", "B", (4, 1, 2, 3)))
    faces = (
        OrientedFace("a", 1, (0, 3, 2), cad="fixed"),
        OrientedFace("a", 2, (0, 4, 3), cad="front"),
        OrientedFace("a", 3, (0, 2, 4), cad="loaded"),
        OrientedFace("b", 0, (1, 2, 3), cad="sloping"),
        OrientedFace("b", 2, (4, 1, 3), cad="front"),
        OrientedFace("b", 3, (4, 2, 1), cad="loaded"),
    )
    return MeshTopology(points, (ElementGroup("TET4", elements),), faces)


def ready_tets():
    topology = two_region_tets()
    definition = MeshDefinition("mesh", 1, "shape", "TET4", 1.)
    state = MeshState(Snapshot(definition, (TET4_CASE,)))
    checks = (ElementCheck("a", "constant", "proven", lower_bound=.99),
              ElementCheck("b", "constant", "proven", lower_bound=.01))
    quality = Quality(state.begin(), fingerprint(topology), checks, True, 0., 0.)
    assert state.finish(GeneratedMesh(definition, topology, quality))
    assert state.decision("load").eligible
    return state


@pytest.mark.parametrize("material", [
    preset("A5052"), replace(STEEL, young_modulus_gpa=204.), replace(STEEL, poisson_ratio=.31),
])
def test_solver_requires_explicit_support_for_different_elastic_properties(material):
    state = ready_tets()
    mesh = state.snapshot.committed
    state.set_case(replace(TET4_CASE, id="mixed", materials=(("A", STEEL), ("B", material))))
    decision = state.decision("mixed")
    assert not decision.eligible and not decision.case and not decision.mesh
    assert [d.code for d in decision.support] == ["multi_material_unavailable"]
    assert decision.support[0].targets == ("mixed", "A", "B")
    assert state.begin_analysis("mixed") is None
    assert state.decision("mixed", SolverSupport(multi_material=True)).eligible
    assert state.snapshot.committed is mesh and state.begin_analysis("load")


def test_single_material_checks_physical_properties_used_by_the_case():
    state = ready_tets()
    gravity = Condition("g", "gravity", (), (0., 0., -9.81))
    with_gravity = (*TET4_CASE.conditions, gravity)
    same = replace(STEEL, name="Equivalent", reference="Other source")
    state.set_case(replace(TET4_CASE, materials=(("B", same), ("A", STEEL)), conditions=with_gravity))
    assert state.decision("load").eligible
    lighter = replace(TET4_CASE, materials=(("B", replace(same, density=7600.)), ("A", STEEL)))
    state.set_case(lighter)
    assert state.decision("load").eligible
    state.set_case(replace(lighter, conditions=with_gravity))
    assert [d.code for d in state.decision("load").support] == ["multi_material_unavailable"]
    assert state.begin_analysis("load") is None


def test_solver_capability_cannot_override_an_unassigned_region():
    state = ready_tets()
    state.set_case(replace(TET4_CASE, materials=(("A", STEEL),)))
    decision = state.decision("load", SolverSupport(multi_material=True))
    assert not decision.eligible and decision.case[0].code == "missing_material"
    assert decision.case[0].targets == ("load", "B")


def inspected_tet10(state, affine):
    points = ((0., 0., 0.), (1., 0., 0.), (0., 1., 0.), (0., 0., 1.),
              (.5, 0., 0.), (.5, .5, 0.), (0., .5, 0.), (0., 0., .5), (.5, 0., .5), (0., .5, .5))
    faces = (
        OrientedFace("q", 0, (1, 2, 3, 5, 9, 8), cad="sloping"),
        OrientedFace("q", 1, (0, 3, 2, 7, 9, 6), cad="fixed"),
        OrientedFace("q", 2, (0, 1, 3, 4, 8, 7), cad="front"),
        OrientedFace("q", 3, (0, 2, 1, 6, 5, 4), cad="loaded"),
    )
    element = Element("q", "block", "A", tuple(range(10)))
    topology = MeshTopology(points, (ElementGroup("TET10", (element,)),), faces)
    check = ElementCheck("q", "constant" if affine else "simplex_bernstein", "proven", affine, 1.)
    quality = Quality(state.begin(), fingerprint(topology), (check,), True, 0., 0.)
    return GeneratedMesh(state.snapshot.definition, topology, quality)


def test_reinspection_requires_the_current_rule_and_keeps_previous_result():
    case = replace(TET4_CASE, materials=(("A", STEEL),))
    state = MeshState(Snapshot(MeshDefinition("mesh", 1, "shape", "TET10", 1.), (case,)))
    assert state.finish(inspected_tet10(state, affine=True))
    rows = ((0., 0., 0.),) * 10
    result = AnalysisResult(state.snapshot.committed, case, "synthetic", "1", rows, rows, ())
    assert state.finish_analysis(state.begin_analysis("load"), result)
    assert state.current_result("load") == result

    assert state.finish(inspected_tet10(state, affine=False))
    assert state.snapshot.committed.topology == result.mesh.topology
    for current in (state, MeshState(codec.loads(codec.dumps(state.snapshot)))):
        assert [d.code for d in current.decision("load").case] == ["unsupported_integration"]
        assert current.begin_analysis("load") is None
        assert current.snapshot.results == (result,)
        assert current.current_result("load") is None
    state.set_case(replace(case, integration="tetra order 5"))
    assert state.decision("load").eligible and state.current_result("load") is None
    state.set_case(case)
    assert state.finish(inspected_tet10(state, affine=True))
    assert state.current_result("load") == result


def test_historical_result_is_current_even_when_solver_support_or_resources_are_unavailable():
    state = ready_tets()
    mixed = replace(TET4_CASE, materials=(("A", STEEL), ("B", preset("A5052"))))
    state.set_case(mixed)
    token = state.begin_analysis("load", SolverSupport(multi_material=True))
    rows = ((0., 0., 0.),) * 5
    result = AnalysisResult(state.snapshot.committed, mixed, "synthetic", "1", rows, rows, ())
    assert state.finish_analysis(token, result)
    restored = MeshState(codec.loads(codec.dumps(state.snapshot)))
    assert not restored.decision("load").eligible
    limited = restored.decision("load", SolverSupport(multi_material=True, max_dofs=1))
    assert not limited.support and limited.resources[0].code == "dof_limit"
    assert restored.current_result("load") == result
