"""Gives every app dialog the Figma Dialog spacing (24px padding, 14px
between rows) without touching each dialog's own layout code.

QSS cannot set a layout's margins, so one application-wide event filter
applies them the first time a QDialog is shown. Native/system dialogs
(file pickers, message boxes) keep the platform look.
"""
from __future__ import annotations

from PySide2.QtCore import QEvent, QObject
from PySide2.QtWidgets import QDialog, QFileDialog, QMessageBox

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
        return False


def install(app) -> DialogSpacingFilter:
    """Keep the returned filter referenced (the app does) or it is garbage collected."""
    dialog_filter = DialogSpacingFilter(app)
    app.installEventFilter(dialog_filter)
    return dialog_filter
