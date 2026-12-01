# Settings

## Table of contents

1. [Settings screen layout](#settings-screen-layout)
2. [General settings tab](#general-settings-tab)
3. [Users management panel](#users-management-panel)
4. [About panel](#about-panel)
5. [Advanced tools panel](#advanced-tools-panel)
6. [Update-check panel](#update-check-panel)
7. [Go-live cleanup](#go-live-cleanup)
8. [Full settings table](#full-settings-table)
9. [Unconfirmed](#unconfirmed)

## Settings screen layout

`SettingsScreen` (`derby/features/settings/settings_screen.py`) is reachable
only via the sidebar's `"settings"` entry, gated by
`permissions.can_access_settings` (owner-only, see
`02-users-permissions.md`). It is a `QTabWidget` with seven tabs, each a
separate widget instantiated directly in `SettingsScreen.__init__`
(`settings_screen.py:58-75`):

| Tab (Arabic label) | Widget | Source file |
|---|---|---|
| `ar.SETTINGS_TAB_GENERAL` | `GeneralSettingsForm` | `general_settings_form.py` |
| `ar.SETTINGS_TAB_USERS` | `UsersManagementWidget` | `users_management.py` |
| `ar.SETTINGS_TAB_UPDATES` | `UpdateCheckPanel` | `update_check_panel.py` |
| `ar.CLOSING_SETTINGS_TAB` | `BackupClosingPanel` | `derby/features/closing/backup_closing_panel.py` (not re-read for this doc; owns `whatsapp_number`, `backup_folder_primary/secondary`, `closing_enabled`, `backup_keep_count`) |
| `ar.SETTINGS_TAB_EXTRAS` | `_ExtrasPanel` (combines `DiscountPresetsPanel` + `AlertsSettingsPanel`) | defined inline in `settings_screen.py:24-46`, delegates to `derby/features/pos/discount_presets_panel.py` and `derby/features/dashboard/alerts_settings_panel.py` |
| `ar.SETTINGS_TAB_ABOUT` | `AboutPanel` | `about_panel.py` |
| `ar.SETTINGS_TAB_ADVANCED` | `AdvancedToolsPanel` | `advanced_tools_panel.py` |

`GeneralSettingsForm.saved` is wired to `UpdateCheckPanel.reload`
(`settings_screen.py:66`), so saving general settings also resets the
update-check panel's button/status back to idle.

`_ExtrasPanel` is deliberately one tab, not two, "so the settings tab bar
does not grow past what fits at the app's minimum window width (1024px)"
per its own docstring — the Discount Presets and Alerts panels were not
re-read in full for this document (out of scope per the task's file list)
and are only described by name here.

## General settings tab

`GeneralSettingsForm` (`derby/features/settings/general_settings_form.py`)
is a `QFormLayout` of ten fields plus one instant toggle (plus two
non-setting "تجربة الصوت"/"إيقاف" buttons that act immediately and save
nothing — see below). All ten form fields share one "حفظ" button; the
fullscreen checkbox saves immediately on toggle, independent of that
button.

| Field (label) | Settings key | Control | Range/format | Default |
|---|---|---|---|---|
| `SETTINGS_CAFE_NAME_LABEL` | `cafe_name` | `QLineEdit` | free text | `""` |
| `SETTINGS_CLOSE_TIME_LABEL` | `business_close_time` | `QLineEdit`, placeholder `23:59` | `HH:MM`, validated by `_CLOSE_TIME_PATTERN = r"^([01]\d|2[0-3]):([0-5]\d)$"` (`general_settings_form.py:24`) | `"23:59"` |
| `SETTINGS_PS_MIN_MINUTES_LABEL` | `ps_min_minutes` | `QSpinBox` | 1–180 | `"30"` |
| `SETTINGS_ROUNDING_STEP_LABEL` | `rounding_step_egp` | `QSpinBox` | 1–100 | `"5"` |
| `SETTINGS_PS_ALARM_SOUND_LABEL` | `ps_alarm_sound_enabled` | `QCheckBox` (PlayStation prepaid-time alarm sound, Part D) | `"1"`/`"0"` | `"1"` |
| `SETTINGS_PS_PREWARN_MINUTES_LABEL` | `ps_prewarn_minutes` | `QSpinBox` | 0–60 (`0` disables the pre-warning) | `"5"` |
| `SETTINGS_PS_ALARM_REPEAT_SECONDS_LABEL` | `ps_alarm_repeat_seconds` | `QSpinBox` | 3–120 | `"10"` |
| `SETTINGS_PS_ALARM_SOUND_FILE_LABEL` | `ps_alarm_sound` | `QComboBox` (see [Prepaid alarm sound file](#prepaid-alarm-sound-file) below) | one of `ps_alarm_catalog.list_all_sounds()`'s keys, or `""` | `""` (resolved to `ps_alarm_catalog.default_sound_key()` at the point of use) |
| `SETTINGS_PS_ALARM_VOLUME_LABEL` | `ps_alarm_volume` | `QSpinBox` | 0–100 | `"100"` |
| `SETTINGS_AUTO_LOCK_LABEL` | `auto_lock_minutes` | `QSpinBox` | 1–120 | `"10"` |
| `SETTINGS_FULLSCREEN_LABEL` | `window_fullscreen` | `QCheckBox`, saved+emitted on toggle, **not** gated by the save button | `"1"`/`"0"` | not in `DEFAULTS`; read as `"0"` via `.get(...) == "1"` fallback |

All ten non-instant fields — including the five PlayStation
prepaid-alarm ones (`ps_alarm_sound_enabled`, `ps_prewarn_minutes`,
`ps_alarm_repeat_seconds`, `ps_alarm_sound`, `ps_alarm_volume`) — are
**owner-only**, same as every other field on this tab: the whole
`SettingsScreen` (and therefore every tab on it) is reachable only via
`permissions.can_access_settings` (owner-only — see
[Settings screen layout](#settings-screen-layout) above and
`02-users-permissions.md`); there is no separate, finer-grained
permission check for these fields specifically.

`_on_save` (`general_settings_form.py:202-236`):
1. Validates `business_close_time` against `_CLOSE_TIME_PATTERN`; on
   failure shows `ar.SETTINGS_ERROR_INVALID_TIME` and saves nothing.
2. Snapshots `settings_repo.get_all` as `before`, writes all ten keys
   via `settings_repo.set_value`, re-reads as `after`.
3. Diffs only the ten keys in `_AUDITED_KEYS` (`general_settings_form.py:25-36`
   — `cafe_name`, `business_close_time`, `ps_min_minutes`,
   `rounding_step_egp`, `auto_lock_minutes`, `ps_alarm_sound_enabled`,
   `ps_prewarn_minutes`, `ps_alarm_repeat_seconds`, `ps_alarm_sound`,
   `ps_alarm_volume`; **not** `window_fullscreen`, which is audited
   nowhere) and, if any changed, calls `audit_service.log(conn,
   "settings_changed", user=user, entity_type="settings",
   details=changed)` with before/after pairs.
4. If any key starting with `ps_alarm_` or equal to `ps_prewarn_minutes`
   changed, also calls `bus.notify()` directly
   (`general_settings_form.py:228-233`) — `AppController`'s prepaid
   scheduler (`app.py`) only re-reads these five keys on `bus.changed`/
   startup, never on its own per-second tick (see
   `13-background-timers.md`), so this nudges it immediately rather than
   waiting for the next unrelated PlayStation write.
5. Emits `saved` (which also triggers `UpdateCheckPanel.reload`).

#### Prepaid alarm sound file

`ps_alarm_sound` and `ps_alarm_volume` (migration 0021) replace what
used to be a plain `winsound.MessageBeep` for the PlayStation prepaid
expiry alarm with a real, owner-chosen sound file played through
Windows MCI — see `derby/features/playstation/ps_alarm_sound.py` and
`13-background-timers.md`'s prepaid alarm scheduler section for the
playback mechanics. On this tab:

- The `QComboBox` (`_ps_alarm_sound_combo`) lists every sound
  `ps_alarm_catalog.list_all_sounds()` finds — the files bundled under
  `assets/alarm/` plus any the owner has already imported — by display
  name, each item's data being its stable catalog `key`, followed by one
  extra entry, `ar.SETTINGS_PS_ALARM_SOUND_BROWSE_OPTION` ("تصفّح...").
- Picking "تصفّح..." opens a native `QFileDialog.getOpenFileName`
  (`ps_alarm_catalog.FILE_DIALOG_FILTER`); on a chosen file,
  `ps_alarm_catalog.import_custom_sound(file_path)` **copies it into
  `%APPDATA%\Derby\alarms`** (so it survives the original file/USB stick
  disappearing) and the combo reloads with the new file selected; an
  `OSError` during the copy shows `ar.SETTINGS_PS_ALARM_SOUND_IMPORT_ERROR`
  and reverts the selection instead of saving a broken reference.
- `ps_alarm_volume` (0–100, `QSpinBox`) is MCI's own volume scale,
  applied via its `setaudio ... volume to ...` command — the hint label
  below it, `ar.SETTINGS_PS_ALARM_VOLUME_HINT`, tells the owner that
  **Windows' own system volume on the machine also affects how loud the
  alarm actually sounds** (this setting does not override or bypass it).
- "تجربة الصوت" (`SETTINGS_PS_ALARM_TEST_SOUND_BUTTON`) calls
  `ps_alarm_sound.play_alarm(...)` with the currently-selected (not yet
  necessarily saved) sound and volume — lets the owner hear a choice
  before committing it with "حفظ".
- "إيقاف" (`SETTINGS_PS_ALARM_STOP_SOUND_BUTTON`) calls
  `ps_alarm_sound.stop()` — stops whatever is currently playing,
  identical to the stop called when a running prepaid alarm is
  acknowledged/stopped/extended/converted or the app quits.
- Neither test/stop button writes to `settings_repo` or requires
  pressing "حفظ" — they only drive the live playback module directly.

`whatsapp_number` and the two backup folders were deliberately **not**
put on this tab — the module docstring/comment explains they live on the
"النسخ الاحتياطي والإقفال" (`CLOSING_SETTINGS_TAB`) tab instead, "which
has richer validation (Egyptian-number hint, same-drive warning, folder
test buttons) — editing them in two places would be confusing"
(`general_settings_form.py:64-67`).

Where each general-tab setting is actually read elsewhere in the app
(grepped via `settings_repo.get(...)` call sites):

- **`cafe_name`** — read on receipts/invoices (`pos/invoice_dialog.py:39`),
  the main window header (`shell/main_window.py:65`), WhatsApp report text
  (`closing/closures_list_dialog.py:106`, `customers/customers_screen.py:195`,
  `inventory/reorder_list_dialog.py:71`, `reports/reports_screen.py:390`),
  and `backup_closing_panel.py:272`.
- **`business_close_time`** — the business-date cutoff used by
  `business_date.py`-dependent services: `closing_service.py:40`,
  `customer_service.py:43`, `alerts_service.py:44`,
  `attendance_service.py:21`, `expenses_service.py:35`,
  `stock_service.py:44`, `orders_service.py:57`,
  `sales_log_screen.py:62`, `report_service.py:133`, `shift_service.py:47`
  — i.e. almost every feature that needs to know "which business day is
  this timestamp on" reads this setting independently.
- **`ps_min_minutes`** — PlayStation minimum billable session length,
  read in `playstation/ps_service.py:29`.
- **`rounding_step_egp`** — PlayStation per-line rounding step (see
  CLAUDE.md's PlayStation pricing rule), read in
  `playstation/ps_service.py:33` (multiplied by 100 to piasters).
- **`ps_alarm_sound_enabled`** / **`ps_prewarn_minutes`** /
  **`ps_alarm_repeat_seconds`** / **`ps_alarm_sound`** /
  **`ps_alarm_volume`** — all five are read together, only by
  `app.py`'s `AppController._refresh_prepaid_cache`
  (`app.py:209-227`), which caches them for its 1-second prepaid-alarm
  scheduler so that scheduler's own tick never re-reads `settings_repo`
  (see `04-playstation.md`'s Prepaid time section and
  `13-background-timers.md`). `ps_alarm_sound` is resolved to an actual
  file path there too (`ps_alarm_catalog.resolve_sound_path`, falling
  back to `default_sound_key()` if empty), so the tick itself only ever
  handles a plain `Path`/`int`, never the settings key. The cache (and
  therefore these five values as seen by the running scheduler) only
  refreshes on `bus.changed`/app startup — `_on_save`'s explicit
  `bus.notify()` for any key starting with `ps_alarm_` or
  `ps_prewarn_minutes` (see above) is what makes a saved change take
  effect immediately rather than on the next unrelated PlayStation
  write.
- **`auto_lock_minutes`** — idle-lock timeout, read once at shell startup
  into `self._idle_timer.set_timeout_minutes(...)`
  (`shell/main_window.py:107`) — changing it on the Settings screen does
  not appear to re-push the new value into an already-running
  `_idle_timer` instance from this call site alone; see
  [Unconfirmed](#unconfirmed).
- **`window_fullscreen`** — read at window-mode decisions in
  `shell/main_window.py:233` and `:240` (`apply_window_mode`-style
  methods), applied immediately via the `fullscreen_toggled` signal as
  well as read fresh on next launch.

## Users management panel

`UsersManagementWidget` (`derby/features/settings/users_management.py`) is
a single list of all users (active and inactive) plus two always-visible
action rows; there are no modal dialogs ("Deliberately dialog-free... to
keep the widget simple and avoid extra modal-dialog edge cases on older
Windows", `users_management.py:3-5`).

| Button | Handler | What it does | Guardrails | Audit action |
|---|---|---|---|---|
| إضافة (`USERS_ADD_BUTTON`) | `_on_add_user` | Creates a user with name, role (`QComboBox`: cashier or owner), PIN, PIN-confirm | Name required; PIN must pass `is_valid_pin_format` (4–6 digits); PIN must equal confirm; PIN must not already be in use by another **active** user (`users_repo.is_pin_in_use`) | `"user_created"`, INFO, `details={"name","role"}` |
| تعديل الاسم (`USERS_RENAME_BUTTON`) | `_on_rename` | Renames the selected user | Name required | `"user_renamed"`, INFO, `details={"before","after"}` |
| تغيير الرقم السري (`USERS_CHANGE_PIN_BUTTON`) | `_on_change_pin` | Re-hashes the selected user's PIN with a fresh salt (`users_repo.change_pin`) | Format check, confirm match, not already in use by another active user (excluding self) | `"user_pin_changed"`, WARNING, no `details` (PIN never logged) |
| تعطيل/تفعيل (`USERS_DEACTIVATE_BUTTON`/`USERS_REACTIVATE_BUTTON`, toggles by state) | `_on_toggle_active` | Deactivating: sets `is_active=0`. Reactivating: sets `is_active=1` | **Cannot deactivate yourself** (`USERS_ERROR_CANNOT_DEACTIVATE_SELF`) nor the **last active owner** (`users_repo.count_active_owners(conn) <= 1` check, `USERS_ERROR_CANNOT_DEACTIVATE_LAST_OWNER`) | `"user_deactivated"` (WARNING) or `"user_reactivated"` (INFO) |

There is no "delete user" action anywhere — only deactivate/reactivate,
consistent with CLAUDE.md's broader "no automatic deletion, ever"
pattern seen elsewhere (e.g. `go_live_cleanup_service.py`'s treatment of
`audit_log`). The role selector only ever offers the two roles from
`users_repo.ROLE_CASHIER`/`ROLE_OWNER`; there is no role-change action on
an existing user (an existing user's role cannot be edited from this
screen — only name and PIN).

## About panel

`AboutPanel` (`derby/features/settings/about_panel.py`) is read-only
display: logo, app name, `derby.__version__`, the resolved data folder
path (`paths.app_data_dir()`), and a static licenses blurb
(`ar.ABOUT_LICENSES_TEXT`). Its one action, "فتح مجلد السجلات" (open logs
folder), calls `error_log.log_dir()`, creates it if missing, and opens it
with `os.startfile` — explicitly allowed by CLAUDE.md's networking policy
as a local-folder open, not a network call (`about_panel.py:1-7, 64-68`).

## Advanced tools panel

`AdvancedToolsPanel` (`derby/features/settings/advanced_tools_panel.py`)
currently holds exactly one action: a "danger"-styled button that opens
`GoLiveCleanupDialog` modally; on `QDialog.Accepted` it shows the dialog's
`result_message` (the backup path) in a status label. See
[Go-live cleanup](#go-live-cleanup) below.

## Update-check panel

`UpdateCheckPanel` (`derby/features/settings/update_check_panel.py`) is
the UI for Derby's one permitted network call. This document keeps it
brief by design — the networking mechanics (manifest format, SSL/offline
failure handling, hash verification) belong to the updates-feature
document, not here. In short: a "فحص التحديثات" button starts an async
`UpdateCheckWorker` against `DEFAULT_UPDATE_MANIFEST_URL`; success either
reports up-to-date or shows the new version/notes/SHA-256 and an "open
download page" button (only if `is_allowed_download_url` approves the
host); failure reports one of three categories (offline/SSL/invalid
response). Every outcome is logged via `audit_repo.log(conn,
"update_check", details=...)` directly (not through `audit_service`).

## Go-live cleanup

`GoLiveCleanupDialog` (`derby/features/settings/go_live_cleanup_dialog.py`)
+ `go_live_cleanup_service.run_cleanup`
(`derby/features/settings/go_live_cleanup_service.py`) implement
"تصفية بيانات التجربة" — a one-time, owner-approved wipe of trial/test
operational data before the cafe goes live.

**What it wipes** (`_TABLES_IN_DELETE_ORDER`, children-before-parents for
`PRAGMA foreign_keys=ON` plus `PRAGMA defer_foreign_keys=ON` for the
self-referential `expenses.replaced_by_id`): `order_item_addons`,
`ps_sessions`, `order_items`, `orders`, `supplies`, `expenses`,
`day_closures`, `backup_log`. `settings.next_invoice_no` is reset to
`"1"`.

**What it keeps**: users, settings, the menu (categories/products/add-ons/
images), PlayStation devices and their rates, tables, expense categories
and recurring templates, and — deliberately, as of Phase 11 — the
**audit log**, which is append-only (a DB trigger rejects UPDATE/DELETE,
migration 0012) and is never wiped even though every pre-Phase-11 release
did wipe it; the module docstring frames this as "no automatic deletion,
ever" applying here too, not only to ordinary business operations
(`go_live_cleanup_service.py:9-16`).

**Safeguards, checked strictly in this order, nothing is deleted unless
all three pass** (`go_live_cleanup_service.py:17-21, 54-71`):
1. The owner's PIN, via `owner_approval.verify_owner_pin` — raises
   `WrongApprovalPinError` or `ApprovalLockedOutError` (shares the
   PIN-approval lockout from `derby/features/pos/owner_approval.py`, a
   mechanism distinct from login lockout).
2. A typed confirmation word, must exactly equal `CONFIRMATION_WORD =
   "تصفية"` — raises `ConfirmationWordMismatchError` if not.
3. A **verified** pre-cleanup backup via
   `backup_service.verified_pre_cleanup_backup(conn, db_path, backup_dir,
   now)` — raises `BackupError` if the backup cannot be taken or does not
   verify. Only after this succeeds does the delete loop run.

On success: an audit entry `"go_live_cleanup"` is written (via
`audit_repo.log` directly) with the backup path and per-table pre-delete
row counts (including `audit_log_before_cleanup`, the row count of the
untouched audit log, for the owner's record) — `go_live_cleanup_service.py:83-86`.
On any exception during the delete loop, `conn.rollback()` is called and
the exception re-raised (`:87-89`).

The dialog (`GoLiveCleanupDialog._on_confirm`) maps each exception to an
Arabic error label and never calls the service a second time within the
same click; the backup directory passed in is
`settings_repo.get(conn, "backup_folder_primary") or default_backup_dir()`
(`go_live_cleanup_dialog.py:60-61`).

## Full settings table

Every key in `settings_repo.DEFAULTS` (`derby/core/db/settings_repo.py:16-56`),
its default, and where it is set/read. "Set via UI" blank means it has no
exposed editor on the General tab (either edited on another tab, not
re-read for this document, or not exposed in the UI at all).

| Key | Default | Set via UI | Primary readers (grep results) |
|---|---|---|---|
| `cafe_name` | `""` | General tab | invoices, header, WhatsApp report headers — see [General settings tab](#general-settings-tab) |
| `business_close_time` | `"23:59"` | General tab | business-date cutoff across nearly every feature — see above |
| `ps_min_minutes` | `"30"` | General tab | `playstation/ps_service.py:29` |
| `rounding_step_egp` | `"5"` | General tab | `playstation/ps_service.py:33` |
| `ps_long_session_hours` | `"6"` | not on General tab; no editor found in files read for this doc | `playstation/ps_service.py:37` (converted to seconds: `* 3600`) |
| `ps_alarm_sound_enabled` | `"1"` | General tab | `app.py:220` (`AppController._refresh_prepaid_cache`) — see [General settings tab](#general-settings-tab) |
| `ps_prewarn_minutes` | `"5"` | General tab | `app.py:221`, also `ps_prepaid_dialog.py` (`ps_service.min_minutes`/preview, unrelated read) |
| `ps_alarm_repeat_seconds` | `"10"` | General tab | `app.py:222` |
| `ps_alarm_sound` | `""` (resolved to `ps_alarm_catalog.default_sound_key()` at point of use, migration 0021) | General tab (`QComboBox` + "تصفّح..." file picker) | `app.py` (`AppController._refresh_prepaid_cache`, resolved to a file path via `ps_alarm_catalog.resolve_sound_path`); `general_settings_form.py` (test-sound button) |
| `ps_alarm_volume` | `"100"` (migration 0021) | General tab (`QSpinBox`, 0–100) | `app.py` (`AppController._refresh_prepaid_cache`); `general_settings_form.py` (test-sound button) |
| `ps_prepaid_last_mode` | `"single"` | not on General tab — set programmatically by `ps_prepaid_dialog.py` itself (remembers the last-used mode, never shown as an editable field) | `ps_prepaid_dialog.py` (read when the dialog opens, written on confirm) |
| `whatsapp_number` | `""` | Closing/Backup tab (not re-read) | `closing/closing_banner.py:95`, `customers/customers_screen.py` (via WhatsApp hand-off), `supplies/supplies_screen.py:258` |
| `backup_folder_primary` | lazily resolved to `default_backup_dir()` at `ensure_defaults()` time, not a static string | Closing/Backup tab (not re-read) | `app.py:222`, `closing/closures_list_dialog.py:107`, `go_live_cleanup_dialog.py:61` |
| `backup_folder_secondary` | `""` | Closing/Backup tab (not re-read) | `closing/closures_list_dialog.py:108`, `dashboard/alerts_service.py:94` |
| `auto_lock_minutes` | `"10"` | General tab | `shell/main_window.py:107` (idle-lock timeout) |
| `update_manifest_url` | `DEFAULT_UPDATE_MANIFEST_URL` (from `derby.core.updates.version_logic`) | not exposed in Settings UI (internal/dev override point) | `update_check_panel.py` uses the module constant directly rather than re-reading this key in the code paths seen |
| `login_failed_attempts` | `"0"` | not user-editable | `lockout.py` (login lockout counter) |
| `login_locked_until_utc` | `""` | not user-editable | `lockout.py` |
| `closing_enabled` | `"1"` | Closing/Backup tab (not re-read) | `closing_service.py` (not re-read in full for this doc) |
| `backup_keep_count` | `"30"` | Closing/Backup tab (not re-read) | `closing/closures_list_dialog.py:109` |
| `whatsapp_method` | lazily resolved via `default_whatsapp_method()` (Windows-version aware: no WhatsApp Desktop on Windows 7), re-resolved only on a genuine first run so a later owner change is never clobbered | Closing/Backup tab (not re-read) | `closing/closing_banner.py:92`, `customers/customers_screen.py:197`, `supplies/supplies_screen.py:257` |
| `last_exit_backup_utc` | `""` | not user-editable | not found read outside `settings_repo`/closing internals in this grep pass |
| `app_first_run_date` | `""` | not user-editable; set by `closing_service.ensure_first_run_date` (per `settings_repo.py` comment) | `closing_service.py:62,77`; also gates the one-time `whatsapp_method` re-resolution in `ensure_defaults` |
| `window_fullscreen` | not in `DEFAULTS` (read with a `"0"` fallback) | General tab checkbox, saved instantly on toggle | `shell/main_window.py:233,240` |
| `cashiers_may_sell_on_credit` | `"1"` (inserted by migration, `derby/core/db/migrations.py:987`, not in `settings_repo.DEFAULTS`) | not found exposed on any Settings tab read for this doc | `customers/customer_service.py:130` (inline role check, bypassing `permissions.sell_on_credit` — see `02-users-permissions.md`) |
| `next_invoice_no` | not in `DEFAULTS` (managed elsewhere, e.g. invoice numbering) | not user-editable | reset to `"1"` by `go_live_cleanup_service.py:82` |

## Unconfirmed

- `window_fullscreen` is read with `settings_repo.get(..., "window_fullscreen",
  "0")` fallback instead of appearing in `DEFAULTS`; unconfirmed whether
  this is intentional (display preference, not "real" business data) or
  an oversight relative to every other setting being pre-seeded.
- `auto_lock_minutes` is read into the idle timer once at
  `MainWindow.__init__` (`shell/main_window.py:107`); this document did not
  trace whether `GeneralSettingsForm.saved` (or any other signal) causes
  `main_window.py` to re-apply a changed value to an already-running
  `_idle_timer` without restarting the app — unconfirmed.
- `ps_long_session_hours` has no editor found among the Settings files
  read for this document; unconfirmed whether it is owner-editable from
  some other screen (e.g. a PlayStation-specific settings panel) not in
  scope here, or is deliberately config-only (edited only by direct DB
  access/support).
- `cashiers_may_sell_on_credit` has **no editor anywhere in the app**
  (confirmed by a repo-wide grep of `derby/features/settings/` and
  `derby/features/customers/` — zero UI references) — it is config-only
  today, changeable only via direct DB access.
- `update_manifest_url` exists as a settings key with a default, but it
  is **confirmed never read** by `update_check_panel.py` (nor by
  `update_check.py` itself) — the panel always uses the
  `DEFAULT_UPDATE_MANIFEST_URL` module constant directly; see
  `11-network-updates.md` §1.
- The Closing/Backup tab (`backup_closing_panel.py`) and the Extras tab's
  two panels (`discount_presets_panel.py`, `alerts_settings_panel.py`)
  were out of this task's required reading list and are only described
  here by name/signature from grep context — their own settings keys
  (`whatsapp_number`, `backup_folder_primary/secondary`,
  `closing_enabled`, `backup_keep_count`, `whatsapp_method`, and any
  discount-preset/alert-specific settings) are listed in the table above
  from grep evidence only, not from reading those files directly.
