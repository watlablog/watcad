"""Application and empty-workspace artwork, bundled with the GUI package."""

from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon


_ASSETS = Path(__file__).with_name("assets")


def application_icon():
    # The macOS Dock needs concrete image representations. Render physical
    # pixel sizes independent of the scale of the screen used at startup.
    source = QIcon(str(_ASSETS / "app-icon.svg"))
    icon = QIcon()
    for side in (16, 32, 64, 128, 256, 512, 1024):
        icon.addPixmap(source.pixmap(QSize(side, side), 1.0))
    return icon


def workspace_logo():
    return QIcon(str(_ASSETS / "workspace.svg"))
