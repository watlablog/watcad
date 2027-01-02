"""Only stored stress provenance, independent of the later HEX evaluation."""
from dataclasses import replace

import pytest

from watcad.sim.mesh_history.stress import StressEvaluation, StressSample


POINT = (150., 10., 10.)
A = StressSample("E1", (1., 0., 1.), (15., 0., 0., 0., 0., 0.), "steel", "a")
B = StressSample("E2", (0., 0., 1.), (13., 0., 0., 0., 0., 0.), "steel", "a")


@pytest.mark.parametrize("method", ["one_sided", "integration_point", "element_center",
                                    "extrapolated", "display_nodal_mean"])
def test_distinct_sampling_methods(method):
    record = StressEvaluation(POINT, method, (A,), ("E1",))
    assert record.method == method
    assert record.sigma_xx_range_mpa == (15., 15., 0.)
    with pytest.raises(ValueError, match="complete incident"):
        replace(record, derived_after_mean=("von_mises",))


def test_expected_and_observed_incidence_are_independent():
    partial = StressEvaluation(POINT, "incident_tensor_mean", (B,), ("E1", "E2"))
    assert partial.missing_elements == ("E1",)
    assert partial.sigma_xx_range_mpa is None
    with pytest.raises(ValueError, match="complete incident"):
        replace(partial, derived_after_mean=("principal",))
    full = replace(partial, samples=(B, A), derived_after_mean=("principal", "von_mises"))
    assert not full.missing_elements
    assert full.sigma_xx_range_mpa == (13., 15., 2.)
    assert full.samples[0].reference == B.reference
    assert full.derived_after_mean == ("principal", "von_mises")


@pytest.mark.parametrize("second", [A, replace(B, element="unexpected"),
                                    replace(B, material="copper"), replace(B, side="b")])
def test_reject_unrelated_or_duplicate_contributions(second):
    with pytest.raises(ValueError):
        StressEvaluation(POINT, "incident_tensor_mean", (A, second), ("E1", "E2"))


def test_reject_invalid_sample_and_rule():
    with pytest.raises(ValueError, match="finite"):
        replace(A, reference=(1., 0., float("nan")))
    with pytest.raises(ValueError, match="one element"):
        StressEvaluation(POINT, "one_sided", (A, B), ("E1", "E2"))
    with pytest.raises(ValueError, match="exactly once"):
        StressEvaluation(POINT, "incident_tensor_mean", (A,), ("E1", "E1"))
    with pytest.raises(ValueError, match="Unsupported"):
        StressEvaluation(POINT, "incident_tensor_mean", (A,), ("E1",), rule_version=2)
