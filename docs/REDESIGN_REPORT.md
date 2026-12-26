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
