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

## Polish round (beyond Figma -- deliberate improvements)
Before/after screenshots are in `build/preview/` (`*_before.png`, `*_after.png`; not committed).

1. **Menu / products tab** -- product thumbnails (44px, 8px corners, fixed
   action-light placeholder when there is no photo), every row 56px whatever
   buttons it has, actions column wide enough for the four buttons (270px),
   price/status/review fixed width, names take the rest (full name in a tooltip).
2. **Menu / add-ons tab** -- lists capped at a sensible height, each column's
   form sits in a white card (24px padding, LabeledField fields), one row of
   equal buttons (save / add / deactivate [/ recipe]) plus a small danger
   delete; the whole page scrolls instead of squeezing.
3. **Cashier chooser** -- TableCards (free / busy) in 3 equal columns and the
   "طلب جديد" takeaway panel, same components as the Tables screen. Clicking a
   card calls the same `_on_start_table`. Busy tables are listed too (before,
   only free ones were) because `open_table` already opens an existing order.
   The takeaway panel has an optional name field (the existing `label`
   argument of `start_takeaway_pending`). The table name "ترابيزه 4" comes
   from the user's data, not from a static string, so it is left as is.
4. **Reports** -- one row with the date field(s) + export buttons; seven
   tiles in one row (there are seven figures, so no orphan row); sections in
   two-column cards (payment | PlayStation, top items | by category,
   expenses, profit pair); "بالكمية/بالقيمة" sits in the top-items card title;
   empty sections show one small "no data" line; per-day table is collapsible
   (closed when it has more than 7 rows); tables inside cards have no second border.
5. **Settings** -- control inventory before/after (button/checkbox/input/...
   counts per tab): general 14->15, backup 21->22 (only the new "تراجع"
   buttons), every other tab unchanged. General and Backup tabs: cards with a
   title + one-line description, fixed-width (FIELD_WIDTH) fields in two
   columns, toggles with a short explanation, sticky bottom bar
   "حفظ" (primary) / "تراجع" enabled only after a change (saving still goes
   through the same `_on_save`; both tabs were already explicit-save, nothing
   became instant). Restore-backup moved to a "منطقة حساسة" card (danger
   button, same confirmation); the go-live cleanup tab is the same kind of
   card. Refund (PlayStation prepaid) is not a settings control, so it was not
   moved. Users, updates, discounts/alerts, about are wrapped in cards.
   Disabled primary/secondary/danger buttons now look disabled.
6. **Home** -- hourly chart: only the CURRENT hour is amber (and only when
   viewing today; the old "peak hour" highlight is gone), the stuck tooltip
   was a missing leave-event, the labels have room (fixed chart height), the
   chart is in a full-width card; top items use the same BarRow as the other
   two; the three lists are equal cards in one row; scrollbar gap added.
   Test change: `test_ui_sweep` now ignores labels clipped out by a scroll area
   that ends above the window edge (visibleRegion), needed by the sticky bar.

## Menu products table -- column widths from the data
Widths are now computed, not guessed: names = longest real name (QFontMetrics, 14px font) + 8px cell padding x2 + 16px extra (Arabic 178px, English 184px for "آيس أمريكان كوفي حليب" / "Iced American Coffee Milk"); actions = measured dense buttons (edit + longest toggle + confirm price + delete) + 3 gaps + margins = 326px. Everything is fixed and recomputed on resize / data change; image and review shrink to 64px first.
At 1366x768 (with the sidebar) the table has 820px and needs 984px, so a horizontal scrollbar remains (164px short); names and actions were NOT reduced. Ways to close the gap (not done, need a decision): fold the review badge into the status column (-64px) and/or move the categories card above the table (+256px).
* Menu: the categories card is now a 56px strip above the products table (title, one scrollable row of chips, "إدارة الأقسام" toggle revealing the unchanged add/rename/move/delete controls); the table gets the full width (1076px viewport, 1036px of columns: no horizontal scroll at 1366x768) and the actions column includes the cell padding so all four buttons show in full.
* Menu: category chips are drawn by a delegate with the Figma Chip look (rounded, 32px, amber fill when selected, white + light border otherwise) and "إدارة الأقسام" is a chip too (checked = amber); the checkbox chips lost their leftover indicator square; the review column shows only the warning icon (full text "السعر يحتاج مراجعة" as tooltip); the PlayStation match price-mode toggles use the same chip style.
