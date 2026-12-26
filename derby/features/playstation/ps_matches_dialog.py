"""شاشة الماتشات: the device's matches screen. Live match count and a
countdown to the next match, one big "خسر: <name>" button per open player,
the pending list (assign any match individually, or "بدون خسران"), player
chips with running totals and "قفل فاتورة", plus +/− correction, undo and
"إنهاء الماتشات".

It refreshes from a 1-second QTimer, but only rebuilds its button grids
when the underlying data actually changed (signature check), so tapping
a button is never lost to a rebuild mid-click.
"""
from __future__ import annotations

import sqlite3
from typing import Optional

from PySide2.QtCore import QTimer
from PySide2.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from derby.core.db import ps_devices_repo
from derby.core.i18n import ar
from derby.core.theme import tokens
from derby.core.theme.fonts import numeric_font
from derby.core.theme.scale import size_dialog
from derby.core.utils.money import format_egp
from derby.features.playstation import match_guard, ps_match_service
from derby.features.playstation.ps_player_dialogs import PlayerNameDialog, PsPlayerInvoiceDialog
from derby.features.pos.exceptions import ApprovalLockedOutError, DeviceRateNotSetError, WrongApprovalPinError
from derby.features.pos.owner_pin_prompt import ask_for_owner_pin

_MODE_LABELS = ps_match_service._MODE_LABELS
_LOSS_COLUMNS = 3


def format_mmss(total_seconds: int) -> str:
    minutes, seconds = divmod(max(0, int(total_seconds)), 60)
    return "{0:02d}:{1:02d}".format(minutes, seconds)


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.deleteLater()
        elif item.layout() is not None:
            _clear(item.layout())


