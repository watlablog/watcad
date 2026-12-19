"""Geometry/solver assertions use coordinates, residuals and native volumes."""
from copy import deepcopy
import math

import numpy as np
import pytest

from watcad import sketch as s
from watcad.document import PartDocument, evaluate, sample_document


def blank():
    return s.normalize({"id":1,"name":"Sketch.1","support":{"plane":"XY"},"entities":[],"axis":None})


def solved(sketch, **kwargs):
    result=s.solve(sketch,**kwargs)
    assert result.success, result.message
    assert max(result.errors.values(),default=0)<1e-6
    return result


def test_driving_rectangle_and_local_history():
    sk=blank(); refs=s.add_rectangle(sk,[0,0],[20,10],dimensions=True)
    session=s.SketchSession(sk)
    assert session.result.dof == 0
    change=deepcopy(session.sketch)
    width=next(c for c in change["constraints"] if c["kind"] == "length")
    width["value"]=35
    session.commit(change)
    geometry=s.materialize(session.sketch)
    assert np.linalg.norm(np.subtract(*geometry[0]["points"])) == pytest.approx(35)
    assert np.allclose(geometry[2]["points"][0],[35,10],atol=1e-6)
    session.undo(); assert session.sketch == session.initial
    session.redo(); assert session.sketch != session.initial
    snapshot=deepcopy(session.sketch)
    bad=deepcopy(snapshot)
    # Contradict the driven width with a diagonal horizontal distance.
    first=s.entity(bad,refs[0])
    s.add_constraint(bad,"dx",[("p",first["p1"]),("p",first["p2"])],45)
    with pytest.raises(s.SketchError):
        session.commit(bad)
    assert session.sketch == snapshot


@pytest.mark.parametrize("kind,expected",[("parallel",0.),("perpendicular",1.),("angle",math.sin(math.pi/3))])
def test_line_relations(kind,expected):
    sk=blank(); a=s.add_line(sk,[0,0],[10,0],auto=False); b=s.add_line(sk,[2,5],[10,7],auto=False)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,"length",[b],8)
    c=s.add_constraint(sk,kind,[a,b],60 if kind == "angle" else None)
    result=solved(sk)
    u,v=[s._unit(s.curve(result.sketch,r)) for r in (a,b)]
    assert abs(s._cross(u,v)) == pytest.approx(expected,abs=1e-6)
    assert result.dof >= 2


@pytest.mark.parametrize("kind",["horizontal","vertical"])
def test_direction_and_length(kind):
    sk=blank(); a=s.add_line(sk,[2,3],[11,5],auto=False)
    s.add_constraint(sk,kind,[a]); s.add_constraint(sk,"length",[a],17)
    result=solved(sk)
    p,q=s.curve(result.sketch,a)["points"]
    assert np.linalg.norm(np.subtract(p,q)) == pytest.approx(17)
    assert abs(np.subtract(p,q)[int(kind=="horizontal")]) < 1e-6


def test_point_on_circle_line_and_coincident_points():
    sk=blank(); circle=s.add_circle(sk,[0,0],10)
    p=s.point(sk,[8,7]); q=s.point(sk,[9,8]); line=s.add_line(sk,[-20,5],[20,5],auto=False)
    s.add_constraint(sk,"fix",[circle]); s.add_constraint(sk,"fix",[line])
    s.add_constraint(sk,"coincident",[p,circle]); s.add_constraint(sk,"coincident",[p,line]); s.add_constraint(sk,"coincident",[p,q])
    result=solved(sk)
    assert np.allclose(s.position(result.sketch,p),[math.sqrt(75),5],atol=1e-6)
    assert np.allclose(s.position(result.sketch,p),s.position(result.sketch,q),atol=1e-6)


def test_collinear_and_identical_circles():
    sk=blank(); a=s.add_line(sk,[0,0],[10,0],auto=False); b=s.add_line(sk,[2,4],[8,5],auto=False)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,"coincident",[a,b])
    c=s.add_circle(sk,[0,10],3); d=s.add_circle(sk,[1,11],5)
    s.add_constraint(sk,"fix",[c]); s.add_constraint(sk,"coincident",[c,d])
    result=solved(sk)
    assert np.allclose(np.array(s.curve(result.sketch,b)["points"])[:,1],0,atol=1e-6)
    assert np.allclose(s.curve(result.sketch,d)["center"],[0,10],atol=1e-6)
    assert s.curve(result.sketch,d)["radius"] == pytest.approx(3)


