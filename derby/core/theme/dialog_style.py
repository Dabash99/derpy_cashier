"""Gives every app dialog the Figma Dialog spacing (24px padding, 14px
between rows) without touching each dialog's own layout code.

QSS cannot set a layout's margins, so one application-wide event filter
applies them the first time a QDialog is shown. Native/system dialogs
(file pickers, message boxes) keep the platform look.
"""
from __future__ import annotations

from PySide2.QtCore import QEvent, QObject, Qt
from PySide2.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout,
)

from derby.core.theme import tokens

_STYLED_FLAG = "_dialogSpacingApplied"
_SKIPPED = (QFileDialog, QMessageBox)


class DialogSpacingFilter(QObject):
    def eventFilter(self, obj, event) -> bool:  # noqa: N802 -- Qt override
        if event.type() == QEvent.Show and isinstance(obj, QDialog) and not isinstance(obj, _SKIPPED):
            if not obj.property(_STYLED_FLAG):
                obj.setProperty(_STYLED_FLAG, True)
                layout = obj.layout()
                if layout is not None:
                    layout.setContentsMargins(tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6, tokens.SPACE_6)
                    layout.setSpacing(tokens.SPACE_3)
                    # Figma Dialog: a Title-2 heading inside the dialog; the
                    # window title is the same text, so reuse it.
                    if isinstance(layout, QVBoxLayout) and obj.windowTitle():
                        heading = QLabel(obj.windowTitle())
                        heading.setProperty("role", "dialogTitle")
                        layout.insertWidget(0, heading)
                # Figma fields have their label ABOVE the control.
                for form in obj.findChildren(QFormLayout):
                    form.setRowWrapPolicy(QFormLayout.WrapAllRows)
                for box in obj.findChildren(QDialogButtonBox):
                    _style_button_box(box)
                    # Pin the footer to the reading-start (right) edge at its
                    # natural width, like Figma; Qt would put it on the left.
                    if layout is not None:
                        layout.setAlignment(box, Qt.AlignRight | Qt.AlignAbsolute)
        return False


def _style_button_box(box: QDialogButtonBox) -> None:
    """Accept-role buttons are primary (amber), reject-role buttons secondary
    (black), like the Figma Dialog footer; both keep their natural width."""
    box.setCenterButtons(False)
    for button in box.buttons():
        role = box.buttonRole(button)
        if role in (QDialogButtonBox.AcceptRole, QDialogButtonBox.YesRole, QDialogButtonBox.ApplyRole):
            button.setProperty("variant", "primary")
        elif role in (QDialogButtonBox.RejectRole, QDialogButtonBox.NoRole):
            button.setProperty("variant", "secondary")
        button.style().unpolish(button)
        button.style().polish(button)


def install(app) -> DialogSpacingFilter:
    """Keep the returned filter referenced (the app does) or it is garbage collected."""
    dialog_filter = DialogSpacingFilter(app)
    app.installEventFilter(dialog_filter)
    return dialog_filter
