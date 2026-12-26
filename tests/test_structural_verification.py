"""Analytical checks use hand values, never the implementation as an oracle."""
import csv
from dataclasses import asdict
import json
import re

import numpy as np
import pytest

from watcad.cli import main
from watcad.verification import verify
from watcad.verification.analytical import Cantilever, Kirsch, von_mises
from watcad.verification.benchmark import Benchmark
from watcad.verification.comparison import ConvergenceStudy, metric, normalized_l2
from watcad.verification.api import _status
from watcad.verification.models import BEAM, PLATES, load_part, plate
from watcad.sim.traction import traction_values


def test_cantilever_reference():
    b = Cantilever()
    assert b.inertia == pytest.approx(1666.66666667)
    assert b.energy == pytest.approx(39.02439024)
    np.testing.assert_allclose(b.displacement([0.,100.,200.]), [0.,-.243902439,-.780487805])
    np.testing.assert_allclose(b.stress([50.,100.,150.],10.), [45.,30.,15.])
    assert b.stress(50,0) == -45 and b.stress(100,5) == 0


def test_kirsch_free_hole_edge_and_far_field():
    model = Kirsch()
    angles = np.deg2rad([0,30,45,60,90])
    rr, tt, rt = model.polar(5., angles)
    np.testing.assert_allclose(tt, [-10,0,10,20,30], atol=1.e-12)
    np.testing.assert_allclose((rr,rt), np.zeros((2,5)), atol=1.e-12)
    stress = model.stress([5.,0.,0.,1.e8], [0.,5.,10.,1.e8])
    np.testing.assert_allclose(stress[:,0,0], [0.,30.,12.1875,10.], atol=1.e-10)
    np.testing.assert_allclose(stress[:,1,1], [-10.,0.,2.8125,0.], atol=1.e-10)
    assert von_mises(stress[1]) == pytest.approx(30.)
    assert von_mises(stress[0]) == pytest.approx(10.)
    with pytest.raises(ValueError):
        model.stress(4.99,0.)
    with pytest.raises(ValueError):
        model.polar(4.999,0.)


def test_exterior_tractions_match_independent_boundary_values():
    # At (10,0), q=1/4 → σxx=4.6875. At (0,10) σyy=2.8125.
    xyz = np.array([[10.,0.,5.,0.], [0.,10.,0.,5.],[0.,0.,0.,0.]])
    normals = np.array([[1.,0.,1.,0.],[0.,1.,0.,1.],[0.,0.,0.,0.]])
    t = traction_values(Kirsch().traction(), xyz, normals)
    np.testing.assert_allclose(t, [[4.6875,0.,0.,0.],[0.,2.8125,0.,0.],[0.,0.,0.,0.]],atol=1e-10)
    # Also verify the shear terms and the normal convention off the axes.
    xy = np.array([[100,100,55],[17,41,50],[.5,-.5,0.]])
    normals = np.array([[1,1,0],[0,0,1],[0,0,0]])
    np.testing.assert_allclose(traction_values(Kirsch().traction(),xy,normals).T,
                               np.einsum("nij,jn->ni",Kirsch().stress(*xy[:2]),normals),atol=1.e-12)


def test_zero_reference_weighted_norm_and_two_successive_refinements():
    assert metric(1.e-8,0.)["relative_error"] is None
    assert normalized_l2([3.,4.],[0.,0.],[1.,2.]) is None
    assert normalized_l2([2.,2.],[1.,2.],[2.,1.]) == pytest.approx(np.sqrt(1/3))
    with pytest.raises(ValueError):
        normalized_l2([np.nan],[1.],[1.])
    c = ConvergenceStudy()

    def step(n, status="PASS"):
        r = dict(order=2, model="exact",series="rim",status=status,monitor=dict(Kt=3.+n*.0001),
                 actual_divisions=n)
        c.append(r)
        return r["converged"]
    assert not step(8) and not step(16) and step(32)
    assert not step(32) and not step(48) and step(64)
    assert not step(72,"SKIPPED") and not step(80) and not step(84)
    assert not step(88,"ERROR") and not step(92) and not step(96) and step(128)