@pytest.mark.parametrize("kind",["concentric","equal"])
def test_circle_relations(kind):
    sk=blank(); a=s.add_circle(sk,[0,0],3); b=s.add_circle(sk,[3,4],5)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,kind,[a,b])
    result=solved(sk)
    if kind == "concentric":
        assert np.allclose(s.curve(result.sketch,b)["center"],[0,0],atol=1e-6)
    else:
        assert s.curve(result.sketch,b)["radius"] == pytest.approx(3)


@pytest.mark.parametrize("internal",[False,True])
def test_circle_tangency_preserves_branch(internal):
    sk=blank(); a=s.add_circle(sk,[0,0],10); b=s.add_circle(sk,[6 if internal else 15,1],4)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,"radius",[b],4)
    c=s.add_constraint(sk,"tangent",[a,b])
    result=solved(sk)
    d=np.linalg.norm(np.subtract(s.curve(result.sketch,a)["center"],s.curve(result.sketch,b)["center"]))
    assert d == pytest.approx(6 if internal else 14,abs=1e-6)


def test_line_tangency_and_equal_length():
    sk=blank(); a=s.add_line(sk,[-10,0],[10,0],auto=False); b=s.add_circle(sk,[0,4],3)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,"radius",[b],3); s.add_constraint(sk,"tangent",[a,b])
    other=s.add_line(sk,[2,10],[9,12],auto=False); s.add_constraint(sk,"equal",[a,other])
    result=solved(sk)
    assert s.curve(result.sketch,b)["center"][1] == pytest.approx(3)
    assert np.linalg.norm(np.subtract(*s.curve(result.sketch,other)["points"])) == pytest.approx(20)


@pytest.mark.parametrize("kind",["point","line","circle","arc"])
def test_three_element_symmetry(kind):
    sk=blank()
    if kind == "point":
        a,b=s.point(sk,[-3,4]),s.point(sk,[4,5])
    elif kind == "line":
        a,b=s.add_line(sk,[-3,4],[-8,7],auto=False),s.add_line(sk,[4,5],[9,8],auto=False)
    elif kind == "circle":
        a,b=s.add_circle(sk,[-3,4],2),s.add_circle(sk,[4,5],3)
    else:
        a=s.add_arc(sk,[-10,4],2,0,math.pi/2)
        b=s.add_arc(sk,[10,4],2,math.pi/2,math.pi)
    s.add_constraint(sk,"fix",[a]); s.add_constraint(sk,"symmetry",[a,b,s.V_AXIS])
    result=solved(sk)
    if kind == "point":
        assert np.allclose(s.position(result.sketch,b),[3,4],atol=1e-6)
    else:
        aa,bb=s.curve(result.sketch,a),s.curve(result.sketch,b)
        if kind == "line":
            assert np.allclose(np.array(aa["points"])*[-1,1],bb["points"],atol=1e-6)
        else:
            assert np.allclose(np.array(aa["center"])*[-1,1],bb["center"],atol=1e-6)
            assert aa["radius"] == pytest.approx(bb["radius"])


def test_dimension_distances_and_drag_preserves_constraints():
    sk=blank(); a=s.add_line(sk,[0,0],[10,0]); e=s.entity(sk,a)
    s.add_constraint(sk,"length",[a],10)
    p=s.point(sk,[2,3]); s.add_constraint(sk,"dx",[s.ORIGIN,p],2); s.add_constraint(sk,"dy",[s.ORIGIN,p],3)
    result=solved(sk)
    assert np.allclose(s.position(result.sketch,p),[2,3])
    result=s.solve(result.sketch,drag=(("p",e["p2"]),[15,0]))
    assert not result.success
    assert np.allclose(s.position(result.sketch,("p",e["p2"])),[10,0])
    del sk["constraints"][-2:]
    s.add_constraint(sk,"distance",[p,a],6)
    result=solved(sk)
    assert abs(s.position(result.sketch,p)[1]) == pytest.approx(6)


def test_trim_line_retains_direction_drops_length_and_undo():
    sk=blank(); a=s.add_line(sk,[-10,0],[10,0]); s.add_constraint(sk,"length",[a],20)
    s.add_line(sk,[-3,-5],[-3,5],construction=True); s.add_line(sk,[3,-5],[3,5],construction=True)
    session=s.SketchSession(sk)
    candidate,preview,removed=s.trim(sk,a,[0,0])
    assert np.allclose(preview["points"],[[-3,0],[3,0]])
    assert any(c["id"] in removed and c["kind"] == "length" for c in sk["constraints"])
    session.commit(candidate)
    normal=[e for e in s.materialize(session.sketch) if not e["construction"]]
    assert len(normal)==2
    assert all(abs(e["points"][0][1]-e["points"][1][1])<1e-6 for e in normal)
    session.undo(); assert session.sketch == session.initial


