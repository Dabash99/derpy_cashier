# Derby — Overview and Architecture

## Table of Contents

1. [What Derby is](#what-derby-is)
2. [Tech stack and current version](#tech-stack-and-current-version)
3. [Top-level layout](#top-level-layout)
4. [Entry point](#entry-point)
5. [Launch sequence, step by step](#launch-sequence-step-by-step)
6. [Launch sequence diagram](#launch-sequence-diagram)
7. [Unconfirmed](#unconfirmed)

## What Derby is

Derby is a Windows desktop point-of-sale application, built from scratch in
Python, for a single cafe ("Derby") in Menoufia, Egypt that also runs a
PlayStation corner. The UI is entirely Arabic and right-to-left, the app is
fully offline except for one manual "فحص التحديثات" (check for updates)
button and a user-initiated WhatsApp hand-off, and it must run unmodified on
both Windows 7 SP1 64-bit and Windows 10 64-bit from one codebase (see
`d:\derpy_cashier\CLAUDE.md`).

## Tech stack and current version

| Item | Value | Source |
|---|---|---|
| Current version | `1.2.0` | `derby/__init__.py:__version__` |
| Latest published release manifest | `1.2.0` | `release/version.json` |
| Language | Python 3.8.x, 64-bit only at the language level; shipped binary is 32-bit (see `docs/overview/en/15-build-distribution.md`) | CLAUDE.md constraint 3 |
| GUI toolkit | PySide2 5.15.2.1 — only `QtCore`/`QtGui`/`QtWidgets` in `derby/` | CLAUDE.md constraint 4 |
| Database | `sqlite3` (stdlib), file at `%APPDATA%\Derby\derby.db`, WAL mode, foreign keys on | CLAUDE.md "Database" section |
| Packaging | PyInstaller one-dir (`derby.spec`) + Inno Setup 6 (`installer/derby.iss`) | see `docs/overview/en/15-build-distribution.md` |

## Top-level layout

| Path | Purpose |
|---|---|
| `derby/__init__.py` | Single source of truth for `__version__` (`derby/__init__.py:1`). |
| `derby/__main__.py` | Process entry point (`python -m derby` / frozen `Derby.exe`); dispatches to `--selftest` or the normal GUI. |
| `derby/app.py` | `QApplication` setup, font loading, RTL, single-instance guard, DB open/migrate, `AppController` (auth → main window routing), the 30s scheduler, and the exit-time backup safety net. |
| `derby/core/db/` | `connection.py`, `migrations.py`, and one `*_repo.py` per table/feature — plain `sqlite3`, no ORM. |
| `derby/core/theme/` | `tokens.py` (spacing/radius/font/control-height scale), `stylesheet.py`, `fonts.py`, `icons.py`. |
| `derby/core/i18n/ar.py` | Every Arabic UI string. |
| `derby/core/utils/` | `money.py`, `time_utils.py`, `business_date.py`, `pin_hash.py`, `single_instance.py`, `paths.py`, `resource_path.py`, `platform_info.py`, `error_log.py`, `startup_cache.py`, `win_dll_search.py`. |
| `derby/core/updates/` | `update_check.py` (the one allowed networking surface besides WhatsApp), `version_logic.py` (pure parsing/comparison logic). |
| `derby/core/integrations/whatsapp.py` | The other allowed networking-adjacent file — builds `whatsapp://send?`/`https://wa.me/` URLs and hands off via `os.startfile`/`webbrowser.open`; never an HTTP request itself. |
| `derby/core/selftest.py` | `python -m derby --selftest` — end-to-end proof the build works, in a sandboxed temp environment. |
| `derby/core/events.py` | The central "data changed" debounced signal bus (`bus.notify()` / `bus.changed`). |
| `derby/features/` | One folder per feature: `auth/`, `settings/`, `shell/`, `menu/`, `pos/`, `tables/`, `playstation/`, `expenses/`, `reports/`, `closing/`, `supplies/`, `dashboard/`, `inventory/`, `customers/`, `shifts/`, `audit/`. |
| `assets/` | Bundled fonts (Cairo + Montserrat), logo source, generated brand PNGs, `derby.ico`. |
| `tools/` | Dev-time-only scripts: build, installer, release, icon/asset rendering, previews — never shipped/frozen. |
| `installer/` | `derby.iss` (Inno Setup script) + generated `version.iss` + `redist/`. |
| `derby.spec` | PyInstaller one-dir spec, driven by `tools/build.py`. |
| `release/` | `version.json` + guide PDF (committed); `Derby-Setup-*.exe`/`SHA256SUMS.txt` (generated, gitignored). |
| `tests/` | Test suite, including `tests/test_policy.py` which enforces several of CLAUDE.md's hard constraints mechanically. |

## Entry point

`derby/__main__.py` is the process entry point for both `python -m derby`
and the frozen `Derby.exe` (PyInstaller is pointed at this file — see
`derby.spec:84`). On Windows, before anything else is imported, it calls
`ensure_win_dll_search_paths()` from `derby/core/utils/win_dll_search.py`,
because both the `--selftest` path and the normal GUI path eventually import
PySide2, and PySide2's own `__init__.py` calls `os.add_dll_directory()`
unconditionally — which raises on a Windows 7 box missing KB2533623 unless
patched first (`derby/core/utils/win_dll_search.py:_patch_add_dll_directory`).

Then it branches on `sys.argv`:
- `--selftest` → `derby.core.selftest.main()` (no QApplication required; sets
  `QT_QPA_PLATFORM=offscreen` and sandboxes all paths).
- otherwise → `derby.app.main()`, the normal GUI path.

## Launch sequence, step by step

This is the exact order of operations inside `derby/app.py:main()` and the
`AppController` it constructs (`derby/app.py:49-283`):

1. **DLL search path patch** (`derby/__main__.py`, before any PySide2
   import) — Windows-7-safe `os.add_dll_directory` shim.
2. **Install the global exception hook** — `error_log.install_exception_hook()`
   (`derby/app.py:232`), so any later crash is logged to
   `%APPDATA%\Derby\logs\derby.log` and shown as a friendly Arabic dialog
   instead of a silent death.
3. **One-time post-1.0.0 cache clear** — `clear_cache_once_after_1_0_0_upgrade()`
   (`derby/core/utils/startup_cache.py`); no-ops on every version except the
   one specific 1.0.0→1.1.0 transition.
4. **Windows taskbar identity** — `platform_info.set_windows_app_user_model_id("Derby.Cafe.POS")`,
   must run before any window exists so Windows doesn't group this app under
   `python.exe`'s own identity (`derby/app.py:241`).
5. **HiDPI attributes set before `QApplication` exists** —
   `Qt.AA_EnableHighDpiScaling` / `Qt.AA_UseHighDpiPixmaps` (`derby/app.py:243-244`).
6. **Construct `QApplication`**, then set `Qt.RightToLeft` layout direction,
   application name/display name/organization (`derby/app.py:245-249`).
7. **Load bundled fonts** — `load_bundled_fonts()` (`derby/core/theme/fonts.py`)
   registers Cairo (always) and Montserrat (if the static-weight files are
   present) from `assets/fonts/` via `QFontDatabase`, never from the network;
   the app's default font is then set to Cairo 10pt.
8. **Apply the stylesheet** — `app.setStyleSheet(build_stylesheet())`.
9. **Set the window icon** from a pre-rendered PNG via `icons.icon_mark_pixmap`.
10. **Single-instance check** — `SingleInstanceGuard().try_acquire()`
    (`derby/core/utils/single_instance.py`, backed by `QLockFile`); on
    failure, shows a warning dialog and exits with code 1 — nothing below
    this point ever runs for a second instance.
11. **Apply any staged restore** — `restore_service.apply_pending_restore(app_data_dir())`
    — happens *before* the database is even opened, since a pending restore
    means the current `derby.db` is about to be replaced.
12. **Open the database and run migrations** — `connect(db_path)` then
    `migrate_with_pre_backup(conn, db_path)` (`derby/app.py:210-228`): if the
    existing schema version is below the current one, a verified backup is
    taken first; if that backup fails, migration is aborted entirely and a
    critical Arabic error dialog is shown (app exits with code 1). Otherwise
    `run_pending_migrations(conn)` runs.
13. **Ensure default settings rows exist** — `settings_repo.ensure_defaults(conn)`.
14. **Startup consistency repair for PlayStation** —
    `run_startup_consistency_check(conn)` repairs any session left running
    by a crash mid-session.
15. **Cancel stale empty open orders** — `auto_cancel_empty_open_orders(conn)`,
    cleans up any order left open with no items from a previous run.
16. **Ensure the "first run" business date is recorded** —
    `closing_service.ensure_first_run_date(conn, utc_now())`.
17. **Audit-log a restore outcome**, if one was applied in step 11.
18. **Construct `AppController(app, conn, db_path)`**, which:
    - creates and installs the app-wide `IdleTimer` event filter
      (`derby/features/shell/idle_filter.py`),
    - builds the auth `QStackedWidget` and shows either the login screen
      (if any user exists — `users_repo.has_any_users`) or the first-run
      setup screen followed by login,
    - starts the 30-second scheduler `QTimer` (`SCHEDULER_INTERVAL_MS = 30_000`)
      that drives closing/backup checks,
    - connects `app.aboutToQuit` to the exit-time backup safety net, and
    - immediately runs one "catchup" closing check (`_run_closing(trigger="catchup")`).
19. **User logs in** (PIN-only) → `AppController._on_login_succeeded` builds
    the `MainWindow`, hides the auth stack, and calls
    `main_window.apply_window_mode()` (maximized or full screen, per the
    `window_fullscreen` setting). If the user is the owner, any due
    recurring-expense reminders are shown.
20. **`app.exec_()`** starts the Qt event loop; `main()` returns its exit code.

Locking/logout reverses step 19: `MainWindow` is hidden and deleted, and the
auth stack is shown again (`AppController._on_lock_requested`).

## Launch sequence diagram

```mermaid
flowchart TD
    A["python -m derby / Derby.exe"] --> B["__main__.py: patch DLL search paths (Windows)"]
    B --> C{"--selftest ?"}
    C -- yes --> C1["core/selftest.main() — sandboxed, offscreen"]
    C -- no --> D["app.main()"]
    D --> E["install exception hook"]
    E --> F["one-time 1.0.0→1.1.0 cache clear (no-op normally)"]
    F --> G["set Windows AppUserModelID"]
    G --> H["set HiDPI attributes"]
    H --> I["construct QApplication, RTL, app names"]
    I --> J["load bundled Cairo/Montserrat fonts"]
    J --> K["apply stylesheet + window icon"]
    K --> L{"SingleInstanceGuard.try_acquire()"}
    L -- fails --> L1["warning dialog, exit 1"]
    L -- ok --> M["apply_pending_restore(app_data_dir)"]
    M --> N["connect(db_path)"]
    N --> O{"migration needed?"}
    O -- yes --> O1["verified pre-migration backup"]
    O1 -- fails --> O2["critical dialog, exit 1"]
    O1 -- ok --> O3["run_pending_migrations"]
    O -- no --> O3
    O3 --> P["ensure_defaults / PS consistency check / cancel stale empty orders / ensure_first_run_date"]
    P --> Q["AppController: idle timer, auth stack shown, 30s scheduler started, catchup closing run"]
    Q --> R{"users_repo.has_any_users?"}
    R -- no --> R1["SetupScreen → LoginScreen"]
    R -- yes --> R2["LoginScreen"]
    R1 --> S["login_succeeded"]
    R2 --> S
    S --> T["MainWindow built, apply_window_mode()"]
    T --> U["app.exec_() — Qt event loop"]
```

## Unconfirmed

- The exact Qt version bundled by `PySide2 5.15.2.1` wheels was not
  independently verified against `requirements`/`pyproject.toml` (not read
  in this pass); CLAUDE.md states the pin, and nothing read here contradicts
  it.
- `derby/core/db/connection.py` and `derby/core/db/migrations.py` internals
  (exact `PRAGMA` sequence, migration count) were not read in full for this
  document; the launch-sequence description relies on `derby/app.py`'s own
  calls into them.
