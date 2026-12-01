# 16. Review Notes

## Table of Contents
- [16.1 Data loss](#161-data-loss)
- [16.2 Wrong money numbers](#162-wrong-money-numbers)
- [16.3 Crashes](#163-crashes)
- [16.4 Missing features](#164-missing-features)
- [16.5 Performance](#165-performance)
- [16.6 Documentation drift](#166-documentation-drift)
- [16.7 Implementation notes / follow-ups (PlayStation matches, prepaid time, back-navigation)](#167-implementation-notes--follow-ups-playstation-matches-prepaid-time-back-navigation)

This section collects every CONFIRMED finding from the Part A
code-reading pass (plus earlier passes behind the other 15 files),
grouped by severity so the owner can triage. Every item traces back to
a specific file/function, confirmed by grep/read, not assumed. **None
of these were fixed as part of writing this document** — this file
only reports them, per the read-only scope of the investigation that
produced it.

## 16.1 Data loss

- **`go_live_cleanup_service.run_cleanup` never commits its own
  transaction.** No caller in the chain (`go_live_cleanup_dialog.py`,
  `advanced_tools_panel.py`, `run_cleanup` itself at
  `go_live_cleanup_service.py:54-90`) ever calls `conn.commit()` —
  unlike every other service in the codebase (e.g. `orders_service.py`
  commits explicitly after each mutation). Python's `sqlite3` module
  rolls back a pending transaction when the connection is later
  closed/garbage-collected, so running "go-live cleanup" from the UI
  today most likely does nothing durable.
- **`go_live_cleanup_service`'s delete list is incomplete relative to
  what a real go-live cleanup implies.** `_TABLES_IN_DELETE_ORDER`
  (`go_live_cleanup_service.py:42-51`) deletes
  `order_item_addons, ps_sessions, order_items, orders, supplies,
  expenses, day_closures, backup_log` but never touches
  `drawer_entries`, `drawer_counts`, `extra_drawer_entries`,
  `stock_movements`, `purchases`, `customer_ledger`, `shifts`,
  `attendance`, `payroll_lines`, `payroll_payments`, `customers`, or
  `stock_items` quantities. If `purchases` rows reference a deleted
  `expenses` row, the deferred `FOREIGN KEY` check
  (`purchases.expense_id`, no `ON DELETE` clause,
  `migrations.py:512-526`) fails at commit time and the whole cleanup
  aborts atomically — but the owner can never complete a cleanup while
  such purchases exist, since `purchases` itself is never deleted.
  `customer_ledger.order_id` and `payroll_payments.expense_id` have no
  SQL foreign key at all (SQLite can't add one via `ALTER TABLE` after
  the fact), so they are left as **dangling references** into now-empty
  `orders`/`expenses` tables instead of blocking anything. Net effect
  if the missing commit above were also fixed: drawer history,
  shift/attendance/payroll history, and the customer ledger all survive
  a "go-live cleanup" with broken pointers into emptied tables.
- **Backup creation never mirrors `images/` or `receipts/`.**
  `CLAUDE.md` requires backups to "include the images folder ... and
  the receipts folder ... alongside the database file." A repo-wide
  grep for `mirror_folder(` shows `backup_service.mirror_folder()` has
  exactly **one caller in the whole tree**: `restore_service.py`
  (restore direction only). No backup-creation path — daily, manual,
  exit, auto-hours, or monthly — ever copies `images/`/`receipts/` into
  `<backup>\files\...`. Only the `.db` file is ever backed up; product
  photos and expense receipts have no backup at all today.

## 16.2 Wrong money numbers

- **Voiding a paid cash order never reverses its drawer entry.**
  `orders_service.void()` (`orders_service.py:394-436`) reverses stock
  (`stock_service.reverse_sale_deductions`) and, if a customer is
  attached, the credit ledger (`customer_service.reverse_credit_sale_on_void`,
  itself audit-logged by the caller at line 424-429) — but
  `drawer_service.record_cash_refund` (`drawer_service.py:104`), which
  exists for exactly this purpose, has **zero callers anywhere** in
  `derby/`. The original `TYPE_SALE_CASH` drawer entry is left standing
  with nothing offsetting it, so the drawer/shift "expected cash" total
  overstates reality by the voided amount after every cash-order void.

## 16.3 Crashes

- **`ShiftRequiredError` reaches the global exception hook instead of a
  clear Arabic message.** With `settings.require_open_shift=1` and no
  open shift, `orders_service.pay()` (`orders_service.py:359`) raises
  `ShiftRequiredError` (an `OrderError` subclass). `PaymentDialog._on_pay`
  (`payment_dialog.py:80-86`) only catches `SessionRunningError`, and
  `CreditSaleDialog._attempt` (`credit_sale_dialog.py:103-124`) only
  catches `WrongApprovalPinError`/`ApprovalLockedOutError`/
  `CreditNotAllowedError`/`CustomerError` — `ShiftRequiredError` matches
  none of these and isn't even imported there. `PaymentDialog` is the
  sole entry point for `pay()` (there is no separate "TablesScreen
  quick-pay" path). Both payment paths let the error propagate
  uncaught to `sys.excepthook` (`derby/core/utils/error_log.py:84-93`),
  which logs a raw traceback and shows the generic crash dialog instead
  of a clear "لا يوجد شيفت مفتوح" message.

## 16.4 Missing features

- **No UI to edit an existing customer.** `customer_service.update_customer`
  exists, is fully wired at the service layer, and is audit-logged
  (`customer_updated`) — but a repo-wide grep found **no caller
  anywhere**. `customers_screen.py` only supports create,
  deactivate/reactivate, statement, payment, and WhatsApp reminder;
  there is no way to edit an existing customer's name, phone, or credit
  limit anywhere in the shipped app.
- **`cashiers_may_sell_on_credit` has no settings-UI control anywhere**
  (confirmed by a repo-wide grep of `derby/features/settings/` and
  `derby/features/customers/` — zero UI references), despite being
  seeded with a real default (`migrations.py:987`) and read at
  `customer_service.py:130`. It is config-only, changeable only via
  direct DB access.
- **`update_manifest_url` is not actually settings-configurable**
  despite a comment in `version_logic.py` implying it is owner-editable:
  `update_check_panel.py` hardcodes `DEFAULT_UPDATE_MANIFEST_URL` rather
  than reading it from `settings_repo` — confirmed by reading the panel
  in full.
- **No "pause" for a PlayStation session.** Only start, stop, and
  switch-mode exist (`playstation_screen.py`, `ps_service.py`). Not a
  bug, just an absent capability some gaming cafés expect.
- **No auto-finalization of a session left running for a very long
  time.** The only reaction to a `RUNNING` session spanning days is a
  UI warning flag (`is_long_session`, `is_previous_day`); there is no
  automatic stop/cutoff.
- **`customer_ledger_repo.TYPE_ADJUSTMENT` and `ledger_entries_between`
  have no caller found** — a ledger adjustment type and a date-range
  query the UI does not currently use.
- **SHA-256 verification of a downloaded installer update is
  manual/display-only** — the update-check panel only shows the hash as
  text next to the release notes; nothing automates checking it against
  the downloaded file.
- **25 of the 38 functions in `derby/features/auth/permissions.py`**
  are defined but never called anywhere in `derby/` — including
  `apply_discount_direct`, `export_data`, `manage_expenses`,
  `view_daily_stats`, `manage_drawer`, `view_profit_report`,
  `view_cost_data`, `manage_backups`, `clock_in_out`, `manage_customers`,
  `sell_on_credit` (superseded by an inline duplicate in
  `customer_service.py:130`), `record_customer_payment`,
  `manage_discount_presets`, `manage_alerts_settings`. Settings,
  Customers, and Expenses screens have **no internal `permissions.*`
  checks** of their own — they rely entirely on `sidebar.py` hiding
  their nav entry, with no defense-in-depth equivalent to
  `supplies_service.py`'s service-layer check.
- **The go-live-cleanup action bypasses the standard audit entry
  point.** `login_lockout` (`lockout.py:28`) writes via `audit_repo.log`
  directly instead of `audit_service.log`, which is justified — no
  authenticated `user` row exists yet at that point. `go_live_cleanup_service.py:83-86`
  does the same **without that justification** — a `requesting_user`
  row *is* available there — so the single most destructive action in
  the app is missing `user_name`, a non-default `severity`, and
  `summary_ar` that every other audited action gets.

## 16.5 Performance

- No performance issues were confirmed in this pass. `OpenOrdersPanel`
  and `DailyStatsScreen` (their periodic 5s/1s/30s timers) both
  correctly `start()` in `showEvent` and `stop()` in `hideEvent` — they
  do not tick while hidden.

## 16.6 Documentation drift

- **`CLAUDE.md` described the app as 64-bit-only**, contradicted by
  `tools/build.py` (requires a 32-bit `venv32` interpreter, following
  the 32-bit-build change) — fixed in this pass, along with the same
  stale claim in `docs/APP_OVERVIEW.md` and the release-notes
  `README_TEMPLATE` string in `tools/publish_release.py`.
  `tools/make_release.py`'s own docstring told the operator to run it
  from `.venv`, which would make its `tools/build.py` step abort —
  fixed to say `venv32`.
- **`CLAUDE.md`'s hard-constraint prose names only three files** allowed
  to call `os.startfile`/`webbrowser.open` (`whatsapp.py`,
  `update_check_panel.py`, `export_panel.py`), but the actual enforced
  policy (`tests/test_policy.py`'s `ALLOWED_STARTFILE_OR_BROWSER_FILES`)
  allows **five** — also `about_panel.py` and `backups_list_dialog.py`,
  both confirmed to only open a local folder (no network request). Not
  yet fixed in `CLAUDE.md`'s own prose.
- **`release.bat` does not exist** and is not referenced by any doc —
  confirmed absent, not a contradiction, just a gap for anyone expecting
  it by analogy with `run.bat`/`build.bat`.
- Several "Unconfirmed" bullets across the other 15 files were resolved
  by this pass and updated in place: migration transactionality
  (`run_pending_migrations` commits per-migration, not per-batch),
  `ClosingWorker` retry behavior (none internally — the app-level
  scheduler tick re-attempts), the scheduler wiring itself (`app.py`'s
  30s `QTimer`), the `login_lockout`/`go_live_cleanup` audit-bypass
  asymmetry (see §16.4), the exact unused-function count in
  `permissions.py` (25 of 38, not 14 of ~35), `customer_service.update_customer`'s
  missing caller (see §16.4), `drawer_service.record_cash_refund`'s
  missing caller (see §16.2), and `reverse_credit_sale_on_void`'s audit
  logging (it *is* written, by the caller `orders_service.void()`, not
  by the reversal function itself).

## 16.7 Implementation notes / follow-ups (PlayStation matches, prepaid time, back-navigation)

Unlike §16.1–§16.6 above (Part A's severity-grouped findings log, left
untouched), this subsection collects a few smaller, **confirmed by
reading the current code**, rough edges and un-done follow-ups left
behind by the three features added after that pass (PlayStation matches,
PlayStation prepaid time, and the back-arrow navigation commits). None
of these are data-loss/wrong-money/crash severity; they are flagged here
for the owner's awareness, not fixed as part of writing this document.

- **The back-arrow button is a literal Unicode glyph, not a rendered
  icon asset.** `ar.POS_BACK_ARROW_GLYPH = "→"` (`derby/core/i18n/ar.py`,
  with its own comment: "The RTL-correct 'back' arrow glyph … for the
  compact icon button") is used directly as a `QPushButton`'s text in
  `pos_screen.py`'s working-page header. Every other icon-bearing
  control in the app goes through pre-rendered PNGs loaded via
  `QIcon`/`QPixmap` (`derby/core/theme/icons.py`, per `CLAUDE.md`'s
  "the shipped app loads only pre-rendered PNGs via `QIcon`/`QPixmap`,
  never SVG at runtime" rule) — this button is the one exception,
  rendering a plain text glyph instead. Not a policy violation (no SVG
  is loaded at runtime), but visually inconsistent with the rest of the
  icon set, and font-dependent (the glyph's exact shape/weight comes
  from whatever font is active rather than the app's own icon style).
- **The "إحصائيات اليوم" (daily stats) dashboard tile never shows a
  running PlayStation prepaid timer.** `daily_stats_service.
  build_daily_stats` (`derby/features/dashboard/daily_stats_service.py:67-79`)
  builds its `running_sessions` list by reading only
  `state["running_session"]` (the hourly `ps_sessions` row) from
  `ps_service.current_state` for each device — it never reads
  `state["prepaid_timer"]`, even though `current_state` has returned
  that key since the prepaid-time commit. A device with only a running
  prepaid timer (no hourly session) is therefore invisible on this
  dashboard's "الآن" (running-now) list, while it *is* correctly
  reflected everywhere revenue is counted (`report_service.build_report`,
  which this same `DailyStats.report` field already includes) and on
  the PlayStation screen itself. Confirmed by reading the function, not
  assumed.
- **Voiding a prepaid invoice has no partial-void path.** `orders_service.
  void()`'s prepaid handling (`orders_service.py`, around the
  `_running_prepaid_timer_id_for_order` helper) always stops the
  **entire** timer when any one of its money-event invoices (the
  initial start, or any one extension) is voided — there is no way to
  void a single "تمديد بمبلغ" extension's invoice while leaving the
  timer (and its other, still-valid money events) running. The code's
  own comment calls this out explicitly as out of scope ("why a partial
  (extension-only) void is out of scope"), so this is a known,
  acknowledged gap rather than an oversight — listed here for
  completeness since it is a real behavior boundary an owner reversing a
  mistaken extension should know about.
