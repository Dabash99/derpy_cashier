"""Screen-relative sizing for top-level windows and dialogs.

No window or dialog in derby/ picks a fixed pixel size: a dialog asks for
a fraction of its screen's *available* geometry (desktop minus taskbar)
via size_dialog() below, so it looks right on a small Windows 7 netbook
and a large 1080p till alike. The main window itself is maximized (or, if
the owner picked "وضع ملء الشاشة" in Settings, truly fullscreen) rather
than resized to anything here -- see MainWindow.apply_window_mode().
"""
from __future__ import annotations

from typing import Optional

from PySide2.QtCore import QRect, QSize
from PySide2.QtWidgets import QApplication, QWidget

_FALLBACK_GEOMETRY = QRect(0, 0, 1024, 768)


def available_geometry(widget: Optional[QWidget] = None) -> QRect:
    """The usable desktop area (minus the taskbar) of the screen `widget`
    is on, or the primary screen if it has none yet (not shown, or no
    screen attached at all -- e.g. under pytest-qt offscreen)."""
    screen = widget.screen() if widget is not None else None
    if screen is None:
        screen = QApplication.primaryScreen()
    if screen is None:
        return _FALLBACK_GEOMETRY
    return screen.availableGeometry()


def fraction_size(widget: QWidget, width_fraction: float, height_fraction: float, minimum: QSize = None) -> QSize:
    """A QSize that is a fraction of `widget`'s screen's available
    geometry, floored at `minimum` so a dialog never shrinks below what
    its own content needs on a very small screen."""
    geometry = available_geometry(widget)
    width = int(geometry.width() * width_fraction)
    height = int(geometry.height() * height_fraction)
    if minimum is not None:
        width = max(width, minimum.width())
        height = max(height, minimum.height())
    return QSize(width, height)


def size_dialog(dialog: QWidget, width_fraction: float, height_fraction: float, minimum: QSize = None) -> None:
    """Resize `dialog` to a fraction of its screen's available geometry
    and center it there -- the proportional replacement for a fixed
    `dialog.resize(w, h)`."""
    size = fraction_size(dialog, width_fraction, height_fraction, minimum)
    dialog.resize(size)
    geometry = available_geometry(dialog)
    x = geometry.x() + (geometry.width() - size.width()) // 2
    y = geometry.y() + (geometry.height() - size.height()) // 2
    dialog.move(max(geometry.x(), x), max(geometry.y(), y))
