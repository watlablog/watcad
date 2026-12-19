"""Logical owners and references survive switching fillet algorithms."""

import pytest

from watcad import external, sketch
from watcad.dependencies import Deletion, DependencyGraph
from watcad.document import History, evaluate
from watcad.dressup import resolve_targets
from watcad.graphics import reset_targets

from test_rebuild import fillet_pair


@pytest.fixture
def sequential():
    doc = fillet_pair()
    doc.features[-1]["radius"] = .99
    return doc, evaluate(doc)


def test_corner_roles_and_graphic_overrides_survive_round_trip(sequential):
    doc, initial = sequential
    first, second = doc.features[-2:]
    before = evaluate(doc.before_feature(second["id"]))
    corners = {("face", 0, "face", ((second["id"], e["role"]),))
               for e in resolve_targets(before, second) if e["kind"] == "curve"}
    arcs = {k for k in initial["topology_keys"]["edge"] if k and k[2] == "arc"
            and all(fid == second["id"] for fid, _ in k[3])}
    assert len(corners) == len(arcs) == 2
    original = next(k for k in initial["topology_keys"]["face"] if k[3][0][0] == first["id"])
    doc.appearance[original] = {"color": "#123456"}
    for i, key in enumerate(sorted(corners | arcs)):
        doc.appearance[key] = {"transparency": 10 + i}
    history = History(doc, initial)
    for radius in (1., .99):
        draft = history.document.clone()
        draft.features[-1]["radius"] = radius
        rebuilt = evaluate(draft)
        history.commit(draft, rebuilt)
        assert set(rebuilt["topology_keys"]["face"]) == set(initial["topology_keys"]["face"])
        assert history.document.appearance == doc.appearance
        assert reset_targets(history.document, [("feature", first["id"])]) == {original}
        assert reset_targets(history.document, [("feature", second["id"])]) == corners | arcs
        assert (second["id"] in rebuilt.get("rebuild_diagnostics", {})) == (radius == 1.)


def test_rebuild_cannot_silently_drop_a_styled_vertex(sequential):
    doc, initial = sequential
    second = doc.features[-1]
    vertex = next(k for k in initial["topology_keys"]["point"]
                  if k and any(fid == second["id"] for fid, _ in k[3]))
    doc.appearance[vertex] = {"color": "#ffc000"}
    second["radius"] = 1.
    with pytest.raises(RuntimeError, match="graphic property"):
        evaluate(doc)
    assert doc.appearance[vertex] == {"color": "#ffc000"}


def test_missing_projected_vertex_rejects_the_whole_edit(sequential):
    doc, initial = sequential
    profile = sketch.normalize(doc.add_sketch({"plane": "XY"}, []))
    doc.sketches[-1] = profile
    frame = external.support_frame(initial, profile["support"])
    source = external.external_candidate(initial, frame, "point", 0)
    ref = external.attach(profile, source)
    line = sketch.add_line(profile, source["geometry"]["points"][0], [20., 20.], auto=False)
    start, _ = sketch.endpoints(profile, line)
    sketch.add_constraint(profile, "coincident", [start, ref])
    history = History(doc, evaluate(doc))
    draft = history.document.clone()
    draft.features[-1]["radius"] = 1.
    with pytest.raises(ValueError, match=rf'{profile["name"]}: External {ref[1]} is missing'):
        evaluate(draft)
    assert history.document.features[-1]["radius"] == .99
    assert history.document.sketch(profile["id"])["external_refs"][ref[1]] == source


def test_other_body_uses_rebuilt_support_and_projected_corner_arc(sequential):
    doc, initial = sequential
    pad, _, _, second = doc.features
    # Project the lower corner's arc center onto the top of the plate.
    support = {"feature": pad["id"], "role": 2}
    frame = external.support_frame(initial, support)
    i, = [i for i, key in enumerate(initial["topology_keys"]["edge"])
          if key and key[2] == "arc" and all(fid == second["id"] for fid, _ in key[3])
          and initial["boundary_refs"][i]["center"][1] < 2]
    source = external.external_candidate(initial, frame, "edge", i, center=True)
    body = doc.add_body()["id"]
    profile = sketch.normalize(doc.add_sketch(support, [], body_id=body))
    doc.sketches[-1] = profile
    ref = external.attach(profile, source)
    sketch.add_circle(profile, [99., .99], .5)
    center = ("p", profile["entities"][-1]["center"])
    sketch.add_constraint(profile, "coincident", [center, ref])
    doc.add_feature("Pad", profile["id"], length=3.)
    history = History(doc, evaluate(doc))

    def centroid():
        return history.snapshot["bodies"][body]["metrics"]["centroid"]

    assert centroid() == pytest.approx([99., .99, 11.5])
    pad["length"] = 12.
    second["radius"] = 1.
    history.commit(doc, evaluate(doc))
    assert centroid() == pytest.approx([99., 1., 13.5])
    solved = history.document.sketch(profile["id"])
    assert solved["external_refs"][ref[1]]["key"] == source["key"]
    links = DependencyGraph(history.document).parents(("sketch", profile["id"]))
    assert {link.source for link in links} == {("feature", pad["id"]), ("feature", second["id"])}
    assert history.undo() and centroid() == pytest.approx([99., .99, 11.5])
    assert not history.snapshot.get("rebuild_diagnostics")
    assert history.redo() and centroid() == pytest.approx([99., 1., 13.5])
    assert second["id"] in history.snapshot["rebuild_diagnostics"]


def test_joint_rebuild_tracks_new_hole_and_allows_independent_deletion():
    doc = fillet_pair()
    first, second = doc.features[-2:]
    initial = evaluate(doc)
    sketch.add_circle(doc.sketches[1], [50., 30.], 3.)
    edited = evaluate(doc)

    def roles(snapshot, feature):
        return {f["role"] for f in snapshot["faces"] if f["feature"] == feature["id"]}

    assert roles(initial, first) < roles(edited, first)
    assert len(roles(edited, first)) == len(roles(initial, first)) + 1
    assert roles(edited, second) == roles(initial, second)
    for removed, kept in ((first, second), (second, first)):
        deletion = Deletion(doc, edited, [("feature", removed["id"])])
        assert not deletion.issues
        remaining = deletion.draft()
        assert remaining.features[-1] == kept
        result = evaluate(remaining)
        assert not result.get("rebuild_diagnostics")
        assert not roles(result, removed)
        if kept is first:
            assert roles(result, first) == roles(edited, first)
        else:
            # Without the first fillet, only the three explicit rails remain.
            assert len(roles(result, second)) == 3
            assert roles(result, second) < roles(edited, second)
