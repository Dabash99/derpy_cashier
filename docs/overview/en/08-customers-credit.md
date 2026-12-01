# Customers and آجل (Credit) Sales

This document covers `derby/features/customers/` — the customer directory,
credit ("آجل") sales, customer payments, and account statements — plus the
underlying `customers_repo.py` and `customer_ledger_repo.py` repositories.

## Table of Contents
- [1. Customers screen](#1-customers-screen-derbyfeaturescustomerscustomers_screenpy)
- [2. Customer service](#2-customer-service-derbyfeaturescustomerscustomer_servicepy)
- [3. Customer ledger](#3-customer-ledger-derbycoredbcustomer_ledger_repopy)
- [4. Customer statement](#4-customer-statement--customerstatementdialog)
- [5. Diagram — credit-sale lifecycle](#5-diagram--credit-sale-lifecycle)
- [6. Unconfirmed](#6-unconfirmed)

## 1. Customers screen (`derby/features/customers/customers_screen.py`)

`CustomersScreen` ("العملاء") shows one row per customer with: name,
phone, running balance (`customer_service.balance_piasters`), last
activity date (`customer_ledger_repo.last_activity_at`, Cairo local date),
and an overdue flag (`!`, `customer_service.is_overdue`, visually marked
as danger via `mark_as_danger`).

A customer record is created with: name (required), phone (optional), and
a credit limit (EGP spin box, converted to piasters, `0` stored as
`None`/no limit if the box is left at 0 — `self._limit_input.value() * 100
or None`). There is no inline edit form on this screen itself (unlike
`EmployeesPanel`) — only create, deactivate/reactivate, and the
sub-dialogs described below. `notes` and editing an existing customer's
name/phone/limit are only reachable through
`customer_service.update_customer`, which this screen does not call (see
Unconfirmed).

**Buttons / actions:**

- "إضافة" (add) → `_on_add` → `customer_service.create_customer`.
- "كشف حساب" (statement) → `_on_statement` → opens
  `CustomerStatementDialog` for the selected customer.
- "تسجيل دفعة (نقدي)" / "تسجيل دفعة (إنستاباي)" (record payment, cash /
  InstaPay) → `_on_record_payment(method)` → parses the amount typed in
  `_payment_amount_input` (`parse_egp_input`) and calls
  `customer_service.record_payment`.
- "تذكير واتساب" (WhatsApp reminder) → `_on_reminder` → builds a
  balance-reminder message and hands it to
  `derby/core/integrations/whatsapp.py:open_report` using the configured
  method (`whatsapp_method` setting, default `METHOD_DESKTOP`) — this is
  the user-initiated WhatsApp hand-off allowed by `CLAUDE.md`'s
  networking rule, never an HTTP request made by this process.
- "تعطيل"/"تفعيل" (deactivate/reactivate) → `_on_toggle_active` →
  `customer_service.set_active`.

All four action buttons other than add/search are disabled until a row is
selected (`_set_selection_actions_enabled`).

## 2. Customer service (`derby/features/customers/customer_service.py`)

### 2.1 CRUD

- `create_customer` — validates name (`NameRequiredError` if blank),
  inserts, audits `customer_created` with `name` and
  `credit_limit_piasters`.
- `update_customer` — same name validation, audits `customer_updated`.
  (Reachable in code but not wired to any button in `customers_screen.py`
  as read — see Unconfirmed.)
- `set_active` — audits `customer_deactivated` (deactivating) or
  `customer_updated` (reactivating). Unlike
  `employee_service.set_active`, this does not vary audit severity by
  direction (both are default `SEVERITY_INFO`).
- `balance_piasters` / `is_overdue` — thin wrappers:
  `balance_piasters` = `customer_ledger_repo.balance_for_customer`
  (`SUM(amount_piasters)` for that customer — see sign convention below).
  `is_overdue(conn, customer_id, overdue_days, today)` — `False` if
  balance ≤ 0, else compares `today` against the customer's most recent
  **charge**'s `business_date` (`last_charge_business_date`); overdue if
  that charge is older than `overdue_days` (setting
  `customer_overdue_days`, default `14`).

### 2.2 Credit sale (`customer_service.credit_sale`,
`derby/features/customers/customer_service.py:115`)

A credit sale is modeled as an ordinary **paid order** with
`payment_method` left `NULL` and `customer_id` set (via
`orders_repo.mark_order_paid_on_credit`) — per the module docstring, it
"counts as revenue" (reports' payment-methods loop treats
`customer_id IS NOT NULL` as the `credit` bucket) **and** an open
receivable in `customer_ledger`, but it never touches the physical cash
drawer.

Steps:
1. Validate the order is still `"open"`, the PS device (if any) has no
   running session, and (if `require_open_shift` is set) a shift is open.
2. If the requesting user is a cashier and the `cashiers_may_sell_on_credit`
   setting is off, raise `CreditNotAllowedError`.
3. Resolve the customer's credit limit — their own
   `credit_limit_piasters`, or the global
   `default_customer_credit_limit_piasters` setting if unset (`0` = no
   limit). Compute `projected_balance = current_balance +
   order["total_piasters"]`.
4. If `limit > 0 and projected_balance > limit` (`exceeded_limit`), the
   sale requires owner approval — `owner_approval.resolve_approver` (this
   is what drives the "ask for owner PIN" retry loop in
   `CreditSaleDialog._attempt`, below).
5. In one transaction: assign the next invoice number, mark the order
   paid-on-credit, apply stock deductions
   (`stock_service.apply_sale_deductions`), then append a `TYPE_CHARGE`
   ledger entry for the order's total. Commits atomically; any exception
   rolls the whole thing back.
6. Audits `credit_sale` (severity `WARNING` if the limit was exceeded,
   else `INFO`) with `order_id`, `amount_piasters`, `projected_balance_piasters`,
   `limit_piasters`, `exceeded_limit`, `approved_by`. If the limit was
   exceeded, a **second**, separate entry `credit_limit_exceeded_approved`
   is also logged (always `WARNING`).

### 2.3 `CreditSaleDialog` (`derby/features/customers/credit_sale_dialog.py`)

Opened from the payment dialog (not shown in files read for this
document). Lets the cashier pick an existing customer, or quickly add one
inline (name + phone → "عميل جديد" → `customer_service.create_customer`,
then auto-selects it). Confirm button → `_on_confirm` → `_attempt(None)`.

`_attempt` calls `customer_service.credit_sale`; if it raises
`WrongApprovalPinError`/`ApprovalLockedOutError` **and no PIN was supplied
yet**, it opens the shared owner-PIN prompt (`ask_for_owner_pin`, the same
reusable dialog the discount-approval flow uses) and retries once with the
entered PIN. A `CreditNotAllowedError` shows a fixed "cashier not allowed"
message; any other `CustomerError` shows its message directly. On success,
`self.paid_order` is set and the dialog is accepted.

### 2.4 Voiding a credit sale — `reverse_credit_sale_on_void`

Called from `orders_service.void()` (not read in full for this document —
confirmed by its own docstring and the import graph). A no-op unless the
voided order actually had `customer_id` set. If it did, it appends a
`TYPE_REVERSAL` ledger entry for `-order["total_piasters"]` — **never**
edits or deletes the original charge row, the same append-only discipline
used by `drawer_entries`. The audit log action for this exists as
`credit_sale_void_reversed` in `action_labels.py`; this function itself
does not call `audit_service.log` directly, but `orders_service.void()`
does, right after calling this function (line 424-429) — confirmed, see
§6.

### 2.5 Customer payments — `customer_service.record_payment`

Amount must be positive (`InvalidAmountError` otherwise). In one
transaction:
1. Append a `TYPE_PAYMENT` ledger entry for `-amount_piasters` (negative —
   payments reduce the balance owed).
2. If `payment_method == "cash"`, also append a drawer entry of type
   `TYPE_CUSTOMER_PAYMENT_CASH` (`drawer_repo.create_extra_entry`) tagged
   to the currently open shift if any — this is how a cash customer
   payment puts real cash in the drawer **without** affecting revenue
   (per the module docstring: "a cash CUSTOMER PAYMENT... does not change
   revenue, but it does put real cash in the drawer").
3. Commits atomically (rolls back both writes together on any failure).
4. Audits `customer_payment_recorded` with `amount_piasters`,
   `payment_method`, `note`.

## 3. Customer ledger (`derby/core/db/customer_ledger_repo.py`)

Table `customer_ledger`: `customer_id`, `business_date`, `entry_type`
(`charge` / `payment` / `adjustment` / `reversal`), `amount_piasters`,
`order_id`, `payment_method`, `user_id`, `note`, `created_at_utc`.
**Append-only by convention** (module docstring: "no code path ever
UPDATEs or DELETEs a row; a correction is always a new 'reversal'/
'adjustment' row").

**Sign convention:**
- `charge` — stored **positive** (increases what the customer owes).
- `payment` and `reversal` — stored **negative** (reduce it).
- `adjustment` — whatever signed amount an owner enters directly (no
  caller for this was found in the files read for this document — see
  Unconfirmed).

A customer's balance is always just `SUM(amount_piasters)` across their
ledger rows (`balance_for_customer`) — there is no separately-stored
running balance column to keep in sync.

`total_outstanding` (used presumably by a dashboard/report, not traced
here) sums only customers whose **individual** balance is positive — a
customer who has overpaid (negative balance) can never offset another
customer's receivable in that total.

## 4. Customer statement — `CustomerStatementDialog`
(`derby/features/customers/customer_statement_dialog.py`)

"كشف حساب" — read-only dialog listing every `customer_ledger` row for one
customer, oldest first (`list_for_customer`, `ORDER BY created_at_utc,
id`), each row showing: date (Cairo local), entry type (labeled via
`_TYPE_LABELS`), amount, and a **running balance** computed client-side by
accumulating `amount_piasters` row by row as the dialog renders the table
(`running_balance += entry["amount_piasters"]`) — not read from any
precomputed column. This is the only place in the files read for this
document where the running-balance-as-displayed is actually built; it
relies entirely on the sign convention in §3.

## 5. Diagram — credit-sale lifecycle

```mermaid
flowchart TD
    A["Cashier takes payment on an open order\n→ CreditSaleDialog"] --> B{"Pick or\ncreate customer"}
    B --> C["Confirm → customer_service.credit_sale()"]
    C --> D{"projected_balance > limit?"}
    D -- "no" --> E["mark_order_paid_on_credit()\n+ stock deductions\n+ ledger TYPE_CHARGE (+amount)"]
    D -- "yes" --> F["owner_approval.resolve_approver()\n(CreditSaleDialog prompts for owner PIN)"]
    F --> E
    E --> G["audit: credit_sale\n(WARNING if limit exceeded)"]
    D -- "yes" --> H["audit: credit_limit_exceeded_approved"]
    G --> I[("customer_ledger\nrunning balance = SUM(amount_piasters)")]

    I --> J["Later: customers_screen 'تسجيل دفعة'\n→ customer_service.record_payment()"]
    J --> K["ledger TYPE_PAYMENT (-amount)"]
    J --> L{"payment_method == cash?"}
    L -- "yes" --> M["drawer TYPE_CUSTOMER_PAYMENT_CASH\n(+amount in drawer, no revenue effect)"]
    K --> N["audit: customer_payment_recorded"]
    K --> I

    I --> O["CustomerStatementDialog / كشف حساب\nlists every ledger row, oldest first,\nrunning balance accumulated on screen"]

    P["Order voided → orders_service.void()"] --> Q{"order.customer_id set?"}
    Q -- "yes" --> R["reverse_credit_sale_on_void()\nledger TYPE_REVERSAL (-amount)"]
    R --> I
```

## 6. Unconfirmed

- **CONFIRMED BUG (missing feature)**: `customer_service.update_customer`
  exists, is fully wired at the service layer, and is audited
  (`customer_updated`) — but a repo-wide grep found **no caller
  anywhere** in `derby/`. The screen only supports create,
  deactivate/reactivate, statement, payment, and WhatsApp reminder;
  there is no edit UI for an existing customer's name/phone/credit
  limit anywhere in the app. See `16-review-notes.md`.
- No caller for `customer_ledger_repo.TYPE_ADJUSTMENT` was found among the
  files read (`customer_service.py`, `customers_screen.py`,
  `credit_sale_dialog.py`, `customer_statement_dialog.py`). It may be used
  by a settings/admin screen outside this document's scope.
- Resolved: `reverse_credit_sale_on_void` itself does not call
  `audit_service.log`, but the `credit_sale_void_reversed` audit action
  **is** written — by the caller, `orders_service.void()` (line
  424-429), right after it calls `reverse_credit_sale_on_void`.
- `derby/core/db/customer_ledger_repo.ledger_entries_between` has no
  traced caller in the files read here (likely a reports-feature
  consumer, out of scope).
- The exact UI entry point that opens `CreditSaleDialog` (presumably a
  "آجل" button in the payment dialog, `derby/features/pos/...`) was not
  read for this document — confirmed only by the dialog's own docstring
  and import of `derby.features.pos.owner_pin_prompt`.
