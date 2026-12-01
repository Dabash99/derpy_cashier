# Cash Drawer and Expenses

Covers الخزنة (the cash drawer screen/ledger) and المصروفات (expenses:
categories, recurring templates, receipts).

Money is always an integer number of piasters (`CLAUDE.md` §Conventions).
Both ledgers are **append-only** — a correction is always a new row, never
an edit/delete of a past one (`drawer_repo.py:1-7`, `expenses_repo.py:1-8`).

## Table of Contents
- [Cash drawer (الخزنة)](#cash-drawer-الخزنة)
- [Expenses (المصروفات)](#expenses-المصروفات)
- [Diagrams](#diagrams)
- [Unconfirmed](#unconfirmed)

## Cash drawer (الخزنة)

### Movement types

`drawer_repo` (`drawer_repo.py:16-23`) defines the constrained
`entry_type` set for the main `drawer_entries` table:

| Type | Constant | Sign | Written from |
|---|---|---|---|
| Opening balance | `TYPE_OPENING` | `+` (the opening amount itself) | `drawer_service.open_drawer` |
| Cash sale | `TYPE_SALE_CASH` | `+total_piasters` | `orders_service.pay()`, only when `payment_method == "cash"` (`orders_service.py:378-385`) — InstaPay never touches the drawer |
| Expense paid | `TYPE_EXPENSE` | `-amount_piasters` (reversed to `+amount_piasters` when voided) | `expenses_service.create_expense` / `void_expense` / `replace_expense` |
| Purchase paid | `TYPE_PURCHASE` | `-total_cost_piasters` | `stock_service._file_purchase_expense` (inventory purchases marked paid) |
| Manual deposit | `TYPE_DEPOSIT` | `+amount` | `drawer_service.record_deposit` |
| Manual withdrawal | `TYPE_WITHDRAWAL` | `-amount` | `drawer_service.record_withdrawal` |
| Cash refund | `TYPE_REFUND` | `-amount` | `drawer_service.record_cash_refund` |
| Count adjustment | `TYPE_COUNT_ADJUSTMENT` | `counted − expected` (either sign) | `drawer_service.record_count`, only if the difference is nonzero and the caller opted in |

A second, parallel table `extra_drawer_entries`
(`drawer_repo.py:136-193`) exists for entry types the `drawer_entries`
CHECK constraint doesn't allow — currently only
`TYPE_CUSTOMER_PAYMENT_CASH` (a cash payment against customer credit).
It is UNIONed into the balance **by timestamp**, not by id, since the two
tables' ids aren't comparable (`drawer_service.py:28-47` docstring).

### Expected ("live") balance formula

`drawer_service.expected_cash_piasters` (`drawer_service.py:28-47`):

```
opening = most recent LIVE (is_historical = 0) 'opening' entry
if opening is None: return None   # drawer never opened -> caller must prompt for an opening balance
live_total  = SUM(amount_delta_piasters) over drawer_entries
              WHERE is_historical = 0 AND id >= opening.id
extra_total = SUM(amount_delta_piasters) over extra_drawer_entries
              WHERE created_at_utc >= opening.created_at_utc
expected = live_total + extra_total
```

A historical/backfilled `opening` row (from the Phase 9 migration
backfill) is deliberately excluded from `get_last_opening_entry`
(only `is_historical = 0` rows qualify) — upgrading from an earlier
phase must not suddenly claim the cafe's entire lifetime cash sales are
"in the drawer right now" (`drawer_repo.py:50-56` comment).

### Physical count and the "expected vs counted" difference

`drawer_service.record_count` (`drawer_service.py:123-155`):

1. Requires a drawer already opened (`expected_cash_piasters` must not be
   `None`, else raises `OpeningBalanceRequiredError`).
2. Stores a `drawer_counts` row: `expected_piasters`, `counted_piasters`,
   `difference_piasters = counted − expected` (computed in
   `drawer_repo.create_count`, `drawer_repo.py:91-109`), and an optional
   JSON blob of denomination counts.
3. If `record_adjustment` is true (the default, and the only path the UI
   uses) **and** the difference is nonzero, inserts a `TYPE_COUNT_ADJUSTMENT`
   entry for exactly that difference — "the count itself never
   edits/removes anything... every correction here is a new row"
   (`drawer_service.py:1-11`). This is how the running expected balance
   is kept matching physical reality going forward without ever
   rewriting the ledger.
4. `DrawerCountDialog` (`drawer_dialogs.py:110-180`) shows the result as
   "فائض" (surplus, difference > 0), "عجز" (shortage, difference < 0), or
   exact match.

### Drawer screen (`DrawerScreen`) — buttons and layout

`derby/features/inventory/drawer_screen.py:53` (`DrawerScreen`):

- **"فتح الدرج" (Open drawer)** → `OpenDrawerDialog`
  (`drawer_dialogs.py:18-50`): one amount field (`≥ 0`) →
  `drawer_service.open_drawer`.
- **"إيداع" (Deposit)** → `DepositDialog`, a `_CashMovementDialog`
  (`drawer_dialogs.py:53-107`) with amount (`> 0`) + a *required* note →
  `drawer_service.record_deposit`.
- **"سحب" (Withdrawal)** → `WithdrawalDialog`, same shape →
  `drawer_service.record_withdrawal`.
- **"جرد الدرج" (Count drawer)** → `DrawerCountDialog`: shows expected
  cash, a per-denomination breakdown (200/100/50/20/10/5/1 EGP notes,
  `DENOMINATIONS_EGP`) that auto-sums into the counted total field (or it
  can be typed directly), then `drawer_service.record_count`.
  Deposit/Withdrawal/Count buttons are disabled until the drawer has an
  opening balance (`reload`, `drawer_screen.py:185-199`).
- **Ledger table**: every `drawer_entries` row, newest first, with
  localized (Cairo-time) timestamp, Arabic entry-type label
  (`_ENTRY_TYPE_LABELS`, `drawer_screen.py:41-50`), amount, user, note.
- **Count history table**: filterable by user, columns time/user/
  expected/counted.
- **Export panel**: CSV/XLSX of both the ledger and count history
  (`export_drawer_csv`/`export_drawer_xlsx`).
- **"مراجعة البضاعة" (Goods review)** section — visible only if
  `permissions.view_goods_review(user["role"])` is true (owner-only;
  `_is_owner`, `drawer_screen.py:58`): stock value
  (`stock_service.stock_value_piasters`), count of low-stock items
  (`stock_items_repo.list_low_stock`), count of negative-stock items,
  total owed to unpaid suppliers (`Σ total_cost_piasters` over unpaid
  purchases), and a summary:
  `total = expected_cash + stock_value − unpaid_suppliers_total`
  (`_reload_goods_review`, `drawer_screen.py:227-242`) — a rough
  "what the business is worth right now in cash + goods − debts" figure,
  distinct from the Reports feature's profit definition.

## Expenses (المصروفات)

### Categories

`expense_categories_repo` + `ExpenseCategoriesPanel`
(`expense_categories_panel.py:28`), owner-only tab inside the Expenses
screen: add, rename, reorder (`move_category`, swaps `sort_order` with a
neighbor), and deactivate/reactivate. **Deactivating a category still in
use is allowed on purpose** — it only hides it from new entries; past
expenses keep pointing at it and still display normally
(`expense_categories_repo.py:1-6` docstring).

Two categories are referenced by name from code rather than by a fixed
id: `"مشتريات"` (stock purchases, `stock_service.SUPPLIES_EXPENSE_CATEGORY_NAME`,
auto-created if missing) and `"أدوات شغل"` (the default pick in
`ConvertToExpenseDialog`, `supply_dialogs.py:16`, used only if present —
no auto-create).

### Creating / editing an expense

`ExpenseDialog` (`expense_dialog.py:38`), two modes sharing one form —
add (no existing expense) or void+replace (existing expense passed in):

Fields: category (combo, active categories, plus the current one if it
was deactivated since), amount (parsed via
`derby/features/menu/price_parsing.parse_product_price`), date (ISO text
field), description, and — replace mode only — a *required* void reason.
Receipt: "اختيار" (choose, file picker filtered to
`*.png *.jpg *.jpeg *.bmp`) / "إزالة" (remove) buttons.

Validation (`expenses_service.create_expense`, `expenses_service.py:50-87`):
- `amount_piasters` must be `> 0` → `InvalidAmountError`.
- `expense_date` cannot be after today's *business* date (`today_business_date`,
  using the same `business_date()` + `business_close_time` rule as
  orders/inventory) → `FutureDateError`.
- A chosen receipt that isn't a readable image → `InvalidReceiptImageError`
  (raised from `receipts.save_receipt_image`).

On success: inserts the `expenses` row, then a `drawer_repo` entry of
type `TYPE_EXPENSE` for `-amount_piasters` — **except** an expense filed
automatically by a paid stock purchase, which bypasses `create_expense`
entirely and records its own drawer entry in
`stock_service._file_purchase_expense`, so purchases are never
double-counted through this path (`expenses_service.py:71-78` comment).

"Editing" is never an UPDATE: **void+replace**
(`expenses_service.replace_expense`, `expenses_service.py:113-159`) voids
the old row (reason required) and inserts a new one linked via
`replaced_by_id`, atomically — two drawer entries result: `-new_amount`
for the replacement and `+old_amount` (reversal) for the voided original.
**Void only** (`void_expense`, `expenses_service.py:90-110`) just reverses
the original's drawer entry with `+amount_piasters` and marks it void,
with no replacement.

### Recurring expenses — "due" computation

Templates (`recurring_expenses` table, `recurring_expenses_repo.py`):
category, name, amount, `day_of_month`, active flag,
`last_generated_month` (a `"YYYY-MM"` string marking the last month this
template was either confirmed or explicitly skipped).

`expenses_service.due_templates_for_month` (`expenses_service.py:172-183`):

```
for each ACTIVE template:
    if template.last_generated_month == this "YYYY-MM": skip (already handled this month)
    due_day = min(template.day_of_month, last_day_of_this_month)   # clamps e.g. 31 in Feb to 28/29
    if today.day >= due_day: it is due
```

`RecurringManagementPanel` (`recurring_management_panel.py:34`,
owner-only tab): add/edit a template's name, category, amount, day of
month; toggle active. **This panel never creates an actual expense** —
only the due-this-month prompt does (`recurring_management_panel.py:1-4`
docstring).

`RecurringDueDialog` (`recurring_due_dialog.py:22`): shown automatically
when `ExpensesScreen` is opened if anything is due
(`check_recurring_due`, `expenses_screen.py:212-217`, also re-openable
manually via a "مستحقات" button with `force=True`). One row per due
template, amount pre-filled but editable (bills vary):
- **"تأكيد" (confirm)** → `expenses_service.confirm_recurring`
  (`expenses_service.py:186-197`): creates a real expense (same validation
  as `create_expense`) linked via `recurring_id`, then stamps
  `last_generated_month` for that template to this month.
- **"تجاهل" (skip)** → `expenses_service.skip_recurring`
  (`expenses_service.py:200-203`): stamps `last_generated_month` to this
  month with no expense created, and logs `recurring_skipped`.

Confirming/skipping never prompts again for that template in that same
month.

### Receipts — storage and format

`derby/features/expenses/receipts.py`, same approach as menu product
images (`derby/features/menu/images.py`), different folder/size:

- Folder: `app_data_dir()/receipts` (i.e. `%APPDATA%\Derby\receipts`,
  via `derby/core/utils/paths.py`), with a `thumbs/` subfolder
  (`receipts_dir`/`thumbs_dir`, `receipts.py:28-37`). This is one of the
  two on-disk folders (alongside `images`) that backups must include per
  `CLAUDE.md` §Backups.
- `save_receipt_image(source_path)` (`receipts.py:49-67`): loads the file
  as a `QImage`; raises `InvalidImageError` if unreadable. Generates a
  **new random filename** (`uuid4().hex + ".jpg"`) — the original file
  name is never trusted/kept. Saves two JPGs at quality 85
  (`JPEG_QUALITY = 85`): a full copy scaled down (longest side only) to
  at most 1600px (`FULL_IMAGE_MAX_DIMENSION`), and a thumbnail scaled to
  at most 160px (`THUMBNAIL_MAX_DIMENSION`).
- `load_thumbnail_pixmap`/`load_full_pixmap` read back from those
  folders; thumbnails are cached in-memory (`_thumbnail_cache`, capped at
  64 items, `receipts.py:20-21,84-86`).
- `ReceiptViewerDialog` (`receipt_viewer_dialog.py:12`) shows the
  full-size pixmap (not the thumbnail) for the currently selected expense
  row, opened via the "عرض الإيصال" (view receipt) button on
  `ExpensesScreen`.

### Expenses screen — totals and filters

`ExpensesScreen` (`expenses_screen.py:49`): month filter (text field,
`YYYY-MM`) + category filter combo; table columns date/category/
description/amount/has-receipt/status (active or void). Buttons: add,
void/replace (acts on the selected row, only if it's active), view
receipt, and a "مستحقات" button to re-open the recurring-due dialog on
demand. A totals label sums `amount_piasters` over **active-only**
expenses in the filtered month (`_update_totals`, `expenses_screen.py:180-183`)
— void rows are excluded from the total but still listed with a status
tag. Export panel exports exactly the rows currently shown
(`self._rows_by_table_row`).

## Diagrams

### Recording a cash movement / expense

```mermaid
flowchart TD
    subgraph Drawer movements
        A1[Open drawer] --> D1[drawer_service.open_drawer\nTYPE_OPENING, +amount]
        A2[Deposit] --> D2[drawer_service.record_deposit\nTYPE_DEPOSIT, +amount, note required]
        A3[Withdrawal] --> D3[drawer_service.record_withdrawal\nTYPE_WITHDRAWAL, -amount, note required]
        A4[Cash sale at checkout] --> D4[orders_service.pay\nTYPE_SALE_CASH, +total, cash only]
        A5[Cash refund] --> D5[drawer_service.record_cash_refund\nTYPE_REFUND, -amount, note required]
        A6[Drawer count] --> D6{difference != 0?}
        D6 -->|yes, adjustment opted in| D7[TYPE_COUNT_ADJUSTMENT, +/- difference]
        D6 -->|no| D8[drawer_counts row only, no ledger entry]
    end
    subgraph Expense flow
        B1[Add expense] --> E1[expenses_service.create_expense]
        E1 --> E2[expenses row inserted, status=active]
        E2 --> E3[drawer_repo TYPE_EXPENSE, -amount]
        B2[Void expense] --> E4[expenses_repo.void_expense\n+ drawer_repo TYPE_EXPENSE, +old_amount reversal]
        B3[Void + Replace] --> E5[create new expense row + TYPE_EXPENSE -new_amount\nvoid old row + TYPE_EXPENSE +old_amount]
    end
    D1 & D2 & D3 & D4 & D5 & D7 & E3 & E4 & E5 --> F[(drawer_entries ledger,\nappend-only)]
```

### Recurring-expense due/paid cycle

```mermaid
flowchart TD
    A[ExpensesScreen opened, or مستحقات button] --> B[expenses_service.due_templates_for_month]
    B --> C{Any template due?\nactive AND last_generated_month != this month\nAND today.day >= clamped day_of_month}
    C -->|none due and not forced| Z[No dialog]
    C -->|due, or forced| D[RecurringDueDialog: one row per due template]
    D --> E{Owner action per row}
    E -->|تأكيد confirm, amount editable| F[expenses_service.confirm_recurring]
    F --> F1[create_expense linked via recurring_id]
    F --> F2[set_last_generated_month = this month]
    E -->|تجاهل skip| G[expenses_service.skip_recurring]
    G --> G1[set_last_generated_month = this month, no expense created]
    F2 & G1 --> H[Template will not be offered again until next month's due day]
```

## Unconfirmed

- Exact column list/CHECK constraints for `drawer_entries`,
  `drawer_counts`, and `extra_drawer_entries` were inferred from
  repository code, not read directly from `derby/core/db/migrations.py`.
- `derby/features/shifts/shift_service.py` also reads
  `drawer_service.expected_cash_piasters` to populate shift reports
  (`shift_service.py:74,110,138`) — shift open/close balance mechanics
  themselves were not read in this pass, only the call sites.
- `derby/features/customers/` (customer credit) writes to
  `extra_drawer_entries` via `TYPE_CUSTOMER_PAYMENT_CASH`, found only by
  grep; `customer_service.py`'s own logic for when/how that happens was
  not read.
- `derby/features/menu/price_parsing.parse_product_price`'s exact
  accepted input format (used throughout expense/recurring/supply cost
  fields) was not opened.
- **CONFIRMED BUG (wrong money numbers)**: `drawer_service.record_cash_refund`
  has **zero callers anywhere in `derby/`** (repo-wide grep). In
  particular, `orders_service.void()` on a paid **cash** order reverses
  stock and (if applicable) the credit ledger, but never calls
  `record_cash_refund` or any equivalent — the original `TYPE_SALE_CASH`
  drawer entry is left standing with nothing offsetting it, so the
  drawer/shift "expected cash" total overstates reality by the voided
  amount. See `16-review-notes.md`.