def test_official_acceptance_cannot_silently_use_another_level():
    b = Benchmark.create("all", full=True)
    cases = list(b.cases())
    assert len(cases) == len({c.key for c in cases}) == 72
    targets = [dict(asdict(c),required=True,status="PASS") for c in cases if c.required]
    assert len(targets) == 4 and all(t["order"]==2 for t in targets)
    assert _status(b,targets,False)[1] == "PASS"
    assert _status(b,targets[:3],False)[1] == "NOT RUN"
    for state, expected in (("ERROR","NOT RUN"),("SKIPPED","NOT RUN"),("FAIL","FAIL")):
        targets[-1]["status"] = state
        assert _status(b,targets,False)[1] == expected
    with pytest.raises(ValueError):
        Benchmark.create("kirsch", divisions=[16,16,32])


def test_boundary_conditions_and_actual_samples():
    for quarter in (False, True):
        source = load_part(PLATES[quarter])
        study = plate(source,quarter)
        assert study.material is None and study.part.material.poisson_ratio == .3
        assert [c["vector_N"][0] for c in study.loads] == ([500.] if quarter else [1000.,-1000.])
        if quarter:
            exact = plate(source,True,exact=True)
            assert exact.material.poisson_ratio == 0 and source.material.poisson_ratio == .3
            assert [c["type"] for c in exact.loads] == ["traction"]
            assert exact.restraints[-1]["vector_mm"] == [None,None,0.]


def test_quick_actual_beam_and_portable_outputs(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    before = BEAM.read_bytes()
    report = verify("cantilever",output=tmp_path/"run",orders=[2],levels=2,progress=None)
    assert report.summary["status"] == "QUICK OK" and not report.passed
    assert report.summary["acceptance"] == "NOT RUN"
    rows = report.rows
    assert rows[1]["metrics"]["tip_mm"]["absolute_error"] < rows[0]["metrics"]["tip_mm"]["absolute_error"]
    assert rows[1]["metrics"]["fixed_My_Nmm"]["value"] == pytest.approx(-20000.,rel=.001)
    assert BEAM.read_bytes() == before
    for file in ("paths","results","convergence"):
        with (report.folder/"cantilever"/(file+".csv")).open() as f:
            assert next(csv.DictReader(f))["id"] == rows[0]["id"]
    data = json.loads((report.folder/"summary.json").read_text())
    assert data["counts"]["PASS"] == 2
    target = report.export_html(tmp_path/"offline.html")
    assert 'data:image/png;base64' in target.read_text()
    for link in re.findall('(?:href|src)="([^"]+)"',(report.folder/"report.html").read_text()):
        assert (report.folder/link).is_file()


def test_quick_actual_kirsch_cases_have_distinct_acceptance_conditions(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    report = verify("kirsch", orders=[2], divisions=[32], output=tmp_path, progress=None)
    assert report.summary["status"] == "QUICK OK"
    exact, quarter, full = report.rows
    assert [r["model"] for r in report.rows] == ["exact", "quarter", "full"]
    assert all(r["actual_divisions"] == 32 for r in report.rows)
    assert all(r["checks"]["equilibrium"] and r["checks"]["moment"] for r in report.rows)
    assert exact["reference_parameters"]["radius"] == 5.
    assert exact["metrics"]["Kt"]["value"] == pytest.approx(3., rel=.05)
    assert exact["l2"]["A.hoop_stress"] < .05
    assert exact["rim_counts"] == [8, 8] and full["rim_counts"] == [32, 32]
    assert "gross_MPa" not in exact
    for r in (quarter, full):
        assert r["gross_MPa"] == 10.
        assert r["net_MPa"] == pytest.approx(1000/90)
        assert r["metrics"]["Kt"]["passed"] is None
    assert "C.stress_yy_L2" in exact["metrics"]
    assert report.summary["acceptance"] == "NOT RUN"


def test_skip_and_cancel_are_reported_without_passing(tmp_path):
    pytest.importorskip("gmsh")
    pytest.importorskip("skfem")
    low = verify("cantilever",orders=[1],levels=1,max_dofs=1,output=tmp_path/"low",progress=None)
    assert low.rows[0]["status"] == "SKIPPED" and not low.passed
    assert low.summary["counts"]["SKIPPED"] == 1
    marker = tmp_path/"cancel"
    marker.touch()
    assert main(["verify","kirsch","--full","--cancel-file",str(marker),"--output",str(tmp_path/"cancelled")]) == 130
    assert (tmp_path/"cancelled/report.html").is_file()
    assert json.loads((tmp_path/"cancelled/summary.json").read_text())["status"] == "CANCELLED"
