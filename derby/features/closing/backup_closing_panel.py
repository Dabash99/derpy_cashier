"""Settings tab "النسخ الاحتياطي والإقفال" (owner only): the closing/
backup/WhatsApp settings, a status block, and the action buttons (backup
now, close today, retry secondary, restore, closures list). Every
backup/closing action runs on a ClosingWorker so the UI never freezes.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from derby.core import audit_service
from derby.core.components.field import LabeledField
from derby.core.db import backup_log_repo, day_closures_repo, settings_repo
from derby.core.i18n import ar
from derby.core.integrations import whatsapp
from derby.core.theme import tokens
from derby.core.utils.time_utils import parse_utc_iso, to_cairo, utc_now
from derby.features.closing import backup_service, closing_service
from derby.features.closing.backups_list_dialog import BackupsListDialog
from derby.features.closing.closing_worker import ClosingWorker
from derby.features.closing.closures_list_dialog import ClosuresListDialog
from derby.features.closing.restore_dialog import RestoreDialog


class BackupClosingPanel(QWidget):
    closed_today = Signal()  # tells the main window to refresh its banner

    def __init__(self, conn: sqlite3.Connection, user: sqlite3.Row, db_path: Path, parent: QWidget = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._user = user
        self._db_path = db_path
        self._worker: Optional[ClosingWorker] = None
        self._build_ui()
        self.reload()

    def _card(self, title: str, description: str):
        card = QFrame()
        card.setProperty("variant", "panel")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5, tokens.SPACE_5)
        layout.setSpacing(tokens.SPACE_3)
        title_label = QLabel(title)
        title_label.setProperty("role", "blockTitle")
        layout.addWidget(title_label)
        if description:
            hint = QLabel(description)
            hint.setProperty("role", "captionMuted")
            hint.setWordWrap(True)
            layout.addWidget(hint)
        return card, layout

    def _build_ui(self) -> None:
        # Cards (title + one-line description, fixed-width fields in two
        # columns), a sticky save bar that is live only after a change, and a
        # separate "منطقة حساسة" card for the restore button.
        self._loading = False
        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(tokens.SPACE_3)
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        content.setProperty("variant", "plain")
        outer = QVBoxLayout(content)
        outer.setContentsMargins(0, tokens.SPACE_4, tokens.SPACE_2, tokens.SPACE_4)
        outer.setSpacing(tokens.SPACE_4)

        closing_card, closing_layout = self._card(ar.CLOSING_CARD_TITLE, ar.CLOSING_CARD_DESC)
        self._enable_checkbox = QCheckBox(ar.CLOSING_ENABLE_LABEL)
        closing_layout.addWidget(self._enable_checkbox)
        grid = QGridLayout()
        grid.setHorizontalSpacing(tokens.SPACE_3)
        grid.setVerticalSpacing(tokens.SPACE_3)
        grid.setColumnStretch(2, 1)
        self._keep_count_input = QSpinBox()
        self._keep_count_input.setRange(1, 365)
        grid.addWidget(LabeledField(ar.CLOSING_KEEP_COUNT_LABEL, self._keep_count_input), 0, 0)
        self._monthly_keep_count_input = QSpinBox()
        self._monthly_keep_count_input.setRange(1, 60)
        grid.addWidget(LabeledField(ar.CLOSING_MONTHLY_KEEP_COUNT_LABEL, self._monthly_keep_count_input), 0, 1)
        self._warning_days_input = QSpinBox()
        self._warning_days_input.setRange(1, 30)
        grid.addWidget(LabeledField(ar.CLOSING_WARNING_DAYS_LABEL, self._warning_days_input), 1, 0)
        self._auto_hours_input = QSpinBox()
        self._auto_hours_input.setRange(0, 24)
        grid.addWidget(LabeledField(ar.CLOSING_AUTO_HOURS_LABEL, self._auto_hours_input), 1, 1)
        closing_layout.addLayout(grid)
        self._backup_on_exit_checkbox = QCheckBox(ar.CLOSING_BACKUP_ON_EXIT_LABEL)
        closing_layout.addWidget(self._backup_on_exit_checkbox)
        outer.addWidget(closing_card)

        whatsapp_card, whatsapp_layout = self._card(ar.CLOSING_WHATSAPP_CARD_TITLE, ar.CLOSING_WHATSAPP_CARD_DESC)
        whatsapp_row = QHBoxLayout()
        whatsapp_row.setSpacing(tokens.SPACE_3)
        self._whatsapp_number_input = QLineEdit()
        self._whatsapp_number_input.textChanged.connect(self._update_whatsapp_hint)
        whatsapp_row.addWidget(LabeledField(ar.CLOSING_WHATSAPP_NUMBER_LABEL, self._whatsapp_number_input))
        self._whatsapp_method_input = QComboBox()
        self._whatsapp_method_input.addItem(ar.CLOSING_WHATSAPP_METHOD_DESKTOP, whatsapp.METHOD_DESKTOP)
        self._whatsapp_method_input.addItem(ar.CLOSING_WHATSAPP_METHOD_BROWSER, whatsapp.METHOD_BROWSER)
        self._whatsapp_method_input.addItem(ar.CLOSING_WHATSAPP_METHOD_COPY, whatsapp.METHOD_COPY)
        whatsapp_row.addWidget(LabeledField(ar.CLOSING_WHATSAPP_METHOD_LABEL, self._whatsapp_method_input))
        whatsapp_row.addStretch(1)
        whatsapp_layout.addLayout(whatsapp_row)
        self._whatsapp_hint_label = QLabel("")
        self._whatsapp_hint_label.setProperty("role", "captionMuted")
        whatsapp_layout.addWidget(self._whatsapp_hint_label)
        outer.addWidget(whatsapp_card)

        folders_card, folders_layout = self._card(ar.CLOSING_FOLDERS_CARD_TITLE, ar.CLOSING_FOLDERS_CARD_DESC)
        self._primary_input, primary_row = self._build_folder_row()
        folders_layout.addWidget(LabeledField(ar.CLOSING_BACKUP_PRIMARY_LABEL, primary_row, width=0))
        self._secondary_input, secondary_row = self._build_folder_row()
        folders_layout.addWidget(LabeledField(ar.CLOSING_BACKUP_SECONDARY_LABEL, secondary_row, width=0))
        self._same_drive_label = QLabel("")
        self._same_drive_label.setProperty("role", "error")
        folders_layout.addWidget(self._same_drive_label)
        outer.addWidget(folders_card)

        status_card, status_layout = self._card(ar.CLOSING_STATUS_TITLE, "")
        self._status_label = QLabel("")
        self._status_label.setWordWrap(True)
        status_layout.addWidget(self._status_label)
        actions_row = QHBoxLayout()
        actions_row.setSpacing(tokens.SPACE_3)
        self._backup_now_button = QPushButton(ar.CLOSING_BACKUP_NOW_BUTTON)
        self._backup_now_button.clicked.connect(self._on_backup_now)
        actions_row.addWidget(self._backup_now_button)
        self._close_today_button = QPushButton(ar.CLOSING_CLOSE_TODAY_BUTTON)
        self._close_today_button.setProperty("variant", "primary")
        self._close_today_button.clicked.connect(self._on_close_today)
        actions_row.addWidget(self._close_today_button)
        self._retry_secondary_button = QPushButton(ar.CLOSING_RETRY_SECONDARY_BUTTON)
        self._retry_secondary_button.clicked.connect(self._on_retry_secondary)
        actions_row.addWidget(self._retry_secondary_button)
        list_button = QPushButton(ar.CLOSING_LIST_BUTTON)
        list_button.clicked.connect(self._on_open_list)
        actions_row.addWidget(list_button)
        backups_list_button = QPushButton(ar.CLOSING_BACKUPS_LIST_BUTTON)
        backups_list_button.clicked.connect(self._on_open_backups_list)
        actions_row.addWidget(backups_list_button)
        actions_row.addStretch(1)
        status_layout.addLayout(actions_row)
        outer.addWidget(status_card)

        danger_card, danger_layout = self._card(ar.SENSITIVE_ZONE_TITLE, ar.CLOSING_RESTORE_CARD_DESC)
        restore_button = QPushButton(ar.CLOSING_RESTORE_BUTTON)
        restore_button.setProperty("danger", "true")
        restore_button.clicked.connect(self._on_restore)
        restore_row = QHBoxLayout()
        restore_row.addWidget(restore_button)
        restore_row.addStretch(1)
        danger_layout.addLayout(restore_row)
        outer.addWidget(danger_card)
        outer.addStretch(1)

        scroll_area.setWidget(content)
        page_layout.addWidget(scroll_area, 1)

        self._error_label = QLabel("")
        self._error_label.setProperty("role", "error")
        self._error_label.setWordWrap(True)
        page_layout.addWidget(self._error_label)

        bar = QHBoxLayout()
        bar.setSpacing(tokens.SPACE_3)
        self._save_button = QPushButton(ar.GENERIC_SAVE)
        self._save_button.setProperty("variant", "primary")
        self._save_button.clicked.connect(self._on_save)
        bar.addWidget(self._save_button)
        self._revert_button = QPushButton(ar.SETTINGS_REVERT_BUTTON)
        self._revert_button.clicked.connect(self.reload)
        bar.addWidget(self._revert_button)
        bar.addStretch(1)
        page_layout.addLayout(bar)
        self._connect_dirty_tracking()

    def _connect_dirty_tracking(self) -> None:
        for spin in (
            self._keep_count_input, self._monthly_keep_count_input, self._warning_days_input, self._auto_hours_input,
        ):
            spin.valueChanged.connect(self._mark_dirty)
        for box in (self._enable_checkbox, self._backup_on_exit_checkbox):
            box.toggled.connect(self._mark_dirty)
        for edit in (self._whatsapp_number_input, self._primary_input, self._secondary_input):
            edit.textChanged.connect(self._mark_dirty)
        self._whatsapp_method_input.currentIndexChanged.connect(self._mark_dirty)
        self._set_dirty(False)

    def _mark_dirty(self, *_args) -> None:
        if not self._loading:
            self._set_dirty(True)

    def _set_dirty(self, dirty: bool) -> None:
        self._save_button.setEnabled(dirty)
        self._revert_button.setEnabled(dirty)

    def _build_folder_row(self):
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        folder_input = QLineEdit()
        folder_input.textChanged.connect(self._update_same_drive_warning)
        browse_button = QPushButton("...")
        browse_button.setFixedWidth(64)
        browse_button.clicked.connect(lambda: self._browse_folder(folder_input))
        test_button = QPushButton(ar.CLOSING_TEST_FOLDER_BUTTON)
        test_button.clicked.connect(lambda: self._on_test_folder(folder_input))
        row_layout.addWidget(folder_input)
        row_layout.addWidget(browse_button)
        row_layout.addWidget(test_button)
        return folder_input, row_widget

    def _browse_folder(self, target_input: QLineEdit) -> None:
        chosen = QFileDialog.getExistingDirectory(self, ar.CLOSING_BACKUP_PRIMARY_LABEL, target_input.text())
        if chosen:
            target_input.setText(chosen)

    def _on_test_folder(self, target_input: QLineEdit) -> None:
        text = target_input.text().strip()
        if not text:
            return
        ok = backup_service.test_folder_writable(Path(text))
        QMessageBox.information(
            self, ar.CLOSING_TEST_FOLDER_BUTTON, ar.CLOSING_TEST_FOLDER_SUCCESS if ok else ar.CLOSING_TEST_FOLDER_FAILED
        )

    def _update_whatsapp_hint(self) -> None:
        hint = whatsapp.egypt_local_hint(self._whatsapp_number_input.text())
        self._whatsapp_hint_label.setText(hint or "")

    def _update_same_drive_warning(self) -> None:
        primary = self._primary_input.text().strip()
        secondary = self._secondary_input.text().strip()
        if primary and secondary and backup_service.same_drive(Path(primary), Path(secondary)):
            self._same_drive_label.setText(ar.CLOSING_SAME_DRIVE_WARNING)
        else:
            self._same_drive_label.setText("")

    # --- load / save settings -----------------------------------------

    def reload(self) -> None:
        self._loading = True
        try:
            self._reload_values()
        finally:
            self._loading = False
        self._set_dirty(False)

    def _reload_values(self) -> None:
        values = settings_repo.get_all(self._conn)
        self._enable_checkbox.setChecked(values["closing_enabled"] == "1")
        self._keep_count_input.setValue(int(values["backup_keep_count"]))
        self._monthly_keep_count_input.setValue(int(values.get("backup_monthly_keep_count") or "12"))
        self._warning_days_input.setValue(int(values.get("backup_warning_days") or "2"))
        self._auto_hours_input.setValue(int(values.get("backup_auto_hours") or "0"))
        self._backup_on_exit_checkbox.setChecked((values.get("backup_on_exit_enabled") or "1") == "1")
        self._whatsapp_number_input.setText(values["whatsapp_number"])
        index = self._whatsapp_method_input.findData(values["whatsapp_method"])
        if index >= 0:
            self._whatsapp_method_input.setCurrentIndex(index)
        self._primary_input.setText(values["backup_folder_primary"])
        self._secondary_input.setText(values["backup_folder_secondary"])
        self._error_label.setText("")
        self._refresh_status()

    def _refresh_status(self, leading_message: Optional[str] = None) -> None:
        last_primary = backup_log_repo.last_verified_backup(self._conn, "primary")
        last_secondary = backup_log_repo.last_verified_backup(self._conn, "secondary")
        last_closure = day_closures_repo.get_last_closure(self._conn)
        lines = [
            ar.CLOSING_LAST_BACKUP_PRIMARY.format(text=self._format_backup_row(last_primary)),
            ar.CLOSING_LAST_BACKUP_SECONDARY.format(text=self._format_backup_row(last_secondary)),
            ar.CLOSING_LAST_CLOSURE.format(text=last_closure["business_date"] if last_closure is not None else ar.CLOSING_NO_BACKUP_YET),
        ]
        if leading_message:
            lines.insert(0, leading_message)
        self._status_label.setText("\n".join(lines))

    @staticmethod
    def _format_backup_row(row: Optional[sqlite3.Row]) -> str:
        if row is None:
            return ar.CLOSING_NO_BACKUP_YET
        cairo_time = to_cairo(parse_utc_iso(row["at_utc"])).strftime("%Y-%m-%d %H:%M")
        size_kb = (row["size_bytes"] or 0) // 1024
        return "{0} ({1} ك.ب)".format(cairo_time, size_kb)

    def _on_save(self) -> None:
        number = self._whatsapp_number_input.text().strip()
        if number:
            is_valid, error = whatsapp.validate_number(number)
            if not is_valid:
                self._error_label.setText(error)
                return

        before = settings_repo.get_all(self._conn)
        settings_repo.set_value(self._conn, "closing_enabled", "1" if self._enable_checkbox.isChecked() else "0")
        settings_repo.set_value(self._conn, "backup_keep_count", str(self._keep_count_input.value()))
        settings_repo.set_value(self._conn, "backup_monthly_keep_count", str(self._monthly_keep_count_input.value()))
        settings_repo.set_value(self._conn, "backup_warning_days", str(self._warning_days_input.value()))
        settings_repo.set_value(self._conn, "backup_auto_hours", str(self._auto_hours_input.value()))
        settings_repo.set_value(self._conn, "backup_on_exit_enabled", "1" if self._backup_on_exit_checkbox.isChecked() else "0")
        settings_repo.set_value(self._conn, "whatsapp_number", number)
        settings_repo.set_value(self._conn, "whatsapp_method", self._whatsapp_method_input.currentData())
        settings_repo.set_value(self._conn, "backup_folder_primary", self._primary_input.text().strip())
        settings_repo.set_value(self._conn, "backup_folder_secondary", self._secondary_input.text().strip())
        after = settings_repo.get_all(self._conn)
        changed = {key: {"before": before.get(key), "after": value} for key, value in after.items() if before.get(key) != value}
        if changed:
            audit_service.log(
                self._conn, "settings_changed", user=self._user, entity_type="settings",
                summary_ar="تغيير إعدادات النسخ الاحتياطي والإقفال: {0}".format(", ".join(changed.keys())),
                details=changed,
            )
        self._error_label.setText("")
        self._set_dirty(False)

    # --- actions (all via ClosingWorker) --------------------------------

    def _primary_dir(self) -> Optional[Path]:
        text = self._primary_input.text().strip()
        return Path(text) if text else None

    def _secondary_dir(self) -> Optional[Path]:
        text = self._secondary_input.text().strip()
        return Path(text) if text else None

    def _cafe_name(self) -> str:
        return settings_repo.get(self._conn, "cafe_name", "") or "ديربي"

    def _set_buttons_enabled(self, enabled: bool) -> None:
        self._backup_now_button.setEnabled(enabled)
        self._close_today_button.setEnabled(enabled)
        self._retry_secondary_button.setEnabled(enabled)

    def _run_worker(self, work_fn, on_done) -> None:
        self._set_buttons_enabled(False)
        self._error_label.setText("")
        self._status_label.setText(ar.CLOSING_WORKING)
        worker = ClosingWorker(self._db_path, work_fn)
        worker.finished_ok.connect(lambda result: self._on_worker_ok(result, on_done))
        worker.finished_error.connect(self._on_worker_error)
        self._worker = worker
        worker.start()

    def _on_worker_ok(self, result, on_done) -> None:
        self._set_buttons_enabled(True)
        on_done(result)

    def _on_worker_error(self, message: str) -> None:
        self._set_buttons_enabled(True)
        self._error_label.setText(message)
        self._refresh_status()

    def _on_backup_now(self) -> None:
        primary_dir, secondary_dir = self._primary_dir(), self._secondary_dir()

        def work(conn):
            return closing_service.run_manual_backup(conn, self._db_path, utc_now(), primary_dir, secondary_dir)

        self._run_worker(work, self._on_backup_done)

    def _on_backup_done(self, result) -> None:
        primary, secondary = result
        message = ar.CLOSING_BACKUP_SUCCESS if primary.status == "ok" else ar.CLOSING_BACKUP_FAILED.format(error=primary.error or "")
        self._refresh_status(leading_message=message)
        audit_service.log(
            self._conn, "backup_now", user=self._user, entity_type="backup",
            summary_ar="نسخة احتياطية يدوية: {0}".format("نجحت" if primary.status == "ok" else "فشلت"),
            details={"primary_status": primary.status, "secondary_status": secondary.status},
            severity=audit_service.SEVERITY_INFO if primary.status == "ok" else audit_service.SEVERITY_WARNING,
        )

    def _on_close_today(self) -> None:
        primary_dir, secondary_dir = self._primary_dir(), self._secondary_dir()
        cafe_name = self._cafe_name()
        keep_count = self._keep_count_input.value()

        def work(conn):
            _closure, already_existed = closing_service.close_today_manually(
                conn, self._db_path, utc_now(), cafe_name, primary_dir, secondary_dir, keep_count
            )
            return already_existed

        self._run_worker(work, self._on_close_today_done)

    def _on_close_today_done(self, already_existed: bool) -> None:
        message = ar.CLOSING_MANUAL_CLOSURE_ALREADY_DONE if already_existed else ar.CLOSING_MANUAL_CLOSURE_SUCCESS
        self._refresh_status(leading_message=message)
        self.closed_today.emit()

    def _on_retry_secondary(self) -> None:
        secondary_dir = self._secondary_dir()
        if secondary_dir is None:
            return
        keep_count = self._keep_count_input.value()

        def work(conn):
            return closing_service.retry_secondary_backup(conn, self._db_path, secondary_dir, keep_count)

        self._run_worker(work, self._on_retry_secondary_done)

    def _on_retry_secondary_done(self, outcome) -> None:
        message = ar.CLOSING_BACKUP_SUCCESS if outcome.status == "ok" else ar.CLOSING_BACKUP_FAILED.format(error=outcome.error or "")
        self._refresh_status(leading_message=message)
        audit_service.log(
            self._conn, "backup_retry_secondary", user=self._user, entity_type="backup",
            summary_ar="إعادة محاولة النسخة الخارجية: {0}".format("نجحت" if outcome.status == "ok" else "فشلت"),
            details={"status": outcome.status, "error": outcome.error},
            severity=audit_service.SEVERITY_INFO if outcome.status == "ok" else audit_service.SEVERITY_WARNING,
        )

    def _on_restore(self) -> None:
        dialog = RestoreDialog(self._conn, self._user, self._primary_dir(), parent=self)
        if dialog.exec_() == dialog.Accepted:
            QMessageBox.information(self, ar.RESTORE_TITLE, ar.RESTORE_SUCCESS_RESTART)
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def _on_open_list(self) -> None:
        dialog = ClosuresListDialog(self._conn, self._user, self._db_path, parent=self)
        dialog.exec_()
        self._refresh_status()

    def _on_open_backups_list(self) -> None:
        dialog = BackupsListDialog(self._conn, self._user, parent=self)
        dialog.exec_()
