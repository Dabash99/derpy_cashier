"""QApplication setup and top-level window routing.

Flow: apply any staged restore (before the database is even opened) ->
set HiDPI + RTL + bundled font -> single-instance check -> open DB and
run migrations -> show setup screen (first run) or login screen -> after
login, show the main window; locking/logout returns to login. A 30s
scheduler and an exit-time backup safety net run independently of login.
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path

from PySide2.QtCore import QEventLoop, QSize, Qt, QTimer
from PySide2.QtGui import QFont, QIcon
from PySide2.QtWidgets import QApplication, QDialog, QLabel, QMessageBox, QStackedWidget, QVBoxLayout

from derby.core.db import audit_repo, backup_log_repo, settings_repo, users_repo
from derby.core.db import migrations as migrations_module
from derby.core.db.connection import connect
from derby.core.db.migrations import run_pending_migrations
from derby.core.events import bus
from derby.core.i18n import ar
from derby.core.theme import dialog_style, icons
from derby.core.theme.fonts import CAIRO_FAMILY, load_bundled_fonts
from derby.core.theme.scale import size_dialog
from derby.core.theme.stylesheet import build_stylesheet
from derby.core.utils import error_log, platform_info
from derby.core.utils.paths import app_data_dir, database_path, default_backup_dir
from derby.core.utils.single_instance import SingleInstanceGuard
from derby.core.utils.startup_cache import clear_cache_once_after_1_0_0_upgrade
from derby.core.utils.time_utils import parse_utc_iso, utc_now
from derby.features.auth.login_screen import LoginScreen
from derby.features.auth.setup_screen import SetupScreen
from derby.features.closing import backup_service, closing_service, restore_service
from derby.features.closing.closing_worker import ClosingWorker
from derby.features.closing.restore_service import MARKER_FILE_NAME
from derby.features.expenses import expenses_service
from derby.features.expenses.recurring_due_dialog import RecurringDueDialog
from derby.features.playstation import pricing as ps_pricing
from derby.features.playstation import ps_alarm_catalog, ps_alarm_sound
from derby.features.playstation.ps_service import (
    list_running_prepaid_states,
    mark_prepaid_prewarned,
    run_startup_consistency_check,
)
from derby.features.pos.orders_service import auto_cancel_empty_open_orders
from derby.features.shell.idle_filter import IdleTimer
from derby.features.shell.main_window import MainWindow

SCHEDULER_INTERVAL_MS = 30_000
EXIT_BACKUP_TIMEOUT_MS = 15_000
# PlayStation prepaid alarm: a 1-second scheduler, but only while at
# least one prepaid timer is actually running (see _refresh_prepaid_cache)
# -- it never queries the database on a plain per-second tick, only pure
# arithmetic against a cache refreshed on bus.changed/startup.
PREPAID_SCHEDULER_INTERVAL_MS = 1_000


class AppController:
    """Owns the long-lived windows and switches between them."""

    def __init__(self, app: QApplication, conn, db_path: Path) -> None:
        self._app = app
        self._conn = conn
        self._db_path = db_path
        self._main_window = None
        self._closing_worker = None

        self._idle_timer = IdleTimer()
        app.installEventFilter(self._idle_timer)

        self._auth_stack = QStackedWidget()
        self._auth_stack.setWindowTitle(ar.APP_TITLE)
        size_dialog(self._auth_stack, 0.3, 0.85, QSize(380, 560))

        self._login_screen = LoginScreen(conn)
        self._login_screen.login_succeeded.connect(self._on_login_succeeded)

        if users_repo.has_any_users(conn):
            self._auth_stack.addWidget(self._login_screen)
        else:
            setup_screen = SetupScreen(conn)
            setup_screen.setup_completed.connect(self._on_setup_completed)
            self._auth_stack.addWidget(setup_screen)
            self._auth_stack.addWidget(self._login_screen)
            self._auth_stack.setCurrentWidget(setup_screen)

        self._auth_stack.show()

        self._scheduler_timer = QTimer(app)
        self._scheduler_timer.timeout.connect(self._on_scheduler_tick)
        self._scheduler_timer.start(SCHEDULER_INTERVAL_MS)
        app.aboutToQuit.connect(self._on_about_to_quit)
        app.aboutToQuit.connect(ps_alarm_sound.stop)

        self._run_closing(trigger="catchup")

        # --- PlayStation prepaid alarm (Part D) -----------------------------
        self._prepaid_cache = []
        self._prepaid_prewarned_ids = set()
        self._prepaid_timer = QTimer(app)
        self._prepaid_timer.setInterval(PREPAID_SCHEDULER_INTERVAL_MS)
        self._prepaid_timer.timeout.connect(self._on_prepaid_tick)
        bus.changed.connect(self._refresh_prepaid_cache)
        self._refresh_prepaid_cache()

    def _on_setup_completed(self) -> None:
        self._auth_stack.setCurrentWidget(self._login_screen)

    def _on_login_succeeded(self, user) -> None:
        self._main_window = MainWindow(self._conn, user, self._idle_timer, self._db_path)
        self._main_window.lock_requested.connect(self._on_lock_requested)
        self._auth_stack.hide()
        self._main_window.apply_window_mode()
        self._update_prepaid_banner()

        if user["role"] == users_repo.ROLE_OWNER:
            today = expenses_service.today_business_date(self._conn)
            if expenses_service.due_templates_for_month(self._conn, today):
                RecurringDueDialog(self._conn, user, today, parent=self._main_window).exec_()

    def _on_lock_requested(self) -> None:
        if self._main_window is not None:
            self._main_window.hide()
            self._main_window.deleteLater()
            self._main_window = None
        self._auth_stack.show()

    # --- closing scheduler ---------------------------------------------

    def _closing_settings(self):
        values = settings_repo.get_all(self._conn)
        enabled = values["closing_enabled"] == "1"
        primary_text = values["backup_folder_primary"].strip()
        secondary_text = values["backup_folder_secondary"].strip()
        primary_dir = Path(primary_text) if primary_text else None
        secondary_dir = Path(secondary_text) if secondary_text else None
        keep_count = int(values["backup_keep_count"] or "30")
        cafe_name = values["cafe_name"] or "ديربي"
        return enabled, primary_dir, secondary_dir, keep_count, cafe_name

    def _on_scheduler_tick(self) -> None:
        self._run_closing(trigger="auto")
        self._maybe_run_auto_hours_backup()

    def _maybe_run_auto_hours_backup(self) -> None:
        """Part B: an owner-set "نسخة إضافية كل N ساعات" (settings.
        backup_auto_hours, 0 = disabled) -- an extra manual-style backup
        between daily closings, for a cafe open long hours where waiting
        for the next day's close would risk losing too much. Silent (no
        dialog): it either succeeds quietly or is retried on the next
        30s tick, same as the daily-closing scheduler right above it."""
        if self._closing_worker is not None and self._closing_worker.isRunning():
            return
        values = settings_repo.get_all(self._conn)
        auto_hours = int(values.get("backup_auto_hours") or "0")
        if auto_hours <= 0:
            return
        primary_text = values["backup_folder_primary"].strip()
        if not primary_text:
            return
        last = backup_log_repo.last_verified_backup(self._conn, "primary")
        if last is not None and (utc_now() - parse_utc_iso(last["at_utc"])) < timedelta(hours=auto_hours):
            return
        primary_dir = Path(primary_text)
        secondary_text = values["backup_folder_secondary"].strip()
        secondary_dir = Path(secondary_text) if secondary_text else None

        def work(worker_conn):
            return closing_service.run_manual_backup(worker_conn, self._db_path, utc_now(), primary_dir, secondary_dir)

        self._closing_worker = ClosingWorker(self._db_path, work)
        self._closing_worker.start()

    def _run_closing(self, trigger: str) -> None:
        if self._closing_worker is not None and self._closing_worker.isRunning():
            return  # a previous run is still in flight -- skip this tick
        enabled, primary_dir, secondary_dir, keep_count, cafe_name = self._closing_settings()
        if not enabled:
            return

        def work(worker_conn):
            return closing_service.run_due_closures(
                worker_conn, self._db_path, utc_now(), trigger, cafe_name, primary_dir, secondary_dir, keep_count
            )

        self._closing_worker = ClosingWorker(self._db_path, work)
        self._closing_worker.finished_ok.connect(self._on_closing_done)
        self._closing_worker.start()

    def _on_closing_done(self, _closures) -> None:
        if self._main_window is not None:
            main_window = self._main_window
            if getattr(main_window, "_closing_banner", None) is not None:
                main_window._closing_banner.reload()

    # --- PlayStation prepaid alarm (Part D) -----------------------------
    #
    # Performance (spec item 8): list_running_prepaid_states() -- the only
    # DB query here -- runs only on startup and whenever bus.changed
    # fires (an order/session/prepaid write just committed), never on a
    # plain per-second tick. The 1-second timer itself only runs while
    # the cache is non-empty, and every tick does pure arithmetic
    # (pricing.remaining_and_overtime_seconds) against that cache, with
    # one tiny DB WRITE only the first time a given timer crosses its
    # pre-warning threshold (mark_prepaid_prewarned), never per tick.

    def _refresh_prepaid_cache(self) -> None:
        now = utc_now()
        self._prepaid_cache = list_running_prepaid_states(self._conn, now)
        self._prepaid_prewarned_ids = {
            entry["timer"]["id"] for entry in self._prepaid_cache if entry["timer"]["prewarned_at_utc"] is not None
        }
        # Cached here (not re-read every tick below) so a running tick is
        # pure arithmetic with zero DB access -- a setting change takes
        # effect from the next refresh (any PS write, or app restart),
        # which is an acceptable trade-off for "no query per tick".
        values = settings_repo.get_all(self._conn)
        self._prepaid_sound_enabled = values.get("ps_alarm_sound_enabled", "1") == "1"
        self._prepaid_prewarn_minutes = int(values.get("ps_prewarn_minutes") or "5")
        self._prepaid_repeat_seconds = max(1, int(values.get("ps_alarm_repeat_seconds") or "10"))
        self._prepaid_alarm_volume = int(values.get("ps_alarm_volume") or "100")
        sound_key = values.get("ps_alarm_sound") or ps_alarm_catalog.default_sound_key()
        self._prepaid_alarm_sound_path = ps_alarm_catalog.resolve_sound_path(sound_key)
        if self._prepaid_cache and not self._prepaid_timer.isActive():
            self._prepaid_timer.start()
        elif not self._prepaid_cache and self._prepaid_timer.isActive():
            self._prepaid_timer.stop()
        self._update_prepaid_banner()

    def _on_prepaid_tick(self) -> None:
        now = utc_now()
        sound_enabled = self._prepaid_sound_enabled
        prewarn_minutes = self._prepaid_prewarn_minutes
        repeat_seconds = self._prepaid_repeat_seconds

        for entry in self._prepaid_cache:
            timer_id = entry["timer"]["id"]
            remaining_seconds, overtime_seconds = ps_pricing.remaining_and_overtime_seconds(
                entry["started_at"], entry["planned_minutes"], now
            )
            if remaining_seconds > 0:
                if (
                    timer_id not in self._prepaid_prewarned_ids
                    and prewarn_minutes > 0
                    and remaining_seconds <= prewarn_minutes * 60
                ):
                    self._prepaid_prewarned_ids.add(timer_id)
                    if sound_enabled:
                        ps_alarm_sound.play_prewarn()
                    mark_prepaid_prewarned(self._conn, timer_id, now)
            elif not entry["is_acknowledged"] and sound_enabled and overtime_seconds % repeat_seconds == 0:
                ps_alarm_sound.play_alarm(self._prepaid_alarm_sound_path, self._prepaid_alarm_volume)

        self._update_prepaid_banner()

    def _update_prepaid_banner(self) -> None:
        if self._main_window is None:
            return
        banner = getattr(self._main_window, "_prepaid_alarm_banner", None)
        if banner is None:
            return
        now = utc_now()
        alarming = []
        for entry in self._prepaid_cache:
            if entry["is_acknowledged"]:
                continue
            remaining_seconds, _overtime = ps_pricing.remaining_and_overtime_seconds(
                entry["started_at"], entry["planned_minutes"], now
            )
            if remaining_seconds <= 0:
                alarming.append({"device_id": entry["device_id"], "device_name": entry["device_name"]})
        banner.set_alarming_devices(alarming)

    # --- exit-time backup safety net ------------------------------------

    def _on_about_to_quit(self) -> None:
        if (app_data_dir() / MARKER_FILE_NAME).exists():
            return  # a restore is staged -- the current database is about to be replaced anyway
        if not closing_service.exit_backup_is_due(self._conn, utc_now()):
            return
        enabled, primary_dir, secondary_dir, keep_count, _cafe_name = self._closing_settings()
        backup_on_exit_enabled = settings_repo.get(self._conn, "backup_on_exit_enabled", "1") == "1"
        if not enabled or not backup_on_exit_enabled or primary_dir is None:
            return

        progress_dialog = QDialog()
        progress_dialog.setWindowTitle(ar.APP_TITLE)
        layout = QVBoxLayout(progress_dialog)
        layout.addWidget(QLabel(ar.CLOSING_EXIT_BACKUP_IN_PROGRESS))
        progress_dialog.show()

        def work(worker_conn):
            return closing_service.run_exit_backup(worker_conn, self._db_path, utc_now(), primary_dir, secondary_dir, keep_count)

        worker = ClosingWorker(self._db_path, work)
        loop = QEventLoop()
        worker.finished_ok.connect(lambda _r: loop.quit())
        worker.finished_error.connect(lambda _e: loop.quit())
        timeout_timer = QTimer()
        timeout_timer.setSingleShot(True)
        timeout_timer.timeout.connect(loop.quit)
        worker.start()
        timeout_timer.start(EXIT_BACKUP_TIMEOUT_MS)
        loop.exec_()
        progress_dialog.close()


def migrate_with_pre_backup(conn, db_path: Path):
    """Phase 8 safety net: before migrating an EXISTING database (PRAGMA
    user_version already > 0 and below the current schema version -- a
    brand-new db at version 0 needs no backup, there is nothing to lose),
    take a verified backup first. Returns None on success (migrated, or
    no migration was needed); returns an Arabic error message, WITHOUT
    having run the migration, if the backup could not be taken/verified.
    No Qt here, so this is directly unit-testable.
    """
    current_version = conn.execute("PRAGMA user_version").fetchone()[0]
    needs_migration = 0 < current_version < len(migrations_module.MIGRATIONS)
    backup_path = None
    if needs_migration:
        backup_dir = Path(settings_repo.get(conn, "backup_folder_primary") or default_backup_dir())
        try:
            backup_path = backup_service.verified_pre_migration_backup(conn, db_path, backup_dir, utc_now())
        except Exception as exc:
            return ar.PRE_MIGRATION_BACKUP_FAILED_MESSAGE.format(error=str(exc))
    try:
        run_pending_migrations(conn)
    except Exception as exc:
        if backup_path is None:
            raise  # a brand-new (version 0) db has no data to lose -- a bug here is not a data-safety issue
        return ar.MIGRATION_FAILED_MESSAGE.format(error=str(exc), backup_path=str(backup_path))
    return None


def main() -> int:
    error_log.install_exception_hook()
    try:
        if clear_cache_once_after_1_0_0_upgrade():
            print("تم حذف الملفات المؤقتة القديمة بعد الترقية (مرة واحدة فقط).")
    except Exception:
        pass  # a failed cache clear must never block startup

    # Must run before any window is created, or Windows keeps grouping
    # this process's taskbar entry/icon under python.exe's own identity.
    platform_info.set_windows_app_user_model_id("Derby.Cafe.POS")

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    app.setApplicationName("Derby")
    app.setApplicationDisplayName(ar.APP_TITLE)
    app.setOrganizationName("Derby")

    load_bundled_fonts()
    app.setFont(QFont(CAIRO_FAMILY, 10))
    app.setStyleSheet(build_stylesheet())
    app._dialog_spacing_filter = dialog_style.install(app)
    icon_pixmap = icons.icon_mark_pixmap("mono-black", 256)
    if not icon_pixmap.isNull():
        app.setWindowIcon(QIcon(icon_pixmap))

    guard = SingleInstanceGuard()
    if not guard.try_acquire():
        QMessageBox.warning(None, ar.ALREADY_RUNNING_TITLE, ar.ALREADY_RUNNING_MESSAGE)
        return 1

    restore_result = restore_service.apply_pending_restore(app_data_dir())

    db_path = database_path()
    conn = connect(db_path)
    migration_error = migrate_with_pre_backup(conn, db_path)
    if migration_error is not None:
        QMessageBox.critical(None, ar.PRE_MIGRATION_BACKUP_FAILED_TITLE, migration_error)
        return 1
    settings_repo.ensure_defaults(conn)
    run_startup_consistency_check(conn)  # repairs any PlayStation session stopped mid-crash; logs each repair
    auto_cancel_empty_open_orders(conn)  # cancels any order left open with no items from a previous session
    closing_service.ensure_first_run_date(conn, utc_now())

    if restore_result is not None:
        action = "db_restored" if restore_result["status"] == "ok" else "db_restore_failed"
        audit_repo.log(conn, action, details="backup_path={0}".format(restore_result["backup_path"]))

    controller = AppController(app, conn, db_path)
    app.derby_controller = controller  # keep a strong reference alive for the app's lifetime

    return app.exec_()