def test_circle_and_arc_trim_and_intersections():
    sk=blank(); c=s.add_circle(sk,[0,0],10); s.add_constraint(sk,"diameter",[c],20)
    s.add_line(sk,[-20,0],[20,0],construction=True)
    candidate,preview,removed=s.trim(sk,c,[0,10])
    assert not removed
    arc=s.curve(candidate,c)
    assert arc["kind"] == "arc" and arc["end"]-arc["start"] == pytest.approx(math.pi)
    assert preview["end"]-preview["start"] == pytest.approx(math.pi)
    s.add_line(candidate,[0,-20],[0,20],construction=True)
    candidate,preview,_=s.trim(candidate,c,[7,-7])
    assert s.curve(candidate,c)["end"]-s.curve(candidate,c)["start"] == pytest.approx(math.pi/2)
    assert solved(candidate).success


def test_tangent_cut_and_isolated_curve():
    sk=blank(); c=s.add_circle(sk,[0,0],10)
    line=s.add_line(sk,[-20,10],[20,10],construction=True)
    assert len(s.intersections(s.curve(sk,c),s.curve(sk,line)))==1
    candidate,_,_=s.trim(sk,c,[0,-10])
    assert len(candidate["entities"])==1


def test_open_sketch_allowed_until_feature_and_overlap_rejected():
    document=PartDocument(); sk=blank(); s.add_line(sk,[0,0],[10,0])
    document.sketches=[sk]; document.next_id=100
    assert evaluate(document)["mesh"] is None
    document.add_feature("Pad",sk["id"])
    with pytest.raises(s.SketchError,match="gaps"):
        document.payload()
    sk=blank(); s.add_rectangle(sk,[0,0],[10,10]); s.add_line(sk,[2,0],[8,0],auto=False)
    with pytest.raises(s.SketchError):
        s.closed_profiles(sk)


@pytest.mark.parametrize("plane",["XY","YZ","ZX"])
def test_exact_semicircle_pad_in_all_planes(plane):
    document=PartDocument(); sk=blank(); sk["support"]={"plane":plane}
    s.add_arc(sk,[0,0],10,0,math.pi); s.add_line(sk,[-10,0],[10,0],auto=False)
    document.sketches=[sk]; document.next_id=100
    document.add_feature("Pad",sk["id"],length=7)
    result=evaluate(document)
    assert result["metrics"]["valid"] and result["metrics"]["manifold"]
    assert result["metrics"]["volume"] == pytest.approx(350*math.pi,rel=1e-6)


def test_reverse_arc_wire_and_native_pocket_shaft_groove():
    # Clockwise wire traversal must preserve the same semicircle, not its complement.
    document=PartDocument(); sk=blank()
    s.add_line(sk,[10,0],[-10,0],auto=False); s.add_arc(sk,[0,0],10,0,math.pi)
    document.sketches=[sk]; document.next_id=100
    document.add_feature("Pad",1,length=10)
    assert any(e.get("reverse") for e in s.closed_profiles(sk))
    assert evaluate(document)["metrics"]["volume"] == pytest.approx(500*math.pi,rel=1e-6)
    hole=blank(); hole["id"]=2
    s.add_arc(hole,[0,0],5,0,math.pi); s.add_line(hole,[-5,0],[5,0],auto=False)
    document.sketches.append(hole); document.add_feature("Pocket",2,length=3,reverse=True)
    assert evaluate(document)["metrics"]["volume"] == pytest.approx((500-37.5)*math.pi,rel=1e-6)
    shaft=PartDocument(); section=blank()
    s.add_arc(section,[0,0],10,0,math.pi); s.add_line(section,[-10,0],[10,0],auto=False)
    shaft.sketches=[section]; shaft.next_id=100
    shaft.add_feature("Shaft",1,axis_mode="H")
    assert evaluate(shaft)["metrics"]["volume"] == pytest.approx(4000/3*math.pi,rel=1e-6)
    cutter=blank(); cutter["id"]=2
    s.add_arc(cutter,[0,0],5,0,math.pi); s.add_line(cutter,[-5,0],[5,0],auto=False)
    shaft.sketches.append(cutter); shaft.add_feature("Groove",2,axis_mode="H",angle=180)
    assert evaluate(shaft)["metrics"]["volume"] == pytest.approx((4000/3-250/3)*math.pi,rel=1e-6)