class PsMatchesDialog(QDialog):
    def __init__(self, conn: sqlite3.Connection, device_id: int, user: sqlite3.Row, parent=None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._device_id = device_id
        self._user = user
        self._signature = None
        self._last_count = None
        device = ps_devices_repo.get_device(conn, device_id)
        self.setWindowTitle(ar.PS_MATCHES_TITLE.format(device=device["name"]))
        size_dialog(self, 0.85, 0.88)
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self.refresh()
        self._timer.start()

    # -- construction --------------------------------------------------------

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)

        header = QHBoxLayout()
        self._count_label = QLabel("")
        self._count_label.setFont(numeric_font(tokens.FONT_SIZE_DISPLAY, bold=True))
        header.addWidget(self._count_label)
        self._next_label = QLabel("")
        self._next_label.setProperty("role", "title")
        header.addWidget(self._next_label)
        header.addStretch(1)
        self._pending_badge = QLabel("")
        self._pending_badge.setProperty("variant", "badge")
        header.addWidget(self._pending_badge)
        outer.addLayout(header)

        price_row = QHBoxLayout()
        price_row.addWidget(QLabel(ar.PS_MATCHES_PRICE_TYPE_LABEL))
        self._mode_buttons = {}
        for mode, label in ((ps_match_service.ps_service.MODE_SINGLE, ar.PS_MATCH_MODE_SINGLE),
                            (ps_match_service.ps_service.MODE_MULTI, ar.PS_MATCH_MODE_MULTI)):
            button = QPushButton(label)
            button.setProperty("variant", "chip")  # checked state is drawn by the chip QSS
            button.setCheckable(True)
            button.clicked.connect(lambda _c=False, m=mode: self._on_mode(m))
            price_row.addWidget(button)
            self._mode_buttons[mode] = button
        price_row.addStretch(1)
        outer.addLayout(price_row)

        self._notice = QLabel("")
        self._notice.setProperty("role", "success")
        outer.addWidget(self._notice)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self._loss_grid = QGridLayout()
        self._loss_grid.setSpacing(tokens.SPACE_3)
        body_layout.addLayout(self._loss_grid)

        pending_title = QLabel(ar.PS_MATCHES_PENDING_TITLE)
        pending_title.setProperty("role", "subtitle")
        body_layout.addWidget(pending_title)
        self._pending_layout = QVBoxLayout()
        body_layout.addLayout(self._pending_layout)

        players_title = QLabel(ar.PS_MATCHES_PLAYERS_TITLE)
        players_title.setProperty("role", "subtitle")
        body_layout.addWidget(players_title)
        self._players_layout = QVBoxLayout()
        body_layout.addLayout(self._players_layout)
        body_layout.addStretch(1)

        self._error = QLabel("")
        self._error.setProperty("role", "error")
        self._error.setWordWrap(True)
        outer.addWidget(self._error)

        actions = QHBoxLayout()
        for text, handler, variant in (
            (ar.PS_MATCHES_ADD_PLAYER_BUTTON, self._on_add_player, "primary"),
            (ar.PS_MATCHES_UNDO_BUTTON, self._on_undo, None),
            (ar.PS_MATCHES_ADD_BUTTON, lambda: self._on_adjust(+1), None),
            (ar.PS_MATCHES_REMOVE_BUTTON, lambda: self._on_adjust(-1), None),
            (ar.PS_MATCHES_END_BUTTON, self._on_end, "danger"),
            (ar.PS_MATCHES_CLOSE_BUTTON, self.accept, None),
        ):
            button = QPushButton(text)
            button.setMinimumHeight(tokens.CONTROL_HEIGHT_PRIMARY)
            if variant == "primary":
                button.setProperty("variant", "primary")
            elif variant == "danger":
                button.setProperty("danger", "true")
            button.clicked.connect(handler)
            actions.addWidget(button)
        outer.addLayout(actions)

    # -- rendering ---------------------------------------------------------------

    def refresh(self) -> None:
        created = ps_match_service.sync(self._conn, self._device_id, self._user["id"], notify=False)
        state = ps_match_service.get_state(self._conn, self._device_id)
        if state is None:
            self._timer.stop()
            self.accept()
            return
        if created and self._last_count is not None:
            self._notice.setText(ar.PS_MATCHES_ADDED_NOTICE.format(count=state["count"]))
            QTimer.singleShot(4000, lambda: self._notice.setText(""))
        self._last_count = state["count"]

        self._count_label.setText(ar.PS_MATCHES_COUNT_LABEL.format(count=state["count"]))
        self._next_label.setText(ar.PS_MATCHES_NEXT_LABEL.format(time=format_mmss(state["seconds_to_next"])))
        self._pending_badge.setText(ar.PS_MATCHES_PENDING_BADGE.format(count=state["pending_count"]))
        self._pending_badge.setProperty("role", "error" if state["pending_count"] else "subtitle")
        for mode, button in self._mode_buttons.items():
            button.setChecked(mode == state["mode"])

        signature = (
            state["mode"],
            tuple((r["id"], r["price_piasters"]) for r in state["pending_rounds"]),
            tuple((p["row"]["id"], p["row"]["name"], p["total_piasters"], p["matches_count"]) for p in state["players"]),
        )
        if signature != self._signature:
            self._signature = signature
            self._rebuild(state)

    def _rebuild(self, state) -> None:
        _clear(self._loss_grid)
        _clear(self._pending_layout)
        _clear(self._players_layout)
        players = state["players"]

        if not players:
            self._loss_grid.addWidget(QLabel(ar.PS_MATCHES_NO_PLAYERS), 0, 0)
        for index, entry in enumerate(players):
            player = entry["row"]
            button = QPushButton(ar.PS_MATCHES_LOST_BUTTON.format(name=player["name"]))
            button.setMinimumHeight(int(tokens.CONTROL_HEIGHT_PRIMARY * 1.5))
            button.setProperty("variant", "primary")
            button.setEnabled(state["pending_count"] > 0)
            button.clicked.connect(lambda _c=False, pid=player["id"]: self._on_loss(pid))
            self._loss_grid.addWidget(button, *divmod(index, _LOSS_COLUMNS))

        if not state["pending_rounds"]:
            self._pending_layout.addWidget(QLabel(ar.PS_MATCHES_NO_PENDING))
        for round_row in state["pending_rounds"]:
            row = QHBoxLayout()
            row.addWidget(
                QLabel(
                    ar.PS_MATCHES_PENDING_ROW.format(
                        seq=round_row["seq"], mode=_MODE_LABELS[round_row["mode"]], price=format_egp(round_row["price_piasters"])
                    )
                ),
                1,
            )
            assign = QPushButton(ar.PS_MATCHES_ASSIGN_MENU)
            assign.setEnabled(bool(players))
            menu = QMenu(assign)
            for entry in players:
                action = menu.addAction(entry["row"]["name"])
                action.triggered.connect(
                    lambda _c=False, pid=entry["row"]["id"], rid=round_row["id"]: self._on_loss(pid, rid)
                )
            assign.setMenu(menu)
            row.addWidget(assign)
            draw = QPushButton(ar.PS_MATCHES_NO_LOSER)
            draw.clicked.connect(lambda _c=False, rid=round_row["id"]: self._run(
                lambda: ps_match_service.mark_no_loser(self._conn, self._device_id, rid, self._user)))
            row.addWidget(draw)
            self._pending_layout.addLayout(row)

        for entry in players:
            player = entry["row"]
            row = QHBoxLayout()
            chip = QLabel(ar.PS_PLAYER_CHIP.format(name=player["name"], total=format_egp(entry["total_piasters"])))
            chip.setProperty("variant", "badge")
            row.addWidget(chip, 1)
            rename = QPushButton(ar.PS_PLAYER_RENAME_BUTTON)
            rename.clicked.connect(lambda _c=False, p=player: self._on_rename(p))
            row.addWidget(rename)
            close = QPushButton(ar.PS_PLAYER_CLOSE_BUTTON)
            close.setProperty("variant", "primary")
            close.clicked.connect(lambda _c=False, pid=player["id"]: self._on_close_player(pid))
            row.addWidget(close)
            self._players_layout.addLayout(row)

    # -- actions -----------------------------------------------------------------------

    def _run(self, action) -> bool:
        """Runs a service call and shows its error in-place. Returns True on
        success. A blocked device-close lists every reason in one box."""
        self._error.setText("")
        try:
            action()
        except match_guard.DeviceCloseBlockedError as error:
            QMessageBox.warning(self, ar.PS_BLOCK_TITLE, "\n".join(error.reasons))
            return False
        except (ps_match_service.MatchError, DeviceRateNotSetError) as error:
            self._error.setText(str(error))
            return False
        except (WrongApprovalPinError, ApprovalLockedOutError) as error:
            self._error.setText(str(error))
            return False
        self.refresh()
        return True

    def _on_loss(self, player_id: int, round_id: Optional[int] = None) -> None:
        self._run(lambda: ps_match_service.assign_to_player(self._conn, self._device_id, player_id, self._user, round_id=round_id))

    def _on_mode(self, mode: str) -> None:
        self._run(lambda: ps_match_service.start_matches(self._conn, self._device_id, mode, self._user))

    def _on_undo(self) -> None:
        self._run(lambda: ps_match_service.undo_last(self._conn, self._device_id, self._user))

    def _on_adjust(self, delta: int) -> None:
        def go(pin=None):
            ps_match_service.adjust_matches(self._conn, self._device_id, delta, self._user, approving_pin=pin)

        self._error.setText("")
        try:
            go()
        except (WrongApprovalPinError, ApprovalLockedOutError):
            pin = ask_for_owner_pin(self)
            if pin is None:
                return
            self._run(lambda: go(pin))
            return
        except (ps_match_service.MatchError, DeviceRateNotSetError) as error:
            self._error.setText(str(error))
            return
        self.refresh()

    def _on_add_player(self) -> None:
        dialog = PlayerNameDialog(self._conn, ar.PS_PLAYER_NAME_DIALOG_TITLE, ar.PS_PLAYER_NAME_PROMPT, parent=self)
        if dialog.exec_() == QDialog.Accepted:
            self._run(lambda: ps_match_service.add_player(self._conn, self._device_id, dialog.name(), self._user))

    def _on_rename(self, player: sqlite3.Row) -> None:
        dialog = PlayerNameDialog(
            self._conn, ar.PS_PLAYER_RENAME_BUTTON, ar.PS_PLAYER_RENAME_PROMPT, initial=player["name"], parent=self
        )
        if dialog.exec_() == QDialog.Accepted and dialog.name():
            self._run(lambda: ps_match_service.rename_player(self._conn, player["id"], dialog.name(), self._user))

    def _on_close_player(self, player_id: int) -> None:
        dialog = PsPlayerInvoiceDialog(self._conn, player_id, self._user, parent=self)
        dialog.exec_()
        self._signature = None
        self.refresh()

    def _on_end(self) -> None:
        if QMessageBox.question(self, ar.PS_MATCHES_END_BUTTON, ar.PS_MATCHES_END_CONFIRM) != QMessageBox.Yes:
            return
        if self._run(lambda: ps_match_service.end_matches(self._conn, self._device_id, self._user)):
            self.accept()

    def done(self, result) -> None:  # noqa: N802 -- Qt override
        self._timer.stop()
        super().done(result)
