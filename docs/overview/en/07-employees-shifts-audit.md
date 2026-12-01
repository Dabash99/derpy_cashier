# Employees, Shifts, and the Audit Log

This document covers three related features under `derby/features/employees/`,
`derby/features/shifts/`, and `derby/features/audit/`: staff records and
payroll, shift (till) open/close/handover, and the append-only audit log
that many other features (not just these two) write to.

## Table of Contents
- [1. Employees](#1-employees)
- [2. Shifts](#2-shifts)
- [3. Audit log](#3-audit-log)
- [4. Unconfirmed](#4-unconfirmed)

## 1. Employees

### 1.1 Data model

`employees` table fields (see `derby/core/db/employees_repo.py`): `id`,
`name`, `phone`, `job_title`, `pay_type` (`"monthly"` or `"daily"`, constants
`PAY_TYPE_MONTHLY`/`PAY_TYPE_DAILY`), `base_amount_piasters`, `is_active`,
`linked_user_id` (optional FK to `users`, so a login account can be tied to
an employee record for self-service clock-in — see
`derby/features/employees/attendance_panel.py:_linked_employee`),
`created_at_utc`.

`employees_panel.py:EmployeesPanel` (owner-only screen, `الموظفون` tab) is a
single-list-plus-form screen, same pattern as `users_management.py`:

- **List** (`QListWidget`): every employee (active and inactive), showing
  `name — job_title — status`.
- **Fields**: name, phone, job title, pay type (dropdown), base amount
  (EGP spin box, converted via `derby/core/utils/money.py:egp_to_piasters`),
  linked user (dropdown of active login accounts, or "none").
- **Buttons**:
  - "إضافة" (add) → `_on_add` → `employee_service.create_employee`.
  - "حفظ" (save) → `_on_save` → `employee_service.update_employee`
    (only enabled once a row is selected).
  - "تعطيل"/"تفعيل" (deactivate/reactivate, label toggles) → `_on_toggle_active`
    → `employee_service.set_active`.

### 1.2 Employee service (`derby/features/employees/employee_service.py`)

- `create_employee` — validates name is non-empty
  (`NameRequiredError` if not, `derby/features/employees/exceptions.py`),
  inserts via `employees_repo.create_employee`, audits `employee_created`.
- `update_employee` — same validation, reads the row first (`before`) for
  the audit diff, then updates, audits `employee_updated` with
  `before`/`after` name and `base_amount_piasters`.
- `set_active` — flips `is_active`, audits `employee_deactivated`
  (severity `WARNING`) when deactivating, or `employee_updated`
  (severity `INFO`) when reactivating.

There is no delete — employees are only ever deactivated, consistent with
the append-only/no-destructive-edit discipline used elsewhere in the app.

### 1.3 Attendance (`derby/features/employees/attendance_panel.py` /
`attendance_service.py`)

Table `attendance` (`derby/core/db/attendance_repo.py`): `id`,
`employee_id`, `business_date`, `clock_in_utc`, `clock_out_utc`,
`corrected_by`, `correction_reason`, `created_at_utc`.

`AttendancePanel` (الحضور والانصراف tab, shown to both roles):

- If the logged-in user is linked to an employee record
  (`linked_user_id == user["id"]`), that employee is used automatically and
  the employee picker is disabled — "a cashier clocks themself in/out (PIN
  already verified at login — no extra prompt)" (module docstring).
- If the user has `permissions.manage_attendance_corrections` (owner), the
  employee picker is enabled so they can view/correct **any** employee's
  attendance.
- **Buttons**:
  - "حضور" (clock in) → `_on_clock_in` → `attendance_service.clock_in`.
    Raises `AlreadyClockedInError` if there's already an open row for that
    employee.
  - "انصراف" (clock out) → `_on_clock_out` → `attendance_service.clock_out`.
    Raises `NotClockedInError` if there's no open row.
  - Double-clicking a row in the month's attendance table (owner only) →
    `_on_row_double_clicked` → prompts for a correction reason via
    `QInputDialog`, then calls `attendance_service.correct`. A reason is
    mandatory (`CorrectionReasonRequiredError` if blank).
- The panel shows this month's rows (`list_for_employee`) and total hours
  (`hours_for_period`, sums `clock_out_utc - clock_in_utc`, or "now" if
  still clocked in, in hours rounded to 2 decimals).

`attendance_service.correct` records `before`/`after` clock-in/out times
plus the reason in the audit `details`, and uses severity `WARNING` since a
correction is a manually-edited time record (`attendance_corrected`).

### 1.4 Payroll (`derby/features/employees/payroll_panel.py` /
`payroll_service.py`)

Tables (`derby/core/db/payroll_repo.py`): `payroll_lines` (one-off
advance/deduction/bonus entries: `employee_id`, `kind`, `amount_piasters`,
`line_date`, `note`, `created_by`, `applied_in_payment_id`) and
`payroll_payments` (one row per "تسجيل الدفع": `employee_id`, `year_month`,
`base_piasters`, `bonuses_piasters`, `advances_piasters`,
`deductions_piasters`, `net_piasters`, `payment_method`, `expense_id`,
`created_by`).

**How pay is computed** — `payroll_service.build_sheet_line`
(`derby/features/employees/payroll_service.py:65`):

- Monthly employees (`pay_type == "monthly"`): `base_piasters =
  employee["base_amount_piasters"]` as-is.
- Daily employees (`pay_type == "daily"`): worked hours for the month
  (from `attendance_service.hours_for_period`) are divided by a fixed
  **8-hour standard day** (`worked_days = worked_hours / 8.0` — the code
  comment calls this "the only reasonable default without a configurable
  shift length"), then `base_piasters = round(worked_days *
  base_amount_piasters)`.
- Any **unapplied** `payroll_lines` rows up to the month's last day
  (`list_unapplied_lines`) are summed into `bonuses_piasters`,
  `advances_piasters`, `deductions_piasters`.
- `net_piasters` (a `@property` on `PayrollSheetLine`) =
  `base + bonuses - advances - deductions`.

`build_month_sheet` builds one `PayrollSheetLine` per active employee for
a given year/month — this is what populates the sheet table in
`PayrollPanel`.

**Buttons in `PayrollPanel`** (`derby/features/employees/payroll_panel.py`):

- "سلفة" / "استقطاع" / "حافز" (advance/deduction/bonus) → `_add_line` →
  `payroll_service.add_advance` / `add_deduction` / `add_bonus`, each a thin
  wrapper around `_add_line` that inserts a `payroll_lines` row and audits
  `payroll_advance` / `payroll_deduction` / `payroll_bonus` respectively.
  Amount must be positive (`ValueError` otherwise, not an `EmployeeError`
  subclass — caught nowhere in the panel, so this would currently surface
  as an unhandled exception; see Unconfirmed).
- "تسجيل الدفع" (record payment, on the currently-selected sheet row) →
  `_on_record_payment` → `payroll_service.record_payment`.
- Export buttons (`ExportPanel`, CSV/XLSX) export the currently-displayed
  sheet (`_sections`).

**`record_payment`** (`derby/features/employees/payroll_service.py:101`) —
deliberately reuses the *existing* expenses pipeline rather than inventing
separate payroll bookkeeping:
1. Resolves the `"مرتبات"` expense category (created by migration 0014;
   raises `RuntimeError` if missing).
2. Clamps the expense date to `min(month_end, today_business_date)` so
   paying a salary a day or two early is never rejected as a "future
   expense".
3. Calls `expenses_service.create_expense` for `net_piasters` — this is
   what shows the payroll cost in reports/profit, the same as any other
   expense, and it always creates a cash drawer entry.
4. If `payment_method != "cash"` (i.e. InstaPay), an extra drawer entry of
   type `TYPE_EXPENSE` is appended to **reverse** the phantom cash outflow
   that step 3 unconditionally created — an append-only correction, never
   an edit.
5. Inserts the `payroll_payments` row and marks every bonus/advance/
   deduction line used in this sheet as applied
   (`mark_lines_applied`) so they are not double-counted in a future
   month's sheet.
6. Audits `payroll_paid` with the full breakdown plus `expense_id`.

## 2. Shifts

### 2.1 What a shift represents

A shift (`shifts` table, `derby/core/db/shifts_repo.py`) models **one**
cashier's stretch of time behind the **one physical till** the cafe has —
at most one shift is ever open at a time, across both roles (module
docstrings on both `shift_service.py` and `shifts_repo.py` state this
explicitly). Fields: `id`, `user_id`, `business_date`, `opened_at_utc`,
`opening_cash_piasters`, `closed_at_utc`, `counted_cash_piasters`,
`expected_cash_piasters`, `difference_piasters`, `notes`,
`handed_over_to_user_id`, `status` (`"open"`/`"closed"`).

A shift's report is computed from the real wall-clock window
`[opened_at_utc, closed_at_utc or now]` by re-querying orders/drawer
entries in that range (`shift_service.build_shift_report`) — not from a
`shift_id` column stamped on each row, because "not every write path
threads shift_id through" (module docstring).

### 2.2 Opening a shift — `shift_service.open_shift`

- Rejects if a shift is already open (`ShiftAlreadyOpenError`).
- Shares the cash drawer: if a drawer is already open
  (`drawer_service.has_open_drawer`), the shift's opening cash is taken
  from the drawer's own expected balance rather than the number the
  cashier typed; otherwise a new drawer is opened with the entered amount.
- Inserts the `shifts` row, audits `shift_opened` with
  `opening_cash_piasters`, and calls `bus.notify()` (live-refresh signal
  for other open screens).

### 2.3 Closing a shift — `shift_service.close_shift`

- Rejects if the shift isn't `"open"` (`NoOpenShiftError`).
- Records the physical cash count (`drawer_service.record_count`),
  computes `expected_cash_piasters` from the drawer, updates the `shifts`
  row (`difference = counted - expected`), then rebuilds the report.
- Audits `shift_closed` with expected/counted/difference and order/void
  counts; severity is `WARNING` if there's a non-zero cash difference,
  else `INFO`.

### 2.4 Handover — `shift_service.handover_shift`

Closes the current shift and immediately opens a new one for `next_user`,
using the **same physical count** as both the closing count and the next
shift's opening cash (no cash physically changes hands between the two
calls). Audits an additional `shift_handover` entry (beyond the
`shift_closed` the inner `close_shift` call already wrote) recording
`from_user_id`, `to_user_id`, and the new shift's id.

### 2.5 `ShiftPanel` (`derby/features/shifts/shift_panel.py`) — "الوردية" tab

Visible to both roles. Fields: opening cash (shown only when no shift is
open), counted cash + notes + handover-to picker (shown once a shift is
open). Buttons:
- "فتح وردية" → `_on_open` → `shift_service.open_shift`.
- "إغلاق وردية" → `_on_close` → `shift_service.close_shift`; on success
  shows the closed shift's summary text (`report_summary_text`) even after
  the shift is gone.
- "تسليم وردية" → `_on_handover` → `shift_service.handover_shift`.

`report_summary_text` lists: cash/InstaPay/credit sales + invoice counts,
total invoice count, voided-invoice count, total discounts, cash expenses,
expected cash, and (once closed) counted cash + difference.

### 2.6 Shift history — `ShiftsHistoryPanel`
(`derby/features/shifts/shifts_history_panel.py`) — "سجل الورديات" tab,
owner-only (gated by `permissions.manage_shifts_all` in
`shifts_employees_screen.py`). Read-only table of every shift (open or
closed): user, opened/closed times, difference, status. No actions.

### 2.7 `ShiftsEmployeesScreen`
(`derby/features/shifts/shifts_employees_screen.py`) ties it all together
as one tabbed screen ("الورديات والموظفون"): الوردية (both roles), سجل
الورديات (owner only), الحضور والانصراف (both roles), الموظفون + الرواتب
(owner only, gated by `permissions.manage_employees`). Switching tabs
calls `reload()` on the newly-visible tab only (lazy refresh).

## 3. Audit log

### 3.1 Storage — `audit_log` table (`derby/core/db/audit_repo.py`)

Columns: `at_utc`, `user_id`, `user_name` (a name snapshot, so a later
rename doesn't rewrite history), `action`, `business_date`, `entity_type`,
`entity_id`, `summary_ar`, `details` (legacy free-text field),
`details_json` (structured before/after payload), `severity`
(`"info"` / `"warning"` / `"critical"`, constants `SEVERITY_INFO` /
`SEVERITY_WARNING` / `SEVERITY_CRITICAL`).

**Append-only since migration 0012** — `UPDATE`/`DELETE` on `audit_log`
raise via SQL triggers (per the module docstring); `audit_repo.py` only
ever `INSERT`s.

Two write paths:
- `audit_repo.record(...)` — the raw INSERT; can raise.
- `audit_repo.log(...)` — legacy Phase 1-10 wrapper; swallows any
  exception and reports it to the local error log (`error_log.py`)
  so a failed audit write never rolls back the business operation that
  already committed.
- `derby/core/audit_service.py:log(...)` — the preferred entry point for
  all **service**-layer code (not UI code, per its own docstring). Adds:
  resolving `user_name`/`user_id` from the `sqlite3.Row` the caller
  already has, and the same "never raises" guarantee (catches, commits
  whatever was already staged, reports via `audit_repo._report_failure`).

### 3.2 What gets audited, when (every call site, grep-derived)

From `grep -rn "audit_service\." derby/`, the following actions are
logged, grouped by feature:

**Auth** (`derby/features/auth/login_screen.py`): `login_failed` (wrong
PIN, `WARNING`), `login` (successful login).

**POS / orders** (`derby/features/pos/orders_service.py`): order-void
related entries around lines 286, 296 (`WARNING`), 317, 396–398 (a denied
void attempt, `WARNING`), 424–428 (`WARNING`), 430–434 (`CRITICAL`) — not
read in full for this doc, but confirmed present by the grep; also
`discount_presets_panel.py` logs preset create/edit (lines 100, 113).

**Menu** (`derby/features/menu/product_dialog.py`): a price-change audit
around lines 257/267 (`WARNING` variant present).

**Settings** (`derby/features/settings/users_management.py`): user
create/rename/PIN-change (`WARNING`)/deactivate(`WARNING`)/reactivate
(lines 167, 189, 213/216, 235/238, 242); `general_settings_form.py` logs a
settings change (line 125); `dashboard/alerts_settings_panel.py` logs an
alert-setting change (line 80).

**Closing/backups** (`derby/features/closing/backups_list_dialog.py`,
`backup_closing_panel.py`): manual backup, external backup (`INFO`/
`WARNING` depending on outcome, lines 254, 310–314, 349–353).

**Inventory** (`derby/features/inventory/reorder_service.py`): a reorder-
target change (line 55).

**Employees / shifts / payroll** — the actions this document's features
produce, confirmed by direct reading above:
- `derby/features/employees/employee_service.py`: `employee_created`,
  `employee_updated`, `employee_deactivated` (or `employee_updated` again
  on reactivate).
- `derby/features/employees/attendance_service.py`: `attendance_clock_in`,
  `attendance_clock_out`, `attendance_corrected` (`WARNING`).
- `derby/features/employees/payroll_service.py`: `payroll_advance`,
  `payroll_deduction`, `payroll_bonus`, `payroll_paid`.
- `derby/features/shifts/shift_service.py`: `shift_opened`,
  `shift_closed` (`WARNING` if cash difference, else `INFO`),
  `shift_handover`.

**Customers / credit** (see `08-customers-credit.md` for full detail):
`customer_created`, `customer_updated`, `customer_deactivated`,
`credit_sale` (`WARNING` if the credit limit was exceeded, else `INFO`),
`credit_limit_exceeded_approved` (`WARNING`, logged in addition to
`credit_sale` when the limit was exceeded), `customer_payment_recorded`.

Every action code above (and several more not audited by this feature,
e.g. `ps_session_started`, `drawer_opened`, `day_closed`, ...) has an
Arabic label in `derby/features/audit/action_labels.py:ACTION_LABELS`;
an unknown code falls back to `action.replace("_", " ")` rather than
crashing the screen — deliberately tolerant of audit rows written by an
older or newer release that this build's label dict doesn't know about.

### 3.3 Presentation — `AuditLogScreen` / `AuditDetailDialog`

`AuditLogScreen` (`derby/features/audit/audit_log_screen.py`, owner-only,
"سجل العمليات"):

- **Filters**: from-date/to-date (default: last 30 days to today, Cairo
  local dates), user (dropdown of all users, including inactive),
  action (dropdown of `audit_repo.distinct_actions`, labeled via
  `label_for_action`), severity (info/warning/critical/all), and a free-text
  search box matched against `summary_ar`, `details`, `action`, `user_name`
  (`LIKE` on each).
- **Pagination**: `PAGE_SIZE = 50` rows per page, with prev/next buttons
  and a "page X of Y" label — explicitly chosen over loading everything
  because "a mature cafe's audit_log can reach six figures of rows... and
  loading all of them into one QTableWidget would freeze a weak Windows 7
  PC" (module docstring).
- **Table columns**: time (Cairo local), user, action (labeled), entity
  (`"{type} #{id}"`), summary, severity. A `critical`-severity row is
  visually marked as danger (`mark_as_danger`).
- **Row double-click** → opens `AuditDetailDialog` (read-only: time, date,
  user, action, entity, severity, summary, and the full pretty-printed
  `details_json`, or "no details" placeholder if none was recorded).
- **Export** (CSV/XLSX via `ExportPanel`): re-runs the *same* filters but
  fetches **every** matching row (not just the current page), via
  `_prepare_export_entries` running synchronously on the main thread
  before the background export worker starts — explicitly because "a
  backup/review export must be complete" (module docstring).

### 3.4 Diagrams

**Shift lifecycle:**

```mermaid
stateDiagram-v2
    [*] --> NoShift
    NoShift --> Open: open_shift()\n(audit: shift_opened)
    Open --> NoShift: close_shift()\n(audit: shift_closed)
    Open --> Open: handover_shift()\n= close_shift() + open_shift()\n(audit: shift_closed, then shift_handover)
```

**Audited action path (e.g. attendance correction):**

```mermaid
flowchart LR
    UI["AttendancePanel._on_row_double_clicked()\n(QInputDialog asks for a reason)"] -->
    SVC["attendance_service.correct()"] -->
    REPO["attendance_repo.correct()\nUPDATE attendance SET ..."]
    SVC --> AUDIT["audit_service.log('attendance_corrected',\nseverity=WARNING, details={before, after, reason})"]
    AUDIT --> AREPO["audit_repo.record()\nINSERT INTO audit_log"]
    REPO --> DB[(sqlite3 derby.db)]
    AREPO --> DB
```

This same UI → service → `audit_service.log` → `audit_repo.record` → DB
shape is followed by every call site listed in §3.2.

## 4. Unconfirmed

- `payroll_service.add_advance/add_deduction/add_bonus` raise a plain
  `ValueError` for a non-positive amount, not an `EmployeeError` subclass;
  `PayrollPanel._add_line` does not catch any exception around this call,
  so it's unclear (without a runtime check) whether a non-positive amount
  can even reach this code path through the UI's `QSpinBox` (`range(1,
  1_000_000)` suggests it can't in practice), or whether an uncaught
  exception would surface as a crash if it did.
- The 8-hour standard workday used for daily-rate payroll
  (`payroll_service.build_sheet_line`) is hardcoded; there is no visible
  settings knob to change it, confirmed only by reading the one call site.
- `orders_service.py` audit entries (order void/cancel path, lines
  286–434) were located by grep but not read in full for this document —
  listed by action-code name only, from `action_labels.py` and the grep
  context, not from reading `orders_service.py` itself.
- `reports/report_service.py`'s treatment of PlayStation hours, profit,
  etc. (referenced in `CLAUDE.md`) was not re-verified here; this document
  only covers employees/shifts/audit as scoped.
- Whether `shifts_repo.list_open_shifts_opened_before` (used by a
  dashboard warning, per its own docstring) is itself surfaced anywhere in
  the employees/shifts screens covered here was not traced — it appears to
  be a dashboard-only consumer, outside this document's scope.
