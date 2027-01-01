"""Product clipboard selection and command routing without a Qt window."""

from unittest.mock import Mock, call

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyvistaqt")
from PySide6.QtGui import QKeySequence

from watcad import producttree
from watcad.document import History, PartDocument
from watcad.pasteui import BodyCommands


@pytest.fixture
def commands():
    window = Mock(active_simulation=None, active_motion=None)
    window.can_switch.return_value = True
    window._action.side_effect = lambda name, fn, shortcut=None: Mock(trigger=fn, shortcut=shortcut)
    window.active_product.tree.keys.return_value = [("node", "root")]
    window.body_commands = BodyCommands(window, Mock())
    return window.body_commands


@pytest.mark.parametrize("selection", [
    [], [("node", "child")], [("node", "root"), ("node", "child")], [("constraint", "fix")],
])
def test_only_single_product_root_can_copy(commands, selection):
    source = commands.window.active_product
    source.tree.keys.return_value = selection
    commands.refresh()
    commands.copy_action.setEnabled.assert_called_once_with(False)
    commands.copy()
    source.copy_component.assert_not_called()


def test_copy_paste_across_products_and_lock_during_edit(commands):
    window = commands.window
    source = window.active_product
    commands.clipboard = commands.source = commands.elements = object()
    commands.refresh()
    commands.copy_action.setEnabled.assert_called_once_with(True)
    commands.paste_action.setEnabled.assert_called_once_with(False)
    assert commands.copy_action.shortcut == QKeySequence.StandardKey.Copy
    assert commands.paste_action.shortcut == QKeySequence.StandardKey.Paste
    commands.copy_action.trigger()
    source.copy_component.assert_called_once_with()
    assert commands.clipboard is commands.source is commands.elements is None
    target = window.active_product = Mock()
    window.can_switch.return_value = False
    commands.refresh()
    commands.copy_action.setEnabled.assert_called_with(False)
    commands.paste_action.setEnabled.assert_called_with(False)
    commands.paste()
    target.paste.assert_not_called()
    window.can_switch.return_value = True
    commands.refresh()
    commands.paste_action.setEnabled.assert_called_with(True)
    commands.special_action.setEnabled.assert_called_with(False)
    commands.paste_action.trigger()
    commands.paste_action.trigger()
    assert target.paste.call_args_list == [call(source.copy_component.return_value)] * 2


def test_motion_blocks_hidden_product_clipboard_until_assembly_resumes(commands):
    window = commands.window
    window.active_motion = object()
    commands.component = object()
    commands.refresh()
    for action in (commands.copy_action, commands.paste_action, commands.special_action):
        action.setEnabled.assert_called_once_with(False)
    commands.copy()
    commands.paste()
    window.active_product.copy_component.assert_not_called()
    window.active_product.paste.assert_not_called()
    window.active_motion = None
    commands.refresh()
    commands.copy_action.setEnabled.assert_called_with(True)
    commands.paste_action.setEnabled.assert_called_with(True)


def test_failed_copy_keeps_previous_component(commands):
    source = commands.window.active_product
    previous = commands.component = object()
    source.copy_component.side_effect = ValueError("Missing reference")
    commands.copy_action.trigger()
    source.error.assert_called_once_with("Missing reference")
    assert commands.component is previous


def test_copying_part_root_replaces_product_for_next_paste(commands):
    window = commands.window
    commands.copy_action.trigger()
    product = window.active_product
    window.active_product = None
    window.history = History(PartDocument("Bolt"), {})
    window.part_tree.linked = False
    window.part_tree.keys.return_value = [("part", None)]
    commands.refresh()
    commands.copy_action.setEnabled.assert_called_with(True)
    commands.copy_action.trigger()
    assert commands.component.history.session.document_id == window.history.session.document_id
    window.active_product = product
    commands.paste_action.trigger()
    product.paste.assert_called_once_with(commands.component)


@pytest.mark.parametrize("node", ["root", "child"])
def test_internal_product_context_menu(commands, monkeypatch, node):
    ws = commands.window.active_product
    tree = ws.tree
    tree.ws = ws
    ws.window = commands.window
    ws.history.document.node.return_value = {"kind": "Internal"}
    tree._key.return_value = ("node", node)
    tree.keys.return_value = [("node", node)]
    menu = Mock()
    monkeypatch.setattr(producttree, "QMenu", lambda _: menu)
    producttree.ProductTree.menu(tree, None)
    actions = menu.addAction.call_args_list
    assert (call(commands.copy_action) in actions) == (node == "root")
    assert call(commands.paste_action) in actions