def test_sample_has_editable_dimensions_and_zero_dof():
    document=sample_document()
    assert all(solved(sk).dof==0 for sk in document.sketches)
    assert evaluate(document)["metrics"]["volume"] == pytest.approx(60000-360*math.pi,rel=1e-6)


def test_large_disconnected_sketch_dimension_edit_does_not_move_other_profiles():
    sk=blank()
    for index in range(25):
        s.add_rectangle(sk,[index*30,0],[index*30+20,10],dimensions=True)
    dimension=next(c for c in sk["constraints"] if c["kind"] == "length")
    dimension["value"]=25
    result=solved(sk)
    geometry=s.materialize(result.sketch)
    assert np.linalg.norm(np.subtract(*geometry[0]["points"])) == pytest.approx(25)
    assert np.allclose(geometry[-1]["points"],[[720,10],[720,0]],atol=1e-6)
    assert result.dof==48


def test_arc_domain_rejects_contact_outside_visible_sweep():
    sk=blank(); arc=s.add_arc(sk,[0,0],10,0,math.pi/2)
    p=s.point(sk,[-10,0]); s.add_constraint(sk,"fix",[arc]); s.add_constraint(sk,"fix",[p])
    s.add_constraint(sk,"coincident",[p,arc])
    result=s.solve(sk)
    assert not result.success and "outside the arc" in result.message
    sk=blank(); arc=s.add_arc(sk,[0,0],10,0,math.pi/2)
    line=s.add_line(sk,[-20,-10],[20,-10],auto=False)
    s.add_constraint(sk,"fix",[arc]); s.add_constraint(sk,"fix",[line]); s.add_constraint(sk,"tangent",[arc,line])
    result=s.solve(sk)
    assert not result.success and "outside the arc" in result.message


def test_arc_trim_keeps_constraint_on_surviving_endpoint():
    sk=blank(); arc=s.add_arc(sk,[0,0],10,0,math.pi)
    s.add_line(sk,[0,-20],[0,20],construction=True,auto=False)
    c=s.add_constraint(sk,"dy",[s.ORIGIN,("end",arc[1])],0)
    candidate,_,removed=s.trim(sk,arc,[7,7])
    assert c["id"] not in removed
    assert any(c2["id"] == c["id"] for c2 in candidate["constraints"])
    solved(candidate)


def test_auto_coincidence_preserves_arc_line_connection_after_radius_change():
    sk=blank(); arc=s.add_arc(sk,[0,0],10,0,math.pi/2)
    line=s.add_line(sk,[0,10],[10,0])
    s.add_constraint(sk,"radius",[arc],20)
    result=solved(sk)
    arc_refs=s.endpoints(result.sketch,arc); line_refs=s.endpoints(result.sketch,line)
    assert np.allclose(s.position(result.sketch,line_refs[0]),s.position(result.sketch,arc_refs[1]),atol=1e-6)
    assert np.allclose(s.position(result.sketch,line_refs[1]),s.position(result.sketch,arc_refs[0]),atol=1e-6)
    assert len(s.closed_profiles(result.sketch))==2


def test_nonfinite_dimension_is_rejected_before_kernel_evaluation():
    document=sample_document()
    c=next(c for c in document.sketches[0]["constraints"] if "value" in c)
    c["value"]=float("nan")
    with pytest.raises(s.SketchError,match="finite"):
        document.payload()


def test_reference_radius_follows_diameter_and_keeps_unrelated_coordinates():
    draft = s.normalize({"entities": []})
    circle = s.add_circle(draft, [-10, 9], 14)
    s.add_constraint(draft, "diameter", [circle], 34)
    s.add_constraint(draft, "radius", [circle], 14, reference=True)
    solved = s.solve(draft)
    assert solved.success and solved.dof == 2
    assert s.curve(solved.sketch, circle)["center"] == [-10, 9]
    assert solved.sketch["constraints"][-1]["value"] == pytest.approx(17)
    assert draft["constraints"][-1]["value"] == 14
    draft["constraints"].pop(0)
    s.entity(draft, circle)["radius"] = 9
    free = s.solve(draft)
    assert free.success and free.dof == 3
    assert free.sketch["constraints"][0]["value"] == 9
