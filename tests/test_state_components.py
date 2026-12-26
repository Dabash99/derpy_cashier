"""Reusable Figma state widgets: Toast, LoadingSkeleton, EmptyState."""
from __future__ import annotations

from PySide2.QtWidgets import QWidget

from derby.core.components.empty_state import EmptyState
from derby.core.components.skeleton import SKELETON_COLUMNS, SKELETON_ROWS, LoadingSkeleton
from derby.core.components.toast import Toast


def test_toast_shows_text_then_hides(qapp):
    parent = QWidget()
    parent.resize(600, 400)
    toast = Toast(parent)
    assert toast.isHidden()
    toast.show_message("تم حفظ الطلب", duration_ms=10)
    assert toast.text() == "تم حفظ الطلب"
    assert not toast.isHidden()
    toast._timer.timeout.emit()
    assert toast.isHidden()


def test_toast_sits_at_the_bottom_left_not_over_the_rtl_sidebar(qapp):
    parent = QWidget()
    parent.resize(600, 400)
    toast = Toast(parent)
    toast.show_message("x")
    assert toast.geometry().left() == 24
    assert toast.geometry().bottom() <= parent.height() - 24 + 1


def test_skeleton_has_figma_grid(qapp):
    skeleton = LoadingSkeleton()
    bars = [w for w in skeleton.findChildren(QWidget) if w.property("variant") == "skeletonBar"]
    assert len(bars) == SKELETON_ROWS * SKELETON_COLUMNS


def test_empty_state_message(qapp):
    state = EmptyState("لا توجد عناصر")
    assert state.message_label.text() == "لا توجد عناصر"
