"""Owner-only alerts on الرئيسية: one Banner per alert, two per row
(Figma "Warnings" row). Hidden entirely when there is nothing to warn about.
"""
from __future__ import annotations

import sqlite3

from PySide2.QtCore import Signal
from PySide2.QtWidgets import QGridLayout, QWidget

from derby.core.components.banner import TONE_ERROR, TONE_WARNING, Banner
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.features.dashboard import alerts_service

_COLUMNS = 2


class AlertsCenter(QWidget):
    navigate_requested = Signal(str)

    def __init__(self, conn: sqlite3.Connection, parent: QWidget = None) -> None:
        super().__init__(parent)
        self.setObjectName("AlertsCenter")
        self._conn = conn
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(tokens.SPACE_4)
        self._grid.setVerticalSpacing(tokens.SPACE_3)
        for column in range(_COLUMNS):
            self._grid.setColumnStretch(column, 1)
        self.reload()

    def reload(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        alerts = alerts_service.compute_alerts(self._conn)
        if not alerts:
            self.setVisible(False)
            return
        self.setVisible(True)

        for index, alert in enumerate(alerts):
            tone = TONE_ERROR if alert.severity == alerts_service.SEVERITY_ERROR else TONE_WARNING
            banner = Banner(alert.text, tone)
            if alert.navigate_key:
                banner.set_action(
                    ar.ALERTS_CENTER_VIEW_BUTTON,
                    lambda key=alert.navigate_key: self.navigate_requested.emit(key),
                )
            row, column = divmod(index, _COLUMNS)
            self._grid.addWidget(banner, row, column)
