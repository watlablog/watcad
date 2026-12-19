"""Common setup for modeling tests that start from the editable sample."""

from watcad.ui import ViewerWindow


def sample_window():
    # These tests may create additional parts and leave a command running.
    # File tests use real confirmation paths and do not use this helper.
    w = ViewerWindow(sample=True)
    w.confirm_discard = lambda: True
    w.files._discard_draft = lambda: True
    w.files.confirm_modified = lambda keys: []
    return w
