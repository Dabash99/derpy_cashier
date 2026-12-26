# Figma "YK" redesign -- final report (branch `redesign`)

UI layer only: no DB schema, services, migrations or flows were changed.
Final state: **1349 passed, 1 skipped**, `ruff check .` clean.

## Commits
| Commit | Content |
|---|---|
| bad7244 / cd4ed09 | Figma tokens, Cairo-only fonts, component QSS, icon renderer |
| 5820ff8 | Login (PIN keypad) |
| b9d128a | Shell / sidebar (15 owner, 9 cashier items) |
| 156e320 | Home + StripCard / StatTile / Banner / Badge |
| ae8d8a6 | Closing + prepaid banners, POS |
| eb8e03f | Tables + PlayStation (TableCard, TakeawayCard, DeviceCard) |
| e80fddf | Sales log, Figma table style, LabeledField, Select arrow |
| 87d826d | Drawer, Supplies, Customers, Shifts, Inventory, Menu, EmptyState, chip checkbox |
| fc5f011 | Expenses, Reports, Audit log, Settings ("التنبيه والقفل" card) |
| 4e98931 | Tab pages (management panels), dialog spacing, Payment dialog |
| dbb9613 | Toast, LoadingSkeleton, BRAND.md note |

## Decisions / deviations (see the chat report for the full list)
* Settings "التنبيه والقفل": all five controls have existing keys
  (`ps_prewarn_minutes`, `ps_alarm_repeat_seconds`, `ps_alarm_sound`
  (+test/stop), `ps_alarm_volume`, `auto_lock_minutes`) -- nothing hidden.
* Figma's duplicated sound select / test / stop controls in the first
  settings card are shown once (in the alert card).
* Tables are start-aligned (header and cells); `centered_item` no longer centres.
* Buttons are 40px (QSS min-height is the content box, so the base rule
  subtracts the border).
* Cashier `C/Drawer` shows "مراجعة البضاعة" in Figma; the existing
  owner-only permission is kept, so the cashier does not see it.

## Final round
Compared against Figma screenshots (not metadata): P/Discount, P/Cancel order,
P/Start PS session, P/Move invoice, P/Add expense, P/Drawer movement,
C/Tables (incl. EmptyOrder and TakeawayCard), T/Settings -- Users.
Fixed: dialog heading (from the window title), labels above fields in every
QFormLayout dialog, footer buttons pinned to the start edge with
primary/secondary roles; Users tab rebuilt as a card with labelled fields;
Menu row actions are now small buttons inside each row (same handlers, they
select the row first); Toast is placed bottom-left (the right corner is the
RTL sidebar) -- verified in a real MainWindow; dense buttons use 8px padding.
Not fetched (pattern-verified only): P/Add product, P/Cancel invoice,
P/New inventory item, P/Lock confirm, the other eight C/ screens (structure
checked from metadata), the other T/U tab pages, Reports monthly/custom.
Toast and LoadingSkeleton are intentionally not wired into any flow.
Suite: 1349 passed, 1 skipped; ruff clean.

## Follow-up (after 051c1e1)
* Every dialog confirm/save/close button is Primary (amber), with or without a
  cancel button: explicit `variant=primary` on the plain-button dialogs
  (expense save, recurring confirm, CSV import, PS adjust-start, PS prepaid
  confirm, discount apply, the OK/close buttons of the viewer dialogs) and the
  dialog filter does it for `QDialogButtonBox` accept-role buttons. Destructive
  confirms (restore, refund, go-live cleanup) stay danger on purpose.
* Menu product names (Arabic and English columns) carry the full name as a tooltip.

## Not compared against a Figma screenshot
* Pop-ups: P/Add product, P/Cancel invoice, P/New inventory item, P/Lock confirm.
* Cashier screens: C/Home, C/POS (compared earlier), C/PlayStation, C/Sales log,
  C/Drawer, C/Supplies, C/Customers, C/Shifts (structure checked from metadata only).
* Tab pages: T/Shifts (history, attendance, employees, payroll), T/Settings
  (updates, backup/closing, discounts/alerts, about, advanced), U/Reports
  (monthly, custom), U/Expenses (types, recurring), U/Inventory (purchases,
  suppliers), U/Menu add-ons, U/PlayStation and U/Tables management.
* Takeaway/EmptyOrder were compared against C/Tables only.
Suite: 1349 passed, 1 skipped; ruff clean.
