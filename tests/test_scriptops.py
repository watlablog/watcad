"""Checks for local reports, geometry reuse and the command/UI boundary."""
import pytest

from watcad import scriptactions as actions
from watcad.cadscript import execute
from watcad.cadscript_api import parse, COMMANDS, GROUPS
from watcad.document import BOOLEAN_KINDS, DRESS_UP_KINDS, KINDS, evaluate, sample_document
from watcad.measurecache import MeasureCache
from watcad.worker import _ScriptJob


def picks(snap, kind, *indices):
    return tuple((snap["topology_keys"][kind][i], None, None) for i in indices)


def test_inspect_plate_with_cached_paired_brep(monkeypatch):
    doc = sample_document()
    cache = MeasureCache()
    snap = cache.evaluate(doc)
    monkeypatch.setattr(cache, "evaluate", lambda *a: pytest.fail("unexpected geometry rebuild"))
    monkeypatch.setattr("watcad.measurement.measure_query", lambda *a: pytest.fail("unexpected fallback"))
    code = ("measure_between()\n"
            "measure_between(mode1='surface',mode2='surface',exact=True)\n"
            "measure_item('s1')\nmeasure_hole('s2')\nmeasure_inertia(density=2000)")
    job = _ScriptJob(doc, code, dict(body_id=0, new=False, selection=picks(snap, "face", 6, 7),
                                     generation=snap["_measure_token"], intent=None))
    draft, after, bindings, report, _ = job.run(cache)
    assert draft == doc and after is snap and not bindings and report["query"]
    axes, gap, wall, bore, part = (m[2] for m in report["measurements"])
    assert axes["distance"] == pytest.approx(40)
    assert gap["distance"] == pytest.approx(34)
    assert wall["radius"] == pytest.approx(3)
    assert bore["diameter"] == 6 and bore["through"]
    assert part["mass"] == pytest.approx(snap["metrics"]["volume"] * 2e-6)


def test_measure_records_bind_to_geometry_and_recompute():
    doc = sample_document()
    selection = picks(evaluate(doc), "edge", 16, 17)
    draft, _, bindings, report = execute(doc, "measure_between(keep=True)", selection=selection)
    assert not report["query"] and len(bindings) == 1 and bindings[0]["kind"] == "measure"
    assert draft.measures[0]["result"]["distance"] == pytest.approx(40)
    assert not doc.measures
    mid = f"m{draft.measures[0]['id']}"
    code = f"edit_measure('{mid}', mode1='edge',mode2='edge',visible=False)"
    revised, _, _, report = execute(draft, code)
    assert revised.measures[0]["hidden"] and not draft.measures[0]["hidden"]
    assert revised.measures[0]["result"]["distance"] == pytest.approx(34)
    assert report["measurements"][0][2]["distance"] == pytest.approx(34)
    with pytest.raises(ValueError, match="each Body"):
        execute(doc, "measure_inertia(['b0', 'active'],keep=True)")
    with pytest.raises(ValueError, match="density"):
        execute(doc, "measure_inertia(density=3000,keep=True)")


def test_appearance_individual_and_recursive_reset():
    doc = sample_document()
    selection = picks(evaluate(doc), "face", 5, 6)
    code = "appearance('b0','FFFFFF')\nappearance(['s1','s2'],'012345',30)\nappearance('s1',transparency=95)"
    draft, _, _, report = execute(doc, code, selection=selection)
    assert not doc.appearance and not report["query"]
    assert draft.appearance[("body", 0)] == dict(color="#ffffff")
    assert draft.appearance[selection[0][0]] == dict(color="#012345", transparency=95)
    assert draft.appearance[selection[1][0]] == dict(color="#012345", transparency=30)
    clean, *_ = execute(draft, "reset_property('b0')")
    assert not clean.appearance


def test_command_registry_covers_workbench_families():
    names = [n for _, group, _ in GROUPS for n in group.split()]
    assert sorted(names) == sorted(COMMANDS)
    assert not set(actions.COMMANDS).intersection(COMMANDS)
    assert set((*KINDS, *DRESS_UP_KINDS, *BOOLEAN_KINDS)).issubset(actions.PANELS)
    for name, cmd in actions.COMMANDS.items():
        assert cmd.signature(name) in actions.reference()
    for code in ("view('iso')", "file('save')", "panel('Pad')"):
        with pytest.raises(ValueError):
            parse(code)


@pytest.mark.parametrize("items", [
    ["file('open')", "view('top')"], ["undo()", "redo()"], ["view('missing')"], ["view('normal')"],
    ["sketch_tool('line')"], ["panel('Edit', 2)"],
    ["file('/tmp/example')"], ["panel('UnknownPanel')"], ["file('exit')"],
    ["select('b0')\nfile('save')"], ["select('b0');file('save')"], ["pan(False,20)"],
    ["window(0,0,0,0)"], ["zoom(0)"], ["set_field('length',12)"], ["visibility('b0',0)"],
    ["file('save')" for _ in range(33)], ["exec('abc')"], ["new_body()"],
])
def test_invalid_chains_cannot_modify_part_or_open_dialog(items):
    with pytest.raises(ValueError):
        actions.validate(items, with_code=True)


def test_draft_limits_and_native_confirmation_order():
    calls = actions.validate(["view('top')", "file('save_as')"], with_code=True)
    assert [c.name for c in calls] == ["view", "file"]
    assert actions.validate(["file('open')"])[0].args == {"name": "open"}
    for command in ("panel('Sketch')", "file('save')", "undo()", "activate()"):
        with pytest.raises(ValueError):
            actions.validate([command], editing=True)
