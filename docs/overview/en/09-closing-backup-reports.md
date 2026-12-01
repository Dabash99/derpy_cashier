# Closing, Backup & Reports

This covers the daily closing workflow, backup/restore, the Reports
screen and its export formats, and the WhatsApp hand-off used to send
the closing report. All money figures are integer piasters per
`CLAUDE.md`.

## Table of Contents
- [1. The business day boundary (configurable close time)](#1-the-business-day-boundary-configurable-close-time)
- [2. Daily closing](#2-daily-closing)
- [3. Backup](#3-backup-derbyfeaturesclosingbackup_servicepy)
- [4. Restore](#4-restore-restore_servicepy--restore_dialogpy)
- [5. Reports](#5-reports-derbyfeaturesreports)
- [6. WhatsApp report hand-off](#6-whatsapp-report-hand-off-derbycoreintegrationswhatsapppy)
- [7. Diagrams](#7-diagrams)
- [8. Unconfirmed](#8-unconfirmed)

## 1. The business day boundary (configurable close time)

`derby/core/utils/business_date.py:business_date()` turns a UTC instant
into a "business date" using a configurable local (Africa/Cairo)
close time, `settings.business_close_time` (default `"23:59"`, read via
`derby/features/closing/closing_service.py:_close_time_setting()` and
`derby/features/reports/report_service.py:_close_time()`):

- If `close_time >= 12:00` (noon) — an evening-closing cafe — the
  business date is simply the Cairo calendar date, no shift.
- If `close_time < 12:00` (e.g. `03:00`) — an early-morning close —
  the clock is shifted back by `close_time + 1 minute` before reading
  the calendar date. So with a 03:00 close, a sale at 02:59 still
  belongs to *yesterday's* business date, and one at 03:01 starts the
  new day.

`closing_service.py:closure_due_at()` derives, for a given business
date, the UTC instant its closure becomes "due": same calendar date if
the close time is evening (`>= noon`), or the *next* calendar date if
it's an early-morning close (since the business day itself hasn't
ended yet at local midnight).

## 2. Daily closing

### Trigger paths

- **Scheduler tick / startup catch-up**: `closing_service.py:run_due_closures()`
  computes `due_business_dates()` — every business date whose
  `closure_due_at()` has passed and that has no `day_closures` row yet,
  capped to the most recent `CATCHUP_CAP_DAYS = 60` — and closes each
  one via `close_or_rebuild_day()`.
- **Manual "إقفال اليوم الآن" button**: `BackupClosingPanel._on_close_today()`
  (`derby/features/closing/backup_closing_panel.py`) calls
  `closing_service.close_today_manually()`, which closes *today's*
  business date (creating or rebuilding it) with `trigger="manual"`.
- **Rebuild from the closures list**: `ClosuresListDialog._on_rebuild()`
  (`derby/features/closing/closures_list_dialog.py`) calls
  `close_or_rebuild_day()` directly for the selected row's date.

All of these run off the UI thread via `ClosingWorker`
(`derby/features/closing/closing_worker.py`), which opens its own
sqlite3 connection, runs the work function, and emits
`finished_ok`/`finished_error` — so a slow backup never freezes the UI.

### What `close_or_rebuild_day()` does (`closing_service.py`)

1. Builds the day's `ReportResult` (`report_service.build_report()` for
   that single date) and a month-to-date `ReportResult` (same start of
   month through that date).
2. Collects the names of any locations (tables/PS devices/takeaway)
   still holding an **open** order, via `_open_order_location_names()`
   — these are flagged as "from a previous day" in the closing text.
3. Runs the backup pair (`backup_service.run_backup_pair()`, see §3)
   named `derby-<business_date>.db`, and derives a human-readable
   `backup_status_line` (`_backup_status_line()`) — ok / primary failed
   / secondary failed.
4. Maybe creates a monthly snapshot (`backup_service.maybe_create_monthly_snapshot()`),
   once per calendar month.
5. Computes `low_stock_count` and, if a drawer count exists for that
   business date, `drawer_count_difference_piasters`.
6. Builds the Arabic closing text (`closing_text.py:build_closing_text()`,
   see below).
7. Inserts (`day_closures_repo.create_closure()`) or, if a closure for
   that date already exists, overwrites it in place
   (`day_closures_repo.rebuild_closure()` — bumps `revision`, resets
   `sent_at_utc`/`sent_by` to `NULL`, clears `stale`). A closure row is
   **never deleted**; rebuilding is the only way its numbers change.
8. Records backup file name/status on the row
   (`day_closures_repo.set_backup_status()`).
9. Writes an audit log entry (`audit_repo.log(conn, "day_closed", ...)`).

`profit` stored on the row is `net_sales_piasters - expenses_piasters`
(the plain cash-basis figure, not the Phase 9 COGS-aware gross/net
profit — see §5).

### Staleness detection

`closing_service.py:recompute_staleness()` re-walks every closure from
the last `STALENESS_CHECK_WINDOW_DAYS = 14` days; if a closure's stored
`invoice_count`/`net_sales_piasters`/`expenses_piasters`/profit no
longer matches what `report_service.build_report()` computes live for
that date (e.g. an order was later voided), the row is flagged
`stale = 1` (`day_closures_repo.mark_stale()`). A stale closure is
shown with a badge in `ClosuresListDialog` but is **not**
auto-rebuilt — the owner must press "إعادة بناء التقرير".

### Closing report text (`closing_text.py`)

A pure function, `build_closing_text()`, with no DB/Qt dependency
(straightforward to golden-test). Target length ~1800 chars
(`TARGET_LENGTH`); if the assembled text is too long it is rebuilt with
progressively less detail — first dropping items beyond the top 3,
then dropping per-device PlayStation detail — but the totals line is
never dropped. Sections, in order: header (cafe name + weekday date),
day summary (invoice count, net sales, payment-method split, discounts,
top items, PlayStation revenue/hours — with, when `show_ps_detail` is
still on, a per-device "ماتشات: فردي N (revenue) — مشترك M (revenue) —
إجمالي" line right under any device that has match activity, plus one
more such line for the day's grand total across all devices —
expenses, gross/net profit, waste cost, "net of the day"),
month-to-date summary, and a warnings block (open orders/running
sessions, a **separate** "⏱ فيه N عداد دفع مقدم شغال"
(`ar.CLOSING_PREPAID_RUNNING_WARNING`) line for any still-running
PlayStation prepaid timers, locations left over from a previous day,
low stock count, drawer count difference, backup status line). The
prepaid-timers warning is deliberately **not** folded into the "open
orders/running sessions" line above it: per the code comment
(`closing_text.py:120-125`), a running prepaid timer is normal/expected
(the customer may still be playing) rather than something the cashier
forgot to stop.

### Viewing / history

- `ClosingReportViewerDialog` (`closing_report_viewer_dialog.py`) shows
  one closure's `report_text` read-only, selectable/copyable.
- `ClosuresListDialog` (`closures_list_dialog.py`) lists every
  `day_closures` row (date, revision, net sales, backup primary/
  secondary status, sent/pending + stale badge), with buttons to
  rebuild, view, or mark the selected closure sent.
- `ClosingBannerWidget` (`closing_banner.py`) — shown at the top of the
  main window for the owner — lists every **unsent** closure
  (`day_closures_repo.list_unsent_closures()`) plus an "old backup"
  warning row if `closing_service.is_backup_stale_for_banner()` is
  true (no verified primary backup, or the last one is older than
  `STARTUP_BACKUP_WARNING_DAYS = 2` days). Each closure row offers
  WhatsApp-desktop / browser / copy / view / "تم الإرسال" (mark sent)
  buttons — see §4.

## 3. Backup (`derby/features/closing/backup_service.py`)

Plain filesystem + `sqlite3` I/O, no Qt — runs identically on the
`ClosingWorker` thread. Uses SQLite's own backup API
(`Connection.backup`, in `backup_to_file()`) rather than a raw file
copy, so a backup taken mid-write is never corrupted; it backs up to a
`.tmp` file first and then does an atomic `os.replace()`.

**What's included**: the `.db` file itself (via the SQLite backup API).
Per `CLAUDE.md`'s Backups section, a full backup must also cover the
images folder and receipts folder — in code this is `mirror_folder()`,
called from the restore side as `offer_mirror_restore()`
(`restore_service.py`) against a `<backup folder>\files\images` /
`\files\receipts` layout; *no caller of `mirror_folder()` for the
backup-creation direction was found in `backup_service.py`,
`closing_service.py`, or `backup_closing_panel.py` — see "Unconfirmed"*.

**File naming** (`backup_service.py`):
- Daily: `daily_file_name()` → `derby-<business_date ISO>.db`
- Manual: `manual_file_name()` → `derby-manual-<YYYYMMDD-HHMMSS>.db`
- Monthly: `monthly_file_name()` → `derby-monthly-<YYYY-MM>.db`
- Pre-migration safety: `derby-pre-migration-v<from>-to-v<to>-<timestamp>.db`
  (`verified_pre_migration_backup()`)
- Pre-cleanup safety: `derby-pre-cleanup-<timestamp>.db`
  (`verified_pre_cleanup_backup()`)
- Pre-restore safety copy: `derby-before-restore-<timestamp>.db`
  (`restore_service.py:stage_restore()`)

**Location**: primary/secondary folders are owner-configured paths
(`settings.backup_folder_primary` / `backup_folder_secondary`), tested
writable via `test_folder_writable()`; `derby/core/utils/paths.py:default_backup_dir()`
is the default when primary is unset.

**Verification** (`verify_backup()`): opens the written file read-only
(`mode=ro` URI), runs `PRAGMA integrity_check`, and compares
`PRAGMA user_version` and per-table row counts (`SNAPSHOT_TABLES =
("users", "orders", "order_items", "expenses", "ps_sessions")`) against
a snapshot taken from the live connection (`take_snapshot()`,
inside a `BEGIN`/`COMMIT` so it's one consistent instant even under
concurrent WAL writers) just before backing up.

**Primary/secondary pairing** (`run_backup_pair()`): backs up to
primary first; if that succeeds, the secondary gets a straight file
*copy* of the already-verified primary file (SHA-256 compared,
`run_backup_to_target(..., source_file_to_copy=...)`), avoiding a
second SQLite backup pass; if the primary is unavailable, the
secondary attempts an independent backup so one missing drive never
also skips the other. Every attempt (including a skipped one, when a
folder isn't configured) is logged to `backup_log`
(`derby/core/db/backup_log_repo.py:log_backup()`).

**Rotation**: `rotate_backups()` deletes the oldest files matching a
kind's exact filename pattern beyond `keep_count` (daily:
`backup_keep_count`, default 30; monthly: `backup_monthly_keep_count`,
default 12; manual: `MANUAL_KEEP_COUNT = 10`, fixed, not owner
configurable). `apply_retention_policy()` re-applies the current
policy to a folder on demand ("حذف النسخ القديمة حسب السياسة" in
`BackupsListDialog`).

**Backup safety nets** (`closing_service.py`), independent of day
closures:
- **Exit backup**: `exit_backup_is_due()` — true if there's no
  verified primary backup yet, or the last one is older than
  `EXIT_BACKUP_MAX_AGE_HOURS = 6`; `run_exit_backup()` runs it.
- **Manual backup**: `run_manual_backup()` ("نسخة احتياطية الآن" button),
  always kept under `MANUAL_KEEP_COUNT`.
- **Retry secondary**: `retry_secondary_backup()` re-copies the last
  verified *primary* file to the secondary target (no fresh SQLite
  backup needed) and clears the matching closure's secondary status if
  one exists.

### History UI

`BackupsListDialog` (`backups_list_dialog.py`) lists every
`backup_log` row — time, target (primary/secondary), kind, size,
app/schema version, verified yes/no — with "فتح المجلد" (opens the
containing folder via `os.startfile`, local-only, see §6) and "حذف
النسخ القديمة حسب السياسة" (re-apply retention now).

## 4. Restore (`restore_service.py` / `restore_dialog.py`)

Restore is **staged**, applied at the next app startup, before the DB
connection opens — never live-swapped mid-session.

1. **`RestoreDialog`** (owner-only): pick a `.db` file (from the
   primary backup folder by default), optionally check "نسخ الصور
   والإيصالات أيضًا", enter the owner PIN (same lockout as other
   owner-approval actions, `owner_approval.verify_owner_pin()`).
2. On confirm: `restore_service.validate_backup_file()` is run first
   (also re-run server-side at `stage_restore()`/`apply_pending_restore()`)
   — checks the file exists, opens read-only, `PRAGMA integrity_check
   == "ok"`, `PRAGMA user_version` is not newer than this app's
   `len(MIGRATIONS)` (rejects a backup from a *newer* app version), and
   that `EXPECTED_TABLES` (`users`, `settings`, `audit_log`,
   `categories`, `products`, `orders`, `order_items`, `expenses`,
   `day_closures`, `backup_log`) are all present. Any failure raises
   `RestoreValidationError` with an Arabic message.
3. If the images/receipts checkbox is checked, `offer_mirror_restore()`
   copies back anything missing from a `<chosen file's folder>\files\images`
   / `\files\receipts` mirror, if one exists next to the file.
4. `stage_restore()`: makes a **safety copy** of the *current* live
   database into the primary backup folder
   (`derby-before-restore-<timestamp>.db`) before touching anything,
   then writes a marker file (`restore_pending.marker`, holding the
   chosen backup's resolved path) in `app_data_dir()`.
5. The dialog accepts; `BackupClosingPanel._on_restore()` shows a
   "restart required" message and calls `QApplication.quit()`.
6. At the **next startup**, `apply_pending_restore()` (called before
   the DB connection opens) re-validates the chosen file, deletes any
   stale `-wal`/`-shm` sidecar files next to the live DB, copies the
   chosen file over `derby.db`, and deletes the marker. If validation
   fails at this stage, the marker is deleted and a `"failed"` status
   dict is returned (nothing is restored) rather than leaving the app
   in a half-restored state. If the marker was never read (crash before
   app restart), nothing has changed yet — the old DB is untouched
   until this function actually runs.

## 5. Reports (`derby/features/reports/`)

### Screen tabs (`reports_screen.py`)

Three tabs sharing one render path: **daily** (single date input, text
field), **monthly** (`YYYY-MM` input, resolved to the month's first/
last day by `_month_bounds()`), and **custom range** (from/to date
inputs). Each tab's `reload()` calls `report_service.build_report()`
for the selected range and re-renders: five primary stat tiles (net
sales, discounts, invoice count, average invoice, average/day), two
secondary tiles (expenses, profit), payment-methods table, a top-items
table (qty/revenue toggle, marked "gross" via
`ar.REPORTS_TOP_ITEMS_GROSS_NOTE`), sales-by-category, a PlayStation
per-device table (device, revenue, hours, and now a fourth "الماتشات"
column — `ar.REPORTS_COLUMN_MATCHES` — showing that device's
`ar.REPORTS_PS_MATCH_CELL` cell: single/multi match counts + revenue)
plus a cafe-vs-PS revenue-share label, a grand-total match-revenue
label (`ar.REPORTS_PS_MATCH_TOTAL_LABEL`) and a prepaid-sessions-count
label (`ar.REPORTS_PS_PREPAID_COUNT_LABEL`, counting only each prepaid
timer's *start* event — an extension never counts as a second
"session"), expenses-by-category, a per-day table, and a Phase-9
"profit" block (COGS, gross profit, operating expenses, net profit,
food/drinks revenue, PS revenue, waste cost, top-by-profit, low-margin
items).

### Figures and formulas — `report_service.py:build_report()`

Verified against `CLAUDE.md`'s Reports convention by reading both the
module docstring and the actual SQL/aggregation:

| Figure | Formula | Code |
|---|---|---|
| Sales (invoice_count, net_sales) | Only `status = 'paid'` orders (void/cancelled excluded); net sales = `SUM(total_piasters)` (after each order's own discount) | `reports_repo.list_paid_orders_in_range()` (`WHERE status = 'paid'`), `build_report()` lines computing `net_sales = sum(order["total_piasters"] ...)` |
| Top items / sales-by-category | Straight from `order_items` (`list_product_item_rows`), i.e. **gross**, before the order-level discount | `reports_repo.py:list_product_item_rows()`, `report_service.py:_aggregate_product_items()`; UI labels this `ar.REPORTS_TOP_ITEMS_GROSS_NOTE` next to the title |
| PlayStation hours | `SUM(actual_minutes) / 60` of `ps_time` order_items lines still on a paid order; a voided/removed line has no `order_items` row left, so it drops out with no extra filter. For a **prepaid** `ps_time` line this is exactly "hours = minutes sold": each money event (start or extension) is its own terminal `ps_sessions` row with `actual_minutes` set to exactly the minutes that event bought (migration 0019), so summing per row is correct automatically — no code path treats prepaid minutes any differently from hourly minutes here | `reports_repo.py:list_ps_item_rows()` (joins `order_items` kind=`'ps_time'` to `ps_sessions`), `_aggregate_ps_items()` sums `actual_minutes` |
| PlayStation matches | Match (`ps_match`) lines are **gross, per-line revenue folded into each device's PS revenue** (`DeviceStats.revenue_piasters`), while `minutes` is left untouched — a match always adds 0 PS hours. Also tracked separately as per-device and day-wide single/multi counts + revenue (the "ماتشات: فردي N — مشترك M" breakdown) | `reports_repo.py:list_ps_match_rows()`, `report_service.py:_aggregate_ps_matches()`/`_merge_ps_device_stats()` |
| PlayStation prepaid sessions | `prepaid_sessions_count` counts only each prepaid timer's **start** event (`ps_sessions.prepaid_event_kind == 'start'`) — a later "تمديد بمبلغ" extension is its own `ps_sessions` row but is *not* counted as a second session, since it extends the same visit's timer rather than starting a new one | `reports_repo.py:list_ps_item_rows()` (now also selects `prepaid_event_kind`), `report_service.py:_aggregate_ps_items()` |
| Profit | `net_sales − active expenses` in the same range (cash basis, can be negative) | `build_report()`: `profit = net_sales - expenses_total`, where `expenses_total = sum(expense["amount_piasters"] for e in expenses_repo.list_expenses(..., status="active"))` |
| Average per day | `net_sales / days_elapsed`, where `days_elapsed` is the whole range if already past, or only up to-and-including `today` if ongoing | `days_elapsed_in_period()` + `average_per_day = net_sales // days_elapsed if days_elapsed else 0` |

**Result: every formula in `CLAUDE.md`'s Reports section matches the
code exactly** (including the "drops out with no extra filter" detail
for voided PS lines, and the days_elapsed ongoing-vs-past split).

**One addition beyond what `CLAUDE.md` documents** (not a contradiction,
an extension): Phase 9 added a parallel, COGS-aware profit pair that
sits alongside the plain figure:
- `cogs_piasters` = product COGS (`cost_at_sale_piasters` on product
  lines) + PlayStation COGS.
- `gross_profit_piasters` = `net_sales − cogs`.
- `operating_expenses_piasters` = `expenses_total` minus the
  `"مشتريات"` (purchases) expense category, which is excluded because
  its cost is already counted through COGS.
- `net_profit_piasters` = `gross_profit − operating_expenses`.
- `waste_cost_piasters` = `stock_movements_repo.sum_waste_cost_in_range()`.

`CLAUDE.md`'s own "Profit = net sales − active expenses" line still
describes `profit_piasters` exactly as stored/shown; the gross/net
pair is a separate, additional set of numbers (`closing_text.py` and
`reports_screen.py` both show both the plain and the COGS-aware
figures side by side, explicitly as "different questions").

### Exports (`export_service.py`, `export_worker.py`, `export_panel.py`)

Three formats are implemented, confirmed by code (not just claimed):
- **CSV** — `write_csv_sections()`: stdlib `csv` writer, one
  title+header+rows block per section, blank line between sections,
  written as `utf-8-sig` (BOM, for correct Arabic in Excel).
- **Excel (.xlsx)** — `write_xlsx_sections()`: `openpyxl`, imported
  lazily inside the function (keeps app startup free of the cost); one
  sheet per section (title sanitized to a legal/sheet-unique name,
  `_safe_sheet_name()`), `sheet_view.rightToLeft = True`, amber header
  fill/black bold font from `derby/core/theme/tokens.py`, money columns
  formatted `"0.00"`.
- **PDF** — `render_html_to_pdf()`: builds an RTL HTML document
  (`build_report_html()`, Cairo font, DERBY logo header, amber accent
  rule) and renders it Qt-only via `QPdfWriter` + `QTextDocument` (no
  external PDF library), paginated manually with a "صفحة X من Y"
  footer on each page.

`ExportPanel` (shared by Reports/Expenses/Inventory/Drawer/Audit
log/Payroll screens) drives CSV/XLSX via `ExportWorker` (a plain
`QThread`), defaults the save location to `default_export_dir()`
(`Documents\Derby\Exports`), and shows an "افتح المجلد" button after a
successful export.

**Thread safety (fixed by commit `cabb911`, "Fix cross-thread SQLite
crash on report/expense/inventory/drawer export").** CSV and XLSX still
run on `ExportWorker`'s background `QThread`, but their `csv_fn`/`xlsx_fn`
closures must now only touch plain in-memory Python data, never the
screen's own `sqlite3` connection directly — `sqlite3` connections can
only be used on the thread that created them, and several screens'
closures (expenses, inventory stock/purchases, drawer) previously broke
this by querying `self._conn` straight from the worker thread, raising
"SQLite objects created in a thread can only be used in that thread" the
moment the owner clicked CSV/Excel export. The fix: `ExportPanel.set_exporters`'
`before_export_fn` parameter now does the prefetching **on the main
thread**, right before the worker starts — the same pattern
`audit_log_screen.py` already used — and `reports_screen.py: self._report`
continues to be fetched at `reload()` time, not inside `_export_csv`, as
it always was.

**PDF runs on the GUI thread instead, synchronously** — not on
`ExportWorker` at all. `ExportPanel._export_pdf_on_gui_thread`
(`export_panel.py`) calls `export_fn(path)` directly from the click
handler, after disabling the export buttons and calling
`QApplication.processEvents()` once so the "جارٍ التصدير..." status
label actually paints before the (normally sub-second but blocking)
render runs. The reason is PySide2 5.15.2's own thread-safety story, not
`self._conn` contention: `QTextDocument`/`QPdfWriter`/`QFont` are Qt GUI
classes PySide2 does not document as safe to call off the GUI thread
(`export_panel.py`'s module docstring calls out `QTextDocument`'s layout
engine and the font database specifically), so unlike CSV/XLSX, a PDF
was always a latent risk off the main thread even though it never
touched `self._conn` concurrently with the UI thread in practice.

**Friendlier failure reporting.** Both paths now show
`ar.EXPORT_FAILED` — a plain, final Arabic string, never the raw
(often-English) exception text the status label used to interpolate —
while the real exception/traceback is logged via
`derby.core.utils.error_log.log_exception` for later diagnosis, not
shown to the cashier/owner.

**Folder-open is local-only**: `export_panel.py:_on_open_folder()` only
calls `os.startfile(str(self._last_folder))` on a local filesystem
path it just wrote to — no network request, matching `CLAUDE.md`'s
hard constraint that `export_panel.py`'s `os.startfile` use is "a local
export folder — not a network call." Confirmed by `tests/test_policy.py`'s
`ALLOWED_STARTFILE_OR_BROWSER_FILES` allow-list, which explicitly
includes `export_panel.py` for this reason (see `docs/overview/en/11-network-updates.md`
for the full grep-backed confinement check, which also found two more
files in that allow-list beyond what `CLAUDE.md`'s prose names).

## 6. WhatsApp report hand-off (`derby/core/integrations/whatsapp.py`)

`open_report(method, number, text, clipboard_setter=None)` is the
single entry point, called from `ClosingBannerWidget._on_send()`. It
never makes an HTTP request itself — every branch either hands off to
the OS/browser or copies to the clipboard. Exact order of checks:

1. **No number saved** → copy to clipboard immediately
   (`STATUS_COPIED`, message `WHATSAPP_NO_NUMBER_COPIED`). No attempt
   at any URL.
2. **Number fails `validate_number()`** (not 8–15 digits) → copy to
   clipboard (`STATUS_COPIED`, the validation error message). No URL
   attempt.
3. **`method == METHOD_COPY`** (owner explicitly chose the copy
   button) → copy to clipboard (`STATUS_COPIED`,
   `WHATSAPP_COPIED`). Never builds a URL at all.
4. Otherwise a URL is built: `build_desktop_url()` →
   `whatsapp://send?phone=<number>&text=<url-encoded text>` for
   `METHOD_DESKTOP`, or `build_web_url()` →
   `https://wa.me/<number>?text=<url-encoded text>` for
   `METHOD_BROWSER`.
5. **URL too long** (`len(url) > MAX_URL_LENGTH = 7000`) → copy to
   clipboard (`STATUS_COPIED`, `WHATSAPP_TOO_LONG_COPIED`). Neither
   hand-off is attempted.
6. **Hand-off attempt**:
   - `METHOD_DESKTOP`: `os.startfile(url)` (opens the `whatsapp://`
     URL via the OS's registered handler — WhatsApp Desktop, if
     installed). Success → `STATUS_OPENED_DESKTOP`.
   - otherwise (`METHOD_BROWSER`): `webbrowser.open(build_web_url(...))`
     against the owner's own default browser. Success →
     `STATUS_OPENED_BROWSER`. If `webbrowser.open` returns falsy, an
     `OSError` is raised to fall into the same except-branch below.
7. **Hand-off raised any exception** (e.g. no `whatsapp://` handler
   registered, or `webbrowser.open` returned `False`) → copy to
   clipboard (`STATUS_ERROR_COPIED`, `WHATSAPP_FAILED_COPIED` with the
   error text). This is the *only* path besides #1–#3/#5 that copies,
   and it is always a fallback from a failed hand-off, never a direct
   choice.

The clipboard setter defaults to Qt's `QApplication.clipboard()`
(`_default_clipboard_setter()`) but is injectable for testing.

`ClosingBannerWidget` also offers a direct browser button
(`whatsapp.METHOD_BROWSER`) and a direct copy button
(`whatsapp.METHOD_COPY`) per unsent closure, bypassing the
owner-configured default method (`settings.whatsapp_method`) used for
the main WhatsApp button.

## 7. Diagrams

### Daily close process

```mermaid
flowchart TD
    A[Trigger: scheduler tick / startup catch-up /\nmanual "إقفال اليوم الآن" / rebuild from list] --> B[due_business_dates / target date]
    B --> C[build_report for the day]
    C --> D[build_report for month-to-date]
    D --> E[collect open-order location names]
    E --> F[run_backup_pair: primary then secondary]
    F --> G[maybe_create_monthly_snapshot]
    G --> H[compute low-stock count,\ndrawer count difference]
    H --> I[build_closing_text]
    I --> J{closure row exists\nfor this date?}
    J -- no --> K[create_closure, revision 1]
    J -- yes --> L[rebuild_closure: revision+1,\nclears sent/stale]
    K --> M[set_backup_status]
    L --> M
    M --> N[audit_repo.log day_closed]
```

### Backup creation (`run_backup_pair`)

```mermaid
flowchart TD
    A[take_snapshot: row counts + user_version\ninside one read transaction] --> B{primary_dir set?}
    B -- no --> C[primary = skipped]
    B -- yes --> D[backup_to_file: SQLite backup API\n-> .tmp -> atomic rename]
    D --> E[verify_backup: integrity_check,\nuser_version, row counts]
    E -- ok --> F[primary = ok; rotate_backups]
    E -- fail --> G[primary = failed]
    C --> H[log primary to backup_log]
    F --> H
    G --> H
    H --> I{secondary_dir set?}
    I -- no --> J[secondary = skipped]
    I -- yes --> K{primary == ok?}
    K -- yes --> L[copy primary's verified file\n+ compare SHA-256]
    K -- no --> M[independent backup_to_file\n+ verify_backup to secondary]
    L --> N[secondary = ok/failed; rotate_backups]
    M --> N
    J --> O[log secondary to backup_log]
    N --> O
```

### Restore process

```mermaid
flowchart TD
    A[RestoreDialog: pick .db file] --> B[validate_backup_file]
    B -- fails --> Z[show Arabic error, stop]
    B -- ok --> C[owner PIN confirm]
    C -- wrong/locked --> Z
    C -- ok --> D{copy images/receipts\ncheckbox checked?}
    D -- yes --> E[offer_mirror_restore:\ncopy missing files only]
    D -- no --> F
    E --> F[stage_restore]
    F --> G[safety copy of CURRENT db\n-> primary backup folder]
    G --> H[write restore_pending.marker]
    H --> I[dialog accepts; app quits]
    I --> J[--- app restarts ---]
    J --> K[apply_pending_restore\nBEFORE db connection opens]
    K --> L[re-validate chosen file]
    L -- fails --> M[delete marker; return failed status,\nnothing restored]
    L -- ok --> N[delete stale -wal/-shm sidecars]
    N --> O[copy chosen file over derby.db]
    O --> P[delete marker]
```

### WhatsApp send with fallback

```mermaid
flowchart TD
    A[open_report method, number, text] --> B{number empty?}
    B -- yes --> Z1[copy to clipboard\nNO_NUMBER_COPIED]
    B -- no --> C{validate_number ok?}
    C -- no --> Z2[copy to clipboard\nvalidation error]
    C -- yes --> D{method == COPY?}
    D -- yes --> Z3[copy to clipboard\nWHATSAPP_COPIED]
    D -- no --> E[build desktop or web URL]
    E --> F{len url > 7000?}
    F -- yes --> Z4[copy to clipboard\nTOO_LONG_COPIED]
    F -- no --> G{method == DESKTOP?}
    G -- yes --> H[os.startfile whatsapp://...]
    G -- no --> I[webbrowser.open https://wa.me/...]
    H -- success --> Z5[OPENED_DESKTOP]
    I -- success --> Z6[OPENED_BROWSER]
    H -- exception --> Z7[copy to clipboard\nERROR_COPIED]
    I -- returns False / exception --> Z7
```

## 8. Unconfirmed

- **CONFIRMED BUG (data loss risk)** — backup-creation path for
  images/receipts: `CLAUDE.md` states backups "must include the images
  folder ... and the receipts folder ... alongside the database file."
  A repo-wide grep for `mirror_folder(` shows `backup_service.mirror_folder()`
  has exactly **one caller in the whole tree**: `restore_service.py`
  (restore direction only). No backup-creation path (`run_backup_pair`,
  `run_due_closures`, daily/manual/exit/auto-hours/monthly,
  `maybe_create_monthly_snapshot`) ever copies `images/`/`receipts/`
  into `<backup>\files\...` — only the `.db` file is ever backed up.
  See `16-review-notes.md`.
- `MANUAL_FILENAME_PATTERN` matches `derby-manual-\d{8}-\d{6}\.db`,
  but `retry_secondary_backup()` derives `business_date_text` only for
  files matching `derby-<date>.db` (stripping the `derby-`/`.db`
  wrapper) — whether a retried *manual* backup's business-date lookup
  into `day_closures` is meaningful wasn't traced in depth; it looks
  like it simply won't find a matching closure for a manual-named
  file, which seems intentional (manual backups aren't tied to a
  closure) but wasn't explicitly confirmed against a test.
- Resolved: the scheduler wiring lives in `app.py` — a 30-second
  `QTimer` (`app.py:80-82`) drives `_on_scheduler_tick`, which checks
  both the daily-closing due date and the `backup_auto_hours` setting
  on every tick, calling `_run_closing()`/`_maybe_run_auto_hours_backup()`
  respectively; each guards against re-entry while its `ClosingWorker`
  is still running (see `14-error-handling.md` §14.11).
