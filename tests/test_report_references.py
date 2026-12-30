"""Resolution uses saved data and model snapshots. No interpreter or window is required."""
from dataclasses import replace
from datetime import datetime
from io import BytesIO
import json

from PIL import Image
import pytest

from watcad.pyscript.library import ScriptLibrary
from watcad.pyscript.records import SavedResult
from watcad.reports.export import export_html
from watcad.reports.images import png_rgba
from watcad.reports.library import Binding, Capture, Library, occurrences, unique_id, usage_spans
from watcad.reports.references import Resolver, outputs
from watcad.reports.render import render


def _book():
    scripts, book = ScriptLibrary(), Library()
    meta = {"time": "2026-04-09T11:00:00+00:00", "elapsed_s": 0.125,
            "outputs": {"values": {"tip": 1}, "figures": {"deflection": 1}}}
    table = (("比率", .035, ""), ("At <tip>", -2.687, "mm"), ("Relative error", 3.2, "%"))
    plots = ((1, 1, bytes(4)), (2, 2, bytes(16)))
    run = SavedResult(json.dumps(meta), "NOT FOR PUBLICATION", table, plots)
    script = scripts.add_script(scripts.add_folder(), "Beam", "raise RuntimeError('do not run')",
                                keep_results=True, result=run)
    binding = Binding("beam", "script", script)
    report = book.add_document(book.add_folder(), "Report", "{{ beam.values.tip }}", bindings=(binding,))
    return scripts, book, script, report


def _asset(book):
    return book.add_asset("Local filename", "image/png", 1, 1, png_rgba(1, 1, bytes(4)))


def test_preview_tracks_embedded_and_captured_images_only_when_used():
    scripts, book = ScriptLibrary(), Library()
    embedded, image, other = _asset(book), _asset(book), _asset(book)
    uid = unique_id()
    book.captures[uid] = Capture(uid, "Model", "{}", "state", image, "2026-09-10T12:00:00+00:00")
    doc = book.add_document(book.add_folder(), "Report",
                            f'![plot](asset://{embedded}) {{{{ captures["model"] }}}}',
                            bindings=(Binding("model", "capture", uid),))

    def inputs():
        return Resolver(book, book.items[doc], scripts).preview_inputs()

    original = inputs()
    book.replace_asset(other, "image/png", 2, 2, png_rgba(2, 2, bytes(16)))
    assert inputs() == original
    book.replace_asset(embedded, "image/png", 2, 2, png_rgba(2, 2, bytes(16)))
    changed = inputs()
    assert changed != original
    book.captures[uid] = replace(book.captures[uid], asset=other)
    assert inputs() != changed


def test_stable_named_results_and_snapshot_isolation():
    scripts, book, script, report = _book()
    resolver = Resolver(book, book.items[report], scripts)
    for _, suffix in outputs(scripts.items[script]):
        assert not resolver("beam" + suffix).error
    assert resolver("beam.values.tip:.3f unit").text == "-2.687 mm"
    assert resolver('beam.values["比率"] | .2%').text == "3.50%"
    assert resolver('beam.values["Relative error"]:.2%').text == "3.20%"
    assert resolver("beam.elapsed_s:.3f unit").text == "0.125 s"
    assert resolver("beam.status").text == "Up to date"
    assert resolver("beam.values").table[2] == ("At <tip>", "-2.687", "mm")
    original = scripts.items[script].result
    meta = json.loads(original.metadata)
    meta["outputs"]["figures"] = {"deflection": 0}
    scripts.edit(script, name="Other", result=replace(original, metadata=json.dumps(meta)))
    current = Resolver(book, book.items[report], scripts)
    assert Image.open(BytesIO(resolver("beam.figures.deflection").image())).size == (2, 2)
    assert Image.open(BytesIO(current('beam.figures["deflection"]').image())).size == (1, 1)
    assert current("beam.figures[1]").image() == resolver("beam.figures.deflection").image()
    assert current("beam.values.tip").text == "-2.687"


def test_stale_broken_and_not_executed_preserve_identity_and_never_run_scripts(tmp_path):
    scripts, book, script, report = _book()
    entry = book.items[report]
    stale = Resolver(book, entry, scripts, {script: "Update Required"})
    assert stale.status() == "Update Required"
    assert stale("beam.values.tip").text == "-2.687"
    target = tmp_path / "beam.html"
    assert export_html(target, entry.source, stale) == ("Update Required · beam",)
    text = target.read_text()
    assert "Update Required" in text and "-2.687" in text
    assert "NOT FOR PUBLICATION" not in text and "raise RuntimeError" not in text
    gone = scripts.items.pop(script)
    scripts.add_script(gone.parent[1], gone.name, "pass", result=gone.result, keep_results=True)
    assert Resolver(book, entry, scripts).status() == "Broken Reference"
    scripts.items[script] = replace(gone, result=None)
    assert Resolver(book, entry, scripts).status() == "Not Executed"


