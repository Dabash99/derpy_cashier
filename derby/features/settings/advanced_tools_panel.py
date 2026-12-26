"""Settings -> أدوات متقدمة: today, just the go-live cleanup button."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from PySide2.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.features.settings.go_live_cleanup_dialog import GoLiveCleanupDialog


class AdvancedToolsPanel(QWidget):
    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, db_path: Path, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._db_path = db_path
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, tokens.SPACE_4, 0, 0)
        outer.setSpacing(tokens.SPACE_3)
        card = QFrame()
        card.setProperty("variant", "panel")
        outer.addWidget(card)
        outer.addStretch(1)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5)
        layout.setSpacing(tokens.SPACE_3)
        title = QLabel(ar.SENSITIVE_ZONE_TITLE)
        title.setProperty("role", "blockTitle")
        layout.addWidget(title)
        hint = QLabel(ar.ADVANCED_TOOLS_TITLE)
        hint.setProperty("role", "captionMuted")
        layout.addWidget(hint)

        cleanup_button = QPushButton(ar.ADVANCED_CLEANUP_BUTTON)
        cleanup_button.setProperty("danger", "true")
        cleanup_button.clicked.connect(self._on_cleanup)
        row = QHBoxLayout()
        row.addWidget(cleanup_button)
        row.addStretch(1)
        layout.addLayout(row)

        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

    def _on_cleanup(self) -> None:
        dialog = GoLiveCleanupDialog(self._conn, self._user, self._db_path, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self._status_label.setText(dialog.result_message)
