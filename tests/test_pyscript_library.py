"""Order, clipboard, identity and size validation without Qt or the CAD kernel."""
from contextlib import closing
from dataclasses import replace
import sqlite3

import pytest

from watcad.pyscript import library as lib


def test_copy_subtrees_reorders_and_preserves_original_metadata():
    a = lib.ScriptLibrary()
    f = a.add_folder()
    child = a.add_folder(("folder", f), "Children")
    first = a.add_script(child, "Check", "1")
    second = a.add_script(child, "check", "2")
    assert a.items[second].name == "check (2)"
    old = a.items[first]
    with pytest.raises(ValueError, match="already in use"):
        a.edit(second, name="Check")
    a.move([second], ("folder", child), first)
    assert a.items[first] == replace(old, position=1)
    with pytest.raises(ValueError, match="descendant"):
        a.move([f], ("folder", child))
    a.edit(first, name="Evaluate", description="A", source="3")
    assert a.items[first].revision == 2
    b = lib.ScriptLibrary()
    root, = b.paste(a.branch([first, child, f]), lib.ROOT)
    assert not a.items.keys() & b.items.keys()
    assert [e.name for e in b.branch([root])] == ["Python Scripts", "Children", "check (2)", "Evaluate"]
    a.remove([child, first])
    a.validate({lib.ROOT})
    b.validate({lib.ROOT})
    assert len(a.items) == 1 and len(b.items) == 4


def test_nested_rescue_and_unique_when_root_name_exists():
    scripts = lib.ScriptLibrary()
    scripts.add_folder()
    orphan = scripts.add_folder(("spec", "m1"))
    child = scripts.add_folder(("folder", orphan))
    scripts.rescue({lib.ROOT})
    assert scripts.items[child].parent == ("folder", orphan)
    assert scripts.items[orphan].name == "Python Scripts (2)"
    scripts.validate({lib.ROOT})
    scripts.items[orphan] = replace(scripts.items[orphan], parent=("folder", child))
    with pytest.raises(ValueError, match="nesting"):
        scripts.validate({lib.ROOT})


def test_roundtrip_uses_same_utf8_limit_and_digest(monkeypatch):
    scripts = lib.ScriptLibrary()
    folder = scripts.add_folder(name="A")
    scripts.add_script(folder, "b", "x", "日本")
    monkeypatch.setattr(lib, "_MAX_BYTES", 9)
    with closing(sqlite3.connect(":memory:")) as db:
        for command in lib.SCHEMA:
            db.execute(command)
        lib.write(db, scripts)
        assert lib.read(db) == scripts
        monkeypatch.setattr(lib, "_MAX_BYTES", 8)
        with pytest.raises(ValueError, match="too large"):
            scripts.validate()
        with pytest.raises(ValueError, match="too large"):
            lib.read(db)
        monkeypatch.setattr(lib, "_MAX_BYTES", 9)
        db.execute("UPDATE python_scripts SET source='y'")
        with pytest.raises(ValueError, match="checksum"):
            lib.read(db)