@pytest.mark.parametrize("expr", [
    'beam.values[0]', "beam.__dict__", 'beam.values["tip"]', "beam.values.tip.__class__",
    "beam.values.tip:.999999f", 'beam.eval("print(3)")', 'beam.figures[-1]', "beam.figures[2]",
    'beam.figures["missing"]', "beam.figures.deflection:.2f", r'captures["\ud800"]',
])
def test_invalid_expressions_are_reported_locally(expr):
    scripts, book, script, report = _book()
    text = "{{ " + expr + " }} {{ beam.values.tip }}"
    response = render(text, Resolver(book, book.items[report], scripts))
    assert len(response.errors) == 1 and b"-2.687" in response.body.encode()


def test_insertion_timestamps_on_prepend_append_and_deletion():
    book = Library()
    uid = _asset(book)
    tag = f"![first](asset://{uid})"
    original = occurrences(tag)
    prepend = occurrences(tag + tag, original, tag, suffix_length=len(tag))
    assert prepend[0].uid != prepend[1].uid and prepend[1] == original[0]
    append = occurrences(tag + tag, original, tag, suffix_length=0)
    assert append[0] == original[0] and append[1].uid != original[0].uid
    above = f"![above](asset://{uid})\n\n" + tag
    rows = occurrences(above, original, tag)
    assert rows[1] == original[0]
    assert occurrences(tag, rows, above) == original


def test_asset_use_dates_survive_replacement_and_cross_document_copy_skips_code():
    book = Library()
    uid = _asset(book)
    other = _asset(book)
    tag = f"![図](asset://{uid})"
    lead = f"例 💡 `{tag}`\n\n~~~markdown\n{tag}\n~~~\n\n"
    source = lead + tag + "\n\n" + tag
    doc = book.add_document(book.add_folder(), "Report", source)
    old = book.items[doc]
    first, second = old.usages
    assert first.uid != second.uid
    assert usage_spans(source)[1] == (source.rindex("asset://"), len(source)-1)
    book.replace_usage(doc, second.uid, other)
    replaced = book.items[doc]
    assert replaced.source == lead + tag + "\n\n" + tag.replace(uid, other)
    assert replaced.usages == (first, replace(second, asset=other))
    resolver = Resolver(book, replaced, ScriptLibrary())
    assert resolver.status() == "Up to date"
    for position, usage in enumerate(replaced.usages):
        date = datetime.fromisoformat(usage.inserted_at).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        assert resolver("asset://" + usage.asset, position).tooltip == "Inserted · " + date
    assert "Local filename" not in render(replaced.source, resolver).body
    destination = Library()
    report, = destination.paste(book, [doc], ("folder", destination.add_folder()))
    destination.validate()
    pasted = destination.items[report]
    assert pasted.source.startswith(lead)
    assert len(destination.assets) == 2
    for usage in pasted.usages:
        assert usage.asset in destination.assets and usage.asset not in book.assets
        assert usage.uid not in {first.uid, second.uid}
    destination.items[report] = replace(pasted, usages=pasted.usages[::-1])
    with pytest.raises(ValueError, match="usage"):
        destination.validate()


def test_dirty_capture_never_inherits_fixed_paste_date():
    book, view = Library(), unique_id()
    asset = _asset(book)
    captured = "2023-01-10T12:00:00+00:00"
    book.captures[view] = Capture(view, "View", "{}", "fingerprint", asset, captured)
    doc = book.add_document(book.add_folder(), "Report", '{{ captures["view"] }}',
                            bindings=(Binding("view", "capture", view),))
    resolve = Resolver(book, book.items[doc], ScriptLibrary(), {view: "Update Required"})
    assert resolve.status() == "Update Required"
    picture = resolve('captures["view"]')
    assert picture.tooltip.startswith("Captured · 2023")
    assert picture.image() == bytes(book.assets[asset].blob)
    del book.assets[asset]
    assert Resolver(book, book.items[doc], ScriptLibrary()).status() == "Missing Asset"
