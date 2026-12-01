# 14. Error Handling and Edge Cases

## Table of Contents
- [14.1 Global crash handling](#141-global-crash-handling)
- [14.2 Two app instances at once](#142-two-app-instances-at-once)
- [14.3 Database corruption at launch](#143-database-corruption-at-launch)
- [14.4 Migration failures / power loss during an upgrade](#144-migration-failures--power-loss-during-an-upgrade)
- [14.5 A restore that fails to apply](#145-a-restore-that-fails-to-apply)
- [14.6 Leftover open orders from a previous session](#146-leftover-open-orders-from-a-previous-session)
- [14.7 A PlayStation session mid-crash](#147-a-playstation-session-mid-crash)
- [14.8 Login lockout](#148-login-lockout)
- [14.9 Closing/backup worker failures](#149-closingbackup-worker-failures)
- [14.10 Update-check network failures](#1410-update-check-network-failures)
- [14.11 Unconfirmed](#1411-unconfirmed)

This section documents what the code actually does in abnormal situations — not what a "robust app" should do. Each item traces the real code path. For the normal/happy paths of these same features, see the other numbered files (closing/backup in `09-closing-backup-reports.md`, PlayStation in `04-playstation.md`, auth in `02-users-permissions.md`, network in `11-network-updates.md`).

## 14.1 Global crash handling

`derby/app.py:main` installs a global exception hook as the very first statement: `error_log.install_exception_hook()` (`derby/core/utils/error_log.py:install_exception_hook`). This replaces `sys.excepthook`, so **any uncaught exception anywhere in the app**, at any point after this line — including during startup, inside a Qt slot, or inside the Qt event loop — is routed through `error_log._hook`:

1. `log_exception` (`error_log.py:log_exception`) formats the traceback with plain `traceback.format_exception()` (file/line/function/message only — explicitly never local variable values, so a PIN held in a local variable at the moment of a crash can never leak into the log) and writes it to a rotating log file at `%APPDATA%\Derby\logs\derby.log` (1 MB × 3 backups, `error_log.py:MAX_BYTES`/`BACKUP_COUNT`).
2. If a `QApplication` instance already exists, `_show_dialog` (`error_log.py:_show_dialog`) shows a modal `QMessageBox` with an Arabic "unexpected error" message naming the log file path, plus a button to copy the full traceback to the clipboard. If no `QApplication` exists yet (a crash before `QApplication(sys.argv)` in `main()`), this step is skipped — log-only.
3. The hook finally calls `sys.__excepthook__(...)`, Python's own default handler, which prints the traceback to stderr.

Both the logging call and the dialog call are individually wrapped in `try/except Exception: pass` (`error_log.py:log_exception`, `install_exception_hook`) — a failure to log or to show the dialog can never itself crash the crash handler.

**Consequence for a crash raised before the Qt event loop starts** (e.g. inside `connect()`, `migrate_with_pre_backup`, or any other `main()` statement before `app.exec_()`): the dialog is shown (if `QApplication` already exists) or the error is log-only, and then the process still terminates — `sys.excepthook` changes how the exception is reported, not whether it is fatal. There is no retry or fallback mode for a pre-event-loop crash.

## 14.2 Two app instances at once

`SingleInstanceGuard` (`derby/core/utils/single_instance.py`) uses Qt's `QLockFile` (not a bare file-exists check) specifically because `QLockFile` auto-detects and clears a **stale** lock left behind by a process that crashed without releasing it (`_STALE_LOCK_TIME_MS = 30_000`). `main()` calls `guard.try_acquire()` (100 ms timeout) right after building the `QApplication`; if it fails (another live instance really does hold the lock), a `QMessageBox.warning` with `ar.ALREADY_RUNNING_TITLE`/`MESSAGE` is shown and `main()` returns `1` immediately — no database is opened, no window is shown.

## 14.3 Database corruption at launch

`derby/core/db/connection.py:connect` is a thin `sqlite3.connect()` wrapper; it does not run `PRAGMA integrity_check` and has no corruption handling of its own. If the `.db` file is corrupted, the failure surfaces as a normal `sqlite3.Error` on the first statement the app executes against it (e.g. inside `migrate_with_pre_backup`, `settings_repo.ensure_defaults`, or the first repository call) — which is an **uncaught exception**, so it is caught by the global hook described in §14.1: logged, shown in a dialog if `QApplication` already exists (it does, since `connect()` runs after `QApplication(sys.argv)` in `main()`), and then the process exits. There is no automatic "restore from last backup" offered at this point — the user has to go through Settings → Closing/Backup → Restore manually after relaunching (see `09-closing-backup-reports.md`).

The **restore path**, by contrast, does validate integrity explicitly before ever touching the live database — see §14.5.

## 14.4 Migration failures / power loss during an upgrade

`derby/app.py:migrate_with_pre_backup` is the real safety net for schema upgrades, and is explicitly documented in its own docstring as "Phase 8 safety net". Before running `run_pending_migrations` on an **existing** database whose `PRAGMA user_version` is `> 0` and below the current code's migration count (a brand-new database at version 0 skips this — there is nothing to lose), it takes and verifies a backup first via `backup_service.verified_pre_migration_backup`. If that backup cannot be taken or verified, `migrate_with_pre_backup` returns an Arabic error message **without running the migration at all**, and `main()` shows `QMessageBox.critical` with `ar.PRE_MIGRATION_BACKUP_FAILED_TITLE` and returns `1` — the app refuses to upgrade the schema until a safe backup exists, rather than risk an unrecoverable partial migration.

If power is lost or the process is killed **during** `run_pending_migrations` itself (after the pre-migration backup succeeded), the pre-migration backup is the recovery path: the user can restore it via the Restore flow (§14.5) on the next successful launch. `run_pending_migrations` (`migrations.py:1090-1103`) runs **one transaction per migration**, each wrapped in its own `BEGIN`/commit with `PRAGMA user_version` bumped inside that same transaction — so a failure partway through migration N leaves migration N-1's changes committed and N rolled back, not an all-or-nothing rollback across the whole pending batch.

## 14.5 A restore that fails to apply

`derby/features/closing/restore_service.py` validates a chosen backup file **before** committing to the swap, in two places:

- `stage_restore` calls `validate_backup_file` (`restore_service.py:validate_backup_file`) at the moment the owner picks a backup to restore — it opens the file read-only (`sqlite3.connect("file:...?mode=ro", uri=True)`), runs `PRAGMA integrity_check` (must return `"ok"`), checks `PRAGMA user_version` is not newer than this build's own `len(MIGRATIONS)`, and checks that `EXPECTED_TABLES` (`users`, `settings`, `audit_log`, `categories`, `products`, `orders`, `order_items`, `expenses`, `day_closures`, `backup_log`) are all present. Any failure raises `RestoreValidationError` with one of `ar.RESTORE_ERROR_CORRUPTED` / `ar.RESTORE_ERROR_NEWER_SCHEMA`, surfaced in the Restore dialog — **the current database is never touched** if validation fails here.
- If validation passes, `stage_restore` first makes a timestamped safety copy of the **current** database into the primary backup folder (`derby-before-restore-<timestamp>.db`) before writing the `restore_pending.marker` file. The actual file swap does not happen yet.
- The swap itself happens at the **next app startup**, before the database connection is even opened: `apply_pending_restore` (`restore_service.py:apply_pending_restore`, called from `derby/app.py:main` as `restore_result = restore_service.apply_pending_restore(app_data_dir())`) re-validates the staged backup. **If re-validation fails this time** (e.g. the file was deleted or corrupted between staging and relaunch), the marker is deleted and a `{"status": "failed", ...}` result is returned — `main()` later audit-logs this as `db_restore_failed` once the (untouched, original) database connection is open — the original database is left exactly as it was; the restore simply did not happen.
- If re-validation succeeds, any stale `-wal`/`-shm` files next to the current `derby.db` are deleted first, then the chosen backup file is copied over `derby.db`, and the marker is deleted. This is logged as `db_restored` via `audit_repo.log` once the new connection is open.
- If the relaunch after staging a restore never happens, or the process is killed before `apply_pending_restore` runs, nothing is lost: the marker file is inert on its own, and the original `derby.db` is untouched until `apply_pending_restore` actually executes the copy.

## 14.6 Leftover open orders from a previous session

Because opening a table/takeaway no longer creates an `orders` row until the first item is added (lazy order creation), an order can be left "open" with zero items if every item in it was removed again, or if the app was closed mid-edit. `derby/features/pos/orders_service.py:auto_cancel_empty_open_orders` is called once at startup from `derby/app.py:main` (and again whenever the Cashier screen is left) and cancels every open order that has no `order_items` rows — **except** a PlayStation-device order whose device still has a `RUNNING` session (`ps_sessions_repo.get_running_session`), since that order legitimately has no items yet until the session is stopped. Each auto-cancellation is individually wrapped in `try/except Exception` so one bad row can't stop the sweep, and is audit-logged as `auto_cancel_empty`.

## 14.7 A PlayStation session mid-crash

See `04-playstation.md` for the full pricing/session model. The short version relevant to abnormal shutdowns: elapsed time for a running session is **never** an in-memory counter — it is always recomputed as `now − started_at_utc` read back from the database (`derby/features/playstation/ps_service.py`), so a session that is still `RUNNING` when the app closes or crashes simply continues to exist as a `RUNNING` row; on the next launch the PlayStation screen shows it as still running and, whenever it is eventually stopped, bills the real wall-clock elapsed time with no reset, freeze, or cutoff at the crash point.

The one startup repair that *does* run — `run_startup_consistency_check` (`derby/features/playstation/ps_service.py:run_startup_consistency_check`, called from `derby/app.py:main`) — handles a narrower case: a session that was already `STOPPED` (has a `stopped_at_utc`) but whose matching `order_items` row never got committed because the app crashed between stopping the session and committing the bill (`order_item_id IS NULL`). It repairs those and logs each repair; it does not touch sessions still `RUNNING`.

## 14.8 Login lockout

`derby/features/auth/lockout.py` stores failed-attempt state in the `settings` table, not in memory — restarting the app during a lockout does not reset it. `record_failed_attempt` increments `login_failed_attempts`; at `MAX_FAILED_ATTEMPTS = 5` it writes `login_locked_until_utc` (now + `LOCKOUT_MINUTES = 5`) and audit-logs `login_lockout`. `is_locked`/`get_lock_remaining` compare against the real clock (or an injected one in tests) each time, so the lockout expires correctly even across a restart in the middle of the 5 minutes.

## 14.9 Closing/backup worker failures

The daily-close/backup scheduler in `derby/app.py:AppController` runs on a background `ClosingWorker` thread, triggered every 30 seconds (`SCHEDULER_INTERVAL_MS`) by `_on_scheduler_tick`. `_run_closing` guards against overlapping runs (`if self._closing_worker is not None and self._closing_worker.isRunning(): return`), so a slow or stuck closing run is never started twice in parallel; the next 30-second tick simply retries later. The exit-time backup (`_on_about_to_quit`) additionally bounds itself with a hard 15-second timeout (`EXIT_BACKUP_TIMEOUT_MS`) via a `QEventLoop` + `QTimer.singleShot`-style timeout — if the backup worker hasn't finished in 15 seconds, the event loop is released anyway and the app is allowed to quit, rather than hang indefinitely on shutdown. If a restore is already staged (the marker file exists), the exit-backup is skipped entirely, since the current database is about to be replaced anyway.

## 14.10 Update-check network failures

Covered in full in `11-network-updates.md`: `update_check.py` wraps its single outbound request and distinguishes timeout/no-internet/malformed-response branches, all surfaced as Arabic UI states in the Settings → update-check panel rather than crashing.

## 14.11 Unconfirmed

- `ClosingWorker` (`closing_worker.py:16-34`) itself has **no internal retry logic** — it is a one-shot `QThread` that emits `finished_error` and stops. Retrying is the scheduler's job: `app.py`'s 30s `QTimer`-driven `_on_scheduler_tick` (wired at `app.py:80-82`) simply re-attempts `_run_closing`/`_maybe_run_auto_hours_backup` on the next tick, guarded by `if self._closing_worker.isRunning(): return` so a still-running worker is never double-started.
- Whether a corrupted-but-not-fully-unreadable database (passes `sqlite3.connect()` but fails a later query non-fatally) is ever detected proactively rather than only on the specific statement that fails was not traced across every repository.
- No explicit handling was found for the SQLite database file being on a removable/network drive that disconnects mid-session; this would surface as an ordinary `sqlite3.OperationalError`, caught only by the global hook in §14.1.
