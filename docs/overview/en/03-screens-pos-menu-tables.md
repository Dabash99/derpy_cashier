# POS, Menu, and Tables Screens

This document covers the three core operational screens of Derby: the
Cashier/POS screen, the owner-only Menu screen, and the Tables screen.
Money values throughout are integer piasters (see
`derby/core/utils/money.py`, `CLAUDE.md`).

## Table of Contents

1. [POS (Cashier) Screen](#1-pos-cashier-screen)
2. [Menu Screen](#2-menu-screen)
3. [Tables Screen](#3-tables-screen)
4. [Flow Diagrams](#4-flow-diagrams)
   - 4.1 New invoice — takeaway
   - 4.2 New invoice — dine-in table
   - 4.3 New invoice — PlayStation device (POS-side linkage only)
   - 4.4 Adding / removing / editing a cart item
   - 4.5 Add-ons selection
   - 4.6 Transferring a bill (move_order_dialog.py)
   - 4.7 Payment (cash / InstaPay)
   - 4.8 Discount application + owner-approval gate
   - 4.9 Order cancellation + owner PIN gate
5. [Menu CSV Import/Export Flow](#5-menu-csv-importexport-flow)
6. [Unconfirmed / Incomplete Items](#6-unconfirmed--incomplete-items)

---

## 1. POS (Cashier) Screen

**File:** `derby/features/pos/pos_screen.py` (`PosScreen`)

### Purpose

The working screen a cashier uses to build and pay out one order at a
time, for a takeaway, a dine-in table, or (indirectly) a PlayStation
device. It is a `QStackedWidget` with two pages: a **chooser page**
(pick a free table or start a takeaway) and a **working page**
(product grid + cart).

### UI elements

| Element | Widget | Notes |
|---|---|---|
| Chooser grid | `QGridLayout` of `QPushButton` | One button per active free table (`tables_repo.list_tables(active_only=True)` minus any with an open order), 4 columns. `pos_screen.py:_refresh_chooser` |
| "تيك أواي" button | `QPushButton` | Starts an empty pending takeaway draft. `pos_screen.py:_build_chooser_page` |
| Order title label | `QLabel` (role="title") | Table/device name, takeaway label, or `ar.TABLES_TAKEAWAY_SECTION` |
| "دفع" (Pay) button | `QPushButton` (primary) | Top bar, added first so RTL places it closest to the start edge; disabled while a PS session is running (`CartPanel.pay_allowed_changed`) |
| "إلغاء الطلب" (Cancel) button | `QPushButton` (danger) | Top bar |
| "رجوع" (Back) button | `QPushButton` | Leaves to the chooser page |
| `ProductGrid` | `derby/features/pos/product_grid.py` | Category chips + Arabic search + responsive card grid |
| `CartPanel` | `derby/features/pos/cart_panel.py` | Line items, subtotal/discount/total, discount button |

### Lazy order creation

Opening a free table (`open_table`) or starting a takeaway
(`start_takeaway_pending`) does **not** create an `orders` row yet —
only in-memory "pending" state (`_pending_table_id` /
`_pending_is_takeaway` / `_pending_label`). The row is created lazily by
`_materialize_pending_order()` the moment the first item is added
(`pos_screen.py:127-144`). `orders_service.get_or_create_table_order` /
`orders_service.create_takeaway_order` do the actual insert
(`orders_repo.create_order`). Leaving the screen
(`PosScreen.leave_screen`) discards any never-materialized pending
selection and calls `orders_service.auto_cancel_empty_open_orders` to
sweep any order that ended up open with zero items (e.g. every item was
removed again).

### Buttons / actions — full trace

| Button / action | Handler | DB call chain |
|---|---|---|
| Takeaway chooser button | `start_takeaway_pending(None)` | no DB write yet (pending only) |
| Table chooser button | `_on_start_table` → `open_table(table_id)` | `orders_repo.get_open_order_for_table`; if none, stays pending |
| Product card click | `_on_product_clicked` | if the product has active addon groups, opens `AddonDialog` first; then `_materialize_pending_order()` → `orders_service.add_item` → `orders_repo.create_order_item` / `create_item_addon` / `update_item_qty` (merge case) → `orders_service.recompute_totals` → `orders_repo.update_order_totals` |
| "دفع" (Pay) | `_on_pay_requested` | guards: no order yet, or `subtotal_piasters <= 0` → `QMessageBox.warning`; else opens `PaymentDialog`; on accept, `print_invoice` then `_on_back_to_chooser` |
| "إلغاء الطلب" (Cancel) | `_on_cancel_requested` | if no order materialized, just leaves; else `cancel_order_ui.confirm_and_cancel_order` → `orders_service.cancel` → `orders_repo.mark_order_cancelled` + `audit_repo.log` |
| Discount request (from `CartPanel`) | `_on_discount_requested` | opens `DiscountDialog` (no-op if no order) |
| "رجوع" (Back) | `_on_back_to_chooser` | `leave_screen()` (sweep) then shows chooser |

### Back navigation (arrow button, "رجوع", Esc)

`PosScreen` remembers which screen the working page was opened **from**
in `self._came_from` (`pos_screen.py:57-61`) — a plain string key
(`"tables"` / `"playstation"` / `"daily_stats"`, i.e. the dashboard) or
`None` if it was opened from this screen's own chooser grid. It is set
by `open_table()`, `open_order()`, and `start_takeaway_pending()`, each
taking an optional `came_from` parameter (`pos_screen.py:111-147,
226-231`), and is wired per-origin inside `MainWindow._build_screens`
(`main_window.py:169-205`): the Tables/PlayStation screens and the
dashboard's open-orders cards each connect through a small lambda that
passes their own screen key (note: the dashboard's key is
`"daily_stats"`, not `"dashboard"`, matching its entry in
`self._screens`).

Three triggers all funnel into the same `PosScreen.go_back()`
(`pos_screen.py:260-267`): the back-arrow button (a square
`QPushButton` with `property("variant", "iconSquare")` and a rendered
`icons.icon("arrow_back", variant="dark")` PNG glyph — not a plain
Unicode text character — tooltip/accessible name
`ar.POS_BACK_ARROW_TOOLTIP`, added first in the header's
`QHBoxLayout` so RTL mirroring puts it at the top-start corner), the
existing "رجوع" text button, and Esc — wired in
`MainWindow.keyPressEvent` (`main_window.py:281-300`) via a
`keyPressEvent` override (not a `QShortcut`, so it fires
deterministically regardless of window-manager focus quirks) that is
suppressed while a modal dialog is open or a `QLineEdit`/`QTextEdit`/
`QPlainTextEdit` has focus (`main_window.py:302-316`), and only acts
while `PosScreen.is_on_working_page()` is true.

`go_back()` → `_on_back_to_chooser()` (`pos_screen.py:269-280`) always
shows this screen's own chooser page first — a safe default that needs
no validation of the origin — then emits `back_requested` with the
captured `came_from` key (`""` if there was none). `MainWindow.
_on_pos_back_requested` (`main_window.py:229-239`) additionally
navigates the sidebar/content stack to that screen **only if the key
still names a screen currently present in `self._screens`** — if the
origin screen is gone (e.g. hidden by a role change) or was never set,
the user is simply left on the already-showing POS chooser, which is
the documented fallback. This also runs after a successful pay or
cancel (both fall through to `go_back()`), so the origin is correctly
cleared on every exit from the working page, not only on an explicit
back click.

### Empty / error states

- **No free tables**: chooser grid is simply empty (no explicit empty-state message found in code — see Unconfirmed).
- **Empty cart, Pay pressed**: `ar.POS_ERROR_EMPTY_CART_PAY` via `QMessageBox.warning`, both when no order was ever materialized and when `subtotal_piasters <= 0`.
- **No order yet, Discount pressed**: `QMessageBox.information(ar.POS_CART_TITLE, ar.POS_EMPTY_CART)`.
- **Cart has no items**: `CartPanel.reload` shows `ar.POS_EMPTY_CART` as a single label.
- **PlayStation session running**: `CartPanel._set_running_session` disables Pay and shows `ar.POS_PS_SESSION_RUNNING_HINT` plus a live-updating provisional price label (`ar.POS_PS_PROVISIONAL_LINE`, refreshed every second via `QTimer`).

### Cart panel (`derby/features/pos/cart_panel.py`)

Rebuilt from the DB on every `reload()`. Each line shows name + line
total; non-PS lines get −/qty/+ /note/remove; PS (`ps_time`) lines get
only remove (with owner-approval gate, see §4.6 analog — actually see
"remove_ps_item" in §1 table below).

| Action | Handler | DB call |
|---|---|---|
| `−` / `+` qty | `_on_change_qty` | `orders_service.change_qty` (raises `QuantityOutOfRangeError` if outside 1–99, caught and ignored) |
| Quantity to 0 | `_on_change_qty` → `_on_remove_item` | `orders_service.remove_item` → `orders_repo.delete_order_item` + `recompute_totals` |
| "ملاحظة" (note) | `_on_edit_note` via `QInputDialog` | `orders_service.set_item_note` → `orders_repo.update_item_note` |
| "حذف" on a product line | `_on_remove_item` | `orders_service.remove_item` |
| "حذف" on a `ps_time` line | `_on_remove_ps_item` | confirmation dialog; if requester isn't owner, `ask_for_owner_pin`; then `orders_service.remove_ps_item` → `ps_sessions_repo.mark_voided` + `orders_repo.delete_order_item` + `recompute_totals`; catches `WrongApprovalPinError` / `ApprovalLockedOutError` |
| "خصم" (Discount) | emits `discount_requested` signal, handled by `PosScreen._on_discount_requested` | — |

---

## 2. Menu Screen

**File:** `derby/features/menu/menu_screen.py` (`MenuScreen`) — owner-only screen with two tabs: Products, Add-on groups.

### Purpose

Manage the product catalog: categories, products (name/price/image/
active flag/addon groups/recipe), add-on groups and their addons, and
CSV import/export.

### Products tab

| Element | Widget | Notes |
|---|---|---|
| Search box | `QLineEdit` | `arabic_search.filter_products_by_search` — normalizes alef/ya/ta-marbuta variants and strips tashkeel (`menu/arabic_search.py`) |
| "إظهار غير النشط" checkbox | `QCheckBox` | toggles `active_only` in `products_repo.list_products` |
| "المحذوفة" checkbox | `QCheckBox` (`ar.MENU_SHOW_ARCHIVED_CHECKBOX`, `menu_screen.py:_show_archived_checkbox`) | switches `ProductsTable`/`CategoriesPanel`/`AddonGroupsPanel` into archived mode: lists only archived rows and swaps the action row to "استعادة"/"حذف نهائي" — see [Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy) below |
| "إضافة منتج" | `QPushButton` | opens `ProductDialog` (add mode) |
| "استيراد CSV" | `QPushButton` | opens `ImportDialog` |
| "تصدير CSV" | `QPushButton` | `QFileDialog.getSaveFileName` → `csv_export.export_menu_csv` |
| `ProductsTable` | middle | thumbnail/name_ar/name_en/price/status/"needs review" badge |
| `CategoriesPanel` | right (RTL) | category list, add/rename/move/activate |

#### Products table buttons

| Button | Handler | DB call |
|---|---|---|
| Double-click row / "تعديل" | `_on_edit_product` | opens `ProductDialog(product_id=...)` (disabled in archived mode) |
| "تعطيل/تفعيل" | `_on_toggle_product_active` | `products_repo.set_active` |
| "تأكيد السعر" | `_on_confirm_price` | `products_repo.confirm_price` (clears `needs_price_review` without changing price) |
| "حذف" (danger-styled) | `_on_delete_clicked` → `menu_screen._on_delete_product` | `menu_service.delete_product` — see [Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy) below |
| "استعادة" (archived mode only) | `_on_restore_clicked` → `menu_screen._on_restore_product` | `menu_service.restore_product` |
| "حذف نهائي" (archived mode only, danger-styled) | `_on_permanent_delete_clicked` → `menu_screen._on_permanent_delete_product` | `menu_service.permanently_delete_archived_product` |

#### Product dialog (`derby/features/menu/product_dialog.py`)

Fields: category combo, name_ar, name_en, price (`price_parsing.parse_product_price`,
strict: Arabic-Indic digits ok, ≤2 decimals, rejects negative/empty),
image (choose/remove — disk write deferred until Save), active
checkbox, recipe button (disabled until the product has an id), addon
group checklist.

On Save (`_on_save`):
1. Validates category selected, name_ar non-empty, name not a duplicate in that category (`products_repo.is_name_duplicate`).
2. Parses price; on `ValueError` shows `ar.MENU_PRODUCT_ERROR_PRICE_INVALID`.
3. Resolves image action (keep/set/remove) via `_resolve_image_file` → `images.save_product_image` / `images.delete_product_image` (actual disk write only here).
4. `products_repo.create_product` (new) or `products_repo.update_product` (edit, also clears `needs_price_review`).
5. `addons_repo.set_product_addon_groups` (full replace).
6. If editing and price changed, `audit_service.log("product_price_changed", ...)`.

#### Categories panel (`derby/features/menu/categories_panel.py`)

| Button | Handler | DB call |
|---|---|---|
| "إضافة" | `_on_add` | validates non-empty + not duplicate (`categories_repo.is_name_duplicate`) → `categories_repo.create_category` |
| "إعادة تسمية" | `_on_rename` | `categories_repo.rename_category` |
| "تحريك لأعلى/لأسفل" | `_on_move` | `categories_repo.move_category` (swaps `sort_order` with neighbor) |
| "تعطيل/تفعيل" | `_on_toggle_active` | `categories_repo.set_active` |
| "حذف" (danger-styled) | `_on_delete` | `menu_service.delete_category` — if the category still has non-archived products, opens `_CategoryDeleteChoiceDialog` first (see [Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy) below) |
| "استعادة" (archived mode only) | `_on_restore` | `menu_service.restore_category` |
| "حذف نهائي" (archived mode only, danger-styled) | `_on_permanent_delete` | `menu_service.permanently_delete_archived_category` |

Deactivating (`is_active`) and deleting/archiving are two independent,
orthogonal states as of the delete/archive feature below — a category
or product can be inactive (hidden from the cashier, still editable)
without being archived at all. Before that feature, categories/products
were never hard-deleted, only deactivated; see
[Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy)
for the current rules.

### Delete, archive, and restore (`menu_service.py`)

**File:** `derby/features/menu/menu_service.py` — the single module every
delete/archive/restore control in the Menu screen goes through (never the
`*_repo` modules directly); it re-checks `permissions.can_manage_menu`
itself as a second, service-layer owner gate even though the whole Menu
screen is already hidden from non-owners by the sidebar.

**Archive vs. permanent delete — the decision rule.** Clicking "حذف" on a
product, category, add-on, or add-on group never asks the owner to
choose between archiving and deleting outright — the system decides for
them, based on whether the row has ever been *used*:

| Row kind | "Has history" check | If it has history | If it has none |
|---|---|---|---|
| Product | `menu_service.product_has_history` — ever ordered (`orders_repo.product_has_order_history`) or given a recipe (`recipes_repo.has_recipe`) | **Archived** (`products_repo.archive_product`) | **Hard-deleted** (recipe cleared, addon-group links cleared, image file deleted, then `products_repo.delete_product`) |
| Add-on | `menu_service.addon_has_history` — ever selected on an order (`orders_repo.addon_has_order_history`) or given a recipe | **Archived** | **Hard-deleted** (recipe cleared, then `addons_repo.delete_addon`) |
| Category | has any non-archived **or archived** product still pointing at it after the products step below runs | **Archived** (`categories_repo.archive_category`) | **Hard-deleted** (`categories_repo.delete_category`) |
| Add-on group | has any non-archived **or archived** addon still pointing at it after the addons step below runs | **Archived** (`addons_repo.archive_group`) | **Hard-deleted** (`addons_repo.delete_group`) |

A row that was archived (never one that was hard-deleted — that row is
simply gone) can later lose its history (e.g. its recipe is cleared) and
then be permanently deleted via "حذف نهائي"
(`permanently_delete_archived_product`/`..._addon`/`..._category`/
`..._addon_group`) — each of these raises a plain `ValueError` if the row
still has history or, for a container, still has anything referencing it,
so the UI should only ever offer the button when it will actually
succeed.

**Archiving renames the row, freeing the name immediately.** Archiving a
product sets `is_archived=1`, stamps `archived_at_utc`, copies the
current `name_ar` into a new `archived_name_ar` column, and renames the
live `name_ar` to `"<name> (محذوف #id)"` — the same pattern for
categories/add-on groups/addons (`archived_name`, no `_ar` suffix,
migration 0020 adds all three columns — `is_archived`,
`archived_at_utc`, `archived_name`/`archived_name_ar` — to all four
tables). This is what lets the owner immediately create a brand-new row
with the exact same name the archived one used, without touching
`products`' `UNIQUE(category_id, name_ar)` constraint (categories/
groups/addons only have an app-level duplicate check, no DB constraint,
but archiving renames them the same way for consistency). "استعادة"
(`restore_product`/`restore_category`/`restore_addon`/
`restore_addon_group`) puts the original `archived_name(_ar)` back by
default, or accepts an owner-typed replacement name; either way, if that
exact name is now taken by something else, a `NameConflictError` is
raised and the dialog asks for a different name instead.

**The "المحذوفة" filter.** Checking it in `MenuScreen`
(`ar.MENU_SHOW_ARCHIVED_CHECKBOX`) re-queries each list with
`include_archived=True`/archived-only and calls
`ProductsTable.set_archived_mode(True)` (and the equivalent on
`CategoriesPanel`/`AddonGroupsPanel`) — this swaps the action row from
the normal edit/activate/confirm-price/delete set to restore-only/
permanent-delete-only (`products_table.py:_apply_archived_mode`), rather
than showing both sets at once.

**Category delete-with-products dialog.** `delete_category` requires an
explicit `strategy` the moment the category still has any non-archived
product in it — calling it with no strategy raises
`CategoryHasProductsError`, which `categories_panel.py:_on_delete` catches
to open `_CategoryDeleteChoiceDialog` (`categories_panel.py:38-90`): a
modal with two radio options, never a silent default —
- **"نقل المنتجات"** (`STRATEGY_MOVE`, pre-selected whenever another
  category exists): a `QComboBox` of every *other* category; on confirm,
  every non-archived product in the deleted category is moved there
  (`products_repo.move_to_category`) after checking none of their names
  collide in the target (`NameConflictError` if so), then the (now empty
  of non-archived products) category is deleted/archived per the table
  above.
- **"حذف المنتجات مع القسم"** (`STRATEGY_DELETE_WITH_PRODUCTS`,
  pre-selected/forced when there is no other category to move to): every
  non-archived product is run through `delete_product` itself (so each
  one individually archives or hard-deletes depending on its own
  history), then the category follows.

The add-on groups tab's "حذف" on a group follows the same
delete-everything-inside-first shape (`delete_addon_group`:
every non-archived addon in the group is deleted/archived via
`delete_addon`, the group's product/addon links are removed, then the
group itself is archived or hard-deleted) but with no move option — a
group's addons have nowhere else to move to.

**CSV import/export and every cashier-facing picker ignore archived rows
by default** — `csv_export.export_menu_csv`, the Products tab's main list,
`ProductGrid`, and `AddonDialog` all only ever see non-archived rows
unless the screen itself is explicitly in archived-filter mode.

**Audit logging**: every action here is audited via
`audit_service.log` under its own action code — `product_archived`/
`product_deleted`/`product_restored`, `category_archived`/
`category_deleted`/`category_restored`/`category_products_moved`,
`addon_archived`/`addon_deleted`/`addon_restored`,
`addon_group_archived`/`addon_group_deleted`/`addon_group_restored` —
each with a `summary_ar` naming the row and, for a denied attempt, a
`permission_denied` entry at `SEVERITY_WARNING` (`menu_service.py:65-75`).

### Add-on groups tab (`derby/features/menu/addon_groups_panel.py`)

Two columns (addons left, groups right per RTL).

| Button | Handler | DB call |
|---|---|---|
| "إضافة" (group) | `_on_add_group` | `addons_repo.create_group` |
| "حفظ" (group) | `_on_save_group` | `addons_repo.update_group` (name, min_select, max_select — `None` = unlimited) |
| "تعطيل/تفعيل" (group) | `_on_toggle_group_active` | `addons_repo.set_group_active` |
| "حذف" (group, danger-styled) | `_on_delete_group` | `menu_service.delete_addon_group` — see [Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy) above |
| "استعادة" (group, archived mode) | `_on_restore_group` | `menu_service.restore_addon_group` |
| "حذف نهائي" (group, archived mode, danger-styled) | `_on_permanent_delete_group` | `menu_service.permanently_delete_archived_addon_group` |
| "إضافة" (addon) | `_on_add_addon` | validates name + price via `price_parsing.parse_product_price` → `addons_repo.create_addon` |
| "تعطيل/تفعيل" (addon) | `_on_toggle_addon_active` | `addons_repo.set_addon_active` |
| "حذف" (addon, danger-styled) | `_on_delete_addon` | `menu_service.delete_addon` |
| "استعادة" (addon, archived mode) | `_on_restore_addon` | `menu_service.restore_addon` |
| "حذف نهائي" (addon, archived mode, danger-styled) | `_on_permanent_delete_addon` | `menu_service.permanently_delete_archived_addon` |
| recipe button (addon) | `_on_edit_addon_recipe` | opens `RecipeEditorDialog` (inventory feature, out of scope here) |

### Empty / error states

- Duplicate category/product name → inline red error label (`ar.MENU_CATEGORY_ERROR_NAME_TAKEN` / `ar.MENU_PRODUCT_ERROR_NAME_TAKEN`), no DB write.
- Invalid price text → `ar.MENU_PRODUCT_ERROR_PRICE_INVALID` / `ar.MENU_ADDON_ERROR_PRICE_INVALID`.
- Invalid/unreadable image → `ar.MENU_PRODUCT_ERROR_IMAGE_INVALID` (`images.InvalidImageError`).
- Empty products list after filter → `ProductsTable.set_products([])` just renders a 0-row table (no explicit "no products" message found — see Unconfirmed).
- Deleting a category that still has non-archived products, with no
  strategy chosen yet → `menu_service.CategoryHasProductsError`, caught
  by `categories_panel.py` to open `_CategoryDeleteChoiceDialog` (see
  [Delete, archive, and restore](#delete-archive-and-restore-menu_servicepy)).
- Restoring an archived row (or moving a category's products) into a
  name already taken by something else → `menu_service.NameConflictError`
  → `ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE`, prompting for a new name.
- Permanently deleting an archived row that still has history (or, for a
  category/group, still has anything referencing it) → a plain
  `ValueError` from `menu_service` — the UI is expected to only show
  "حذف نهائي" when it will succeed.

---

## 3. Tables Screen

**File:** `derby/features/tables/tables_screen.py` (`TablesScreen`) — tab 1 "الطاولات" (grid), tab 2 "إدارة الطاولات" (owner-only management, `permissions.manage_tables`).

### Purpose

Overview of every dine-in table (free/busy) plus every open takeaway
order, with quick actions (open, pay, move, cancel) without entering
the full Cashier screen for simple cases.

### Grid tab UI elements

| Element | Notes |
|---|---|
| "طلب تيك أواي جديد" row | `QPushButton` + optional label `QLineEdit`; emits `takeaway_requested(label)` (handled by the owning shell, which routes to `PosScreen.start_takeaway_pending`) |
| Takeaway cards | One per `orders_repo.list_open_takeaway_orders` row; `ar.TABLES_NO_TAKEAWAY_ORDERS` shown if none |
| Table cards | 4-column grid, one per active table (`tables_repo.list_tables(active_only=True)`) |

### Table card states (`_build_table_card`)

| State | Shown | Action buttons |
|---|---|---|
| Free (no open order) | name + "فاضية" | click → emits `table_selected(table_id)` (routed to `PosScreen.open_table`, which only creates the row lazily) |
| Open order, zero items | name + "طلب فاضي" | "إغلاق" → `_on_close_empty_order` → `orders_service.cancel` (no approval — nothing to lose) |
| Open order, has items | name, "مشغولة", total, opened time, "من يوم سابق" badge if `orders_service.is_from_previous_business_day` | click card → emits `order_opened(order_id)`; "نقل الطلب" → `_on_move_order` → `MoveOrderDialog` (both kinds allowed) |

### Takeaway card buttons (`_build_takeaway_card`)

| Button | Handler | DB call |
|---|---|---|
| (whole card, if empty) "إغلاق" | `_on_close_empty_order` | `orders_service.cancel` |
| "فتح" | emits `order_opened` | routed to `PosScreen.open_order` |
| "دفع" | `_on_quick_pay` | opens `PaymentDialog` directly from the Tables screen; on accept, `print_invoice` + `reload()` |
| "نقل لطاولة" | `_on_move_to_table` | `MoveOrderDialog(allowed_kinds=("table",))` |
| "إلغاء الطلب" | `_on_cancel_takeaway` | `cancel_order_ui.confirm_and_cancel_order` |

### Table management panel (`derby/features/tables/tables_management_panel.py`, owner-only)

| Button | Handler | DB call | Business rule |
|---|---|---|---|
| "إضافة" | `_on_add` | `tables_repo.create_table` | name required |
| "إعادة تسمية" | `_on_rename` | `tables_repo.rename_table` | name required |
| move up/down | `_on_move` | `tables_repo.move_table` | swaps `sort_order` |
| "تعطيل/تفعيل" | `_on_toggle_active` | `tables_repo.set_active` | **disabling a table with an open order is rejected**: `ar.TABLES_ERROR_CANNOT_DISABLE_BUSY` if `orders_repo.get_open_order_for_table` is not `None` (`tables_management_panel.py:142-155`) |

### Empty / error states

- No active tables → grid simply empty.
- No open takeaway orders → `ar.TABLES_NO_TAKEAWAY_ORDERS` label.
- Move-order target busy → `ar.TABLES_MOVE_ERROR_BUSY` (`TableBusyError`/`DeviceBusyError`).
- Move blocked by a running PS session → `ar.PS_ERROR_SESSION_RUNNING` (`SessionRunningError`).
- Disabling a busy table → `ar.TABLES_ERROR_CANNOT_DISABLE_BUSY`.

---

## 4. Flow Diagrams

### 4.1 New invoice — takeaway

```mermaid
flowchart TD
    A["Cashier clicks 'تيك أواي' (chooser or Tables screen)"] --> B["PosScreen.start_takeaway_pending(label)\npos_screen.py:115"]
    B --> C["Pending state only — no DB row yet"]
    C --> D["Cashier taps a product card"]
    D --> E{"Has active addon groups?"}
    E -- yes --> F["AddonDialog.exec_()"]
    F --> G["_materialize_pending_order()\npos_screen.py:127"]
    E -- no --> G
    G --> H["orders_service.create_takeaway_order\n-> orders_repo.create_order (status='open')"]
    H --> I["orders_service.add_item\n-> orders_repo.create_order_item / create_item_addon\n-> recompute_totals -> update_order_totals"]
    I --> J["CartPanel.reload()"]
    J --> K{"More items? / Pay?"}
    K -- add more --> D
    K -- "دفع" --> L["See 4.7 Payment flow"]
```

### 4.2 New invoice — dine-in table

```mermaid
flowchart TD
    A["Cashier clicks a free table card"] --> B["TablesScreen.table_selected OR PosScreen chooser grid"]
    B --> C["PosScreen.open_table(table_id)\npos_screen.py:94"]
    C --> D["orders_repo.get_open_order_for_table"]
    D -- "order exists" --> E["PosScreen.open_order(order_id)\nload existing cart"]
    D -- "no order" --> F["Pending state set (_pending_table_id)\nNO DB row yet"]
    F --> G["Cashier taps a product card"]
    G --> H["_materialize_pending_order()"]
    H --> I["orders_service.get_or_create_table_order\n-> orders_repo.create_order(table_id, status='open')"]
    I --> J["orders_service.add_item (see 4.4)"]
    J --> K{"Pay / Cancel / Back?"}
    K -- "دفع" --> L["See 4.7 Payment flow"]
    K -- "إلغاء" --> M["See 4.9 Cancellation flow"]
```

### 4.3 New invoice — PlayStation device (POS-side linkage only)

```mermaid
flowchart TD
    A["Cashier opens a PS device order\n(from the PlayStation feature's own screen)"] --> B["orders_service.get_or_create_device_order\n-> orders_repo.create_order(device_id=..., status='open')"]
    B --> C["PosScreen.open_order(order_id)"]
    C --> D["order['device_id'] set -> order label shows device name\npos_screen.py:199-201"]
    D --> E["CartPanel detects device_id\n-> ps_sessions_repo.get_running_session"]
    E -- "session running" --> F["Pay button disabled, provisional price shown live\ncart_panel.py:_set_running_session"]
    E -- "no running session" --> G["ps_time line already added as an order_item\n(regular product lines can still be added too)"]
    F --> H["Session stopped elsewhere\n(detailed billing/pricing: see the PlayStation feature doc)"]
    H --> I["ps_time order_item created -> cart shows it,\nremoved only via owner-approved remove_ps_item"]
    G --> J["Pay becomes available: see 4.7"]
```
*Detailed PlayStation session timing/pricing/rounding is documented in
the PlayStation feature overview, not here — see
`derby/features/playstation/pricing.py` and `CLAUDE.md`'s PlayStation
rounding rule.*

### 4.4 Adding / removing / editing a cart item

```mermaid
flowchart TD
    A["Product card clicked"] --> B{"addon groups attached & active?"}
    B -- yes --> C["AddonDialog.exec_()\naddon_dialog.py"]
    C -- cancelled --> Z1["No-op"]
    C -- accepted --> D["orders_service.add_item"]
    B -- no --> D
    D --> E{"Mergeable existing line?\n(same product, same addons, no note)"}
    E -- yes --> F["orders_repo.update_item_qty (qty += 1)"]
    E -- no --> G["orders_repo.create_order_item\n+ create_item_addon per addon"]
    F --> H["orders_service.recompute_totals\n-> orders_repo.update_order_totals"]
    G --> H
    H --> I["commit; bus.notify(); CartPanel.reload()"]

    J["+/- button in CartPanel"] --> K["CartPanel._on_change_qty"]
    K --> L{"new_qty < 1?"}
    L -- yes --> M["_on_remove_item -> orders_service.remove_item\n-> orders_repo.delete_order_item"]
    L -- no --> N["orders_service.change_qty\n-> orders_repo.update_item_qty"]
    M --> H
    N --> H

    O["'ملاحظة' button"] --> P["QInputDialog -> orders_service.set_item_note\n-> orders_repo.update_item_note"]

    Q["'حذف' on a ps_time line"] --> R{"requester is owner?"}
    R -- no --> S["ask_for_owner_pin"]
    S -- cancelled --> Z2["No-op"]
    R -- yes --> T["orders_service.remove_ps_item\n-> ps_sessions_repo.mark_voided\n-> orders_repo.delete_order_item"]
    S -- pin ok --> T
    T --> H
```

### 4.5 Add-ons selection

```mermaid
flowchart TD
    A["AddonDialog opened for product_id"] --> B["addons_repo.get_product_group_ids"]
    B --> C["For each active group: addons_repo.list_addons(active_only=True)\nmax_select==1 -> QRadioButton (QButtonGroup), else QCheckBox"]
    C --> D["Cashier checks/selects addons"]
    D --> E["'تأكيد' clicked -> _on_confirm"]
    E --> F["addon_selection.validate_and_snapshot_addons\n(min/max per group, active checks)"]
    F -- "AddonSelectionError" --> G["ar.ADDON_DIALOG_ERROR_SELECTION shown inline"]
    F -- "ok" --> H["dialog.accept(); selected_addon_ids() returned to pos_screen"]
    H --> I["orders_service.add_item(..., addon_ids, ...)\n-> re-validates + snapshots name/price\n-> orders_repo.create_item_addon per addon"]
```

### 4.6 Transferring a bill (move_order_dialog.py)

```mermaid
flowchart TD
    A["'نقل الطلب' / 'نقل لطاولة' clicked\n(Tables screen table card or takeaway card)"] --> B["MoveOrderDialog opened\nallowed_kinds=('table','device') or ('table',)"]
    B --> C["List free tables (excluding current)\n+ free PS devices (if allowed)\nvia orders_repo.get_open_order_for_table/device"]
    C --> D["User selects a target, clicks OK"]
    D --> E["orders_service.move_order(order_id, target_table_id / target_device_id)"]
    E --> F{"Order's current device has a RUNNING ps session?"}
    F -- yes --> G["raise SessionRunningError\n-> ar.PS_ERROR_SESSION_RUNNING shown"]
    F -- no --> H{"Target table/device already has an open order?"}
    H -- yes --> I["raise TableBusyError / DeviceBusyError\n-> ar.TABLES_MOVE_ERROR_BUSY shown"]
    H -- no --> J["orders_repo.set_order_location\n(sets target column, clears the other -\nnever merges, never both)"]
    J --> K["audit_repo.log('order_moved', ...)\ncommit; bus.notify()"]
    K --> L["dialog.accept(); TablesScreen.reload()"]
```

### 4.7 Payment (cash / InstaPay)

```mermaid
flowchart TD
    A["'دفع' clicked (PosScreen or Tables screen quick-pay)"] --> B{"order is None or subtotal<=0?"}
    B -- yes --> C["ar.POS_ERROR_EMPTY_CART_PAY warning, stop"]
    B -- no --> D["PaymentDialog opened with order"]
    D --> E["Cashier optionally types 'received' amount\n-> change computed client-side only, never stored"]
    E --> F{"Button pressed"}
    F -- "كاش / إنستاباي" --> G["orders_service.pay(order_id, method, user)"]
    F -- "آجل (credit)" --> H["CreditSaleDialog opened\n(derby/features/customers — separate feature, not detailed here)"]
    G --> I{"device has running PS session?"}
    I -- yes --> J["raise SessionRunningError\n-> ar.PS_ERROR_SESSION_RUNNING shown"]
    I -- no --> K{"settings.require_open_shift=1 and no open shift?"}
    K -- yes --> L["raise ShiftRequiredError (propagates uncaught\nhere - see Unconfirmed)"]
    K -- no --> M["orders_repo.next_invoice_no\n+ orders_repo.mark_order_paid (status='paid')\n+ set_shift_id if a shift is open\n+ stock_service.apply_sale_deductions\n+ if cash: drawer_repo.create_entry(TYPE_SALE_CASH)"]
    M --> N["commit; bus.notify()"]
    N --> O["dialog.accept(); paid_order returned"]
    O --> P["print_invoice(order_id, is_copy=False)\n-> InvoiceDialog on-screen (no physical printer yet)"]
    P --> Q["PosScreen._on_back_to_chooser / TablesScreen.reload()"]
```

### 4.8 Discount application + owner-approval gate

```mermaid
flowchart TD
    A["'خصم' clicked in CartPanel"] --> B{"current order exists?"}
    B -- no --> C["ar.POS_EMPTY_CART info message, stop"]
    B -- yes --> D["DiscountDialog opened\n(preset buttons from discount_presets_repo.list_presets)"]
    D --> E["Owner PIN field shown only if requesting_user is not owner"]
    E --> F["'تطبيق' clicked -> _on_apply"]
    F --> G["discount_math.compute_discount_piasters\n(fixed=piasters as-is; percent=round-half-up)"]
    G --> H{"reason empty?"}
    H -- yes --> I["DiscountReasonRequiredError\n-> ar.DISCOUNT_ERROR_REASON_REQUIRED"]
    H -- no --> J{"discount > subtotal?"}
    J -- yes --> K["DiscountExceedsSubtotalError\n-> ar.DISCOUNT_ERROR_EXCEEDS_SUBTOTAL"]
    J -- no --> L["owner_approval.resolve_approver"]
    L --> M{"requesting_user is owner?"}
    M -- yes --> N["approver_id = requesting_user; no PIN needed"]
    M -- no --> O["owner_approval.verify_owner_pin(pin)\n(checks global login lockout first)"]
    O -- "wrong PIN" --> P["WrongApprovalPinError -> ar.DISCOUNT_ERROR_WRONG_PIN\n(also records a failed attempt via lockout)"]
    O -- "locked out" --> Q["ApprovalLockedOutError -> ar.LOGIN_ERROR_LOCKED"]
    O -- "correct" --> N
    N --> R["orders_repo.set_order_discount\n+ recompute_totals; commit; bus.notify()"]
    R --> S["audit_service.log('discount_applied' / 'discount_preset_used',\nseverity=WARNING)"]
    S --> T["dialog.accept(); CartPanel.reload()"]

    U["'إزالة الخصم' clicked -> _on_remove"] --> L
    L --> V["orders_repo.clear_order_discount + recompute_totals"]
    V --> W["audit_service.log('discount_removed')"]
```

### 4.9 Order cancellation + owner PIN gate

```mermaid
flowchart TD
    A["'إلغاء الطلب' clicked\n(PosScreen top bar / Tables screen takeaway card)"] --> B{"order materialized?"}
    B -- no --> C["Just navigate back; nothing to cancel"]
    B -- yes --> D["confirm_and_cancel_order(cancel_order_ui.py)"]
    D --> E["QMessageBox.question - confirm Yes/No"]
    E -- No --> F["No-op"]
    E -- Yes --> G{"order has items AND requester is not owner?"}
    G -- yes --> H["ask_for_owner_pin (OwnerPinPrompt dialog)"]
    H -- cancelled --> F
    G -- no --> I["orders_service.cancel(order_id, user, approving_pin)"]
    H -- "pin entered" --> J["owner_approval.resolve_approver -> verify_owner_pin"]
    J -- "wrong/locked" --> K["WrongApprovalPinError / ApprovalLockedOutError\n-> ar.DISCOUNT_ERROR_WRONG_PIN / ar.LOGIN_ERROR_LOCKED"]
    J -- "ok" --> I
    I --> L["orders_repo.mark_order_cancelled (status='cancelled')\n+ audit_repo.log('order_cancelled')"]
    L --> M["commit; bus.notify()"]
    M --> N["PosScreen._on_back_to_chooser / TablesScreen.reload()"]
```
Note: a zero-item open order (table card "طلب فاضي" / takeaway "طلب
فاضي") is closed via the **same** `orders_service.cancel`, but the UI
skips the confirmation dialog and PIN entirely since `has_items` is
false (`tables_screen.py:_on_close_empty_order`).

---

## 5. Menu CSV Import/Export Flow

**Files:** `derby/features/menu/csv_parser.py` (pure parsing),
`derby/features/menu/csv_importer.py` (classification + DB apply),
`derby/features/menu/import_dialog.py` (UI + background thread),
`derby/features/menu/csv_export.py` (export).

### Export

`export_menu_csv` walks every category (including inactive) and every
product in it, writes `category,name_ar,name_en,price,currency,image_file`
(`csv_parser.REQUIRED_COLUMNS`) as UTF-8-with-BOM text (Excel-on-Windows
needs the BOM for Arabic) via `csv_parser.write_csv_text`.

### Import validation rules (`csv_importer.classify_row`)

A row is `INVALID` (skipped entirely, never written) if:
- `currency` is not exactly `"EGP"` (case-insensitive) → "عملة غير مدعومة"
- `category` is empty → "القسم مطلوب"
- `name_ar` is empty → "الاسم بالعربي مطلوب"
- `price` fails `price_parsing.parse_product_price` → "السعر غير صحيح: ..."

Otherwise the row is `NEW` or `EXISTS` (matched by
`categories_repo.get_category_by_name` + `products_repo.find_product_by_name`
on category+name_ar). If `image_file` is given but the file isn't found
under `<csv_folder>/images/`, `missing_image=True` with a note, but the
row still proceeds (the image is just skipped on apply).

### Import flow

```mermaid
flowchart TD
    A["Owner clicks 'استيراد CSV'"] --> B["ImportDialog opened"]
    B --> C["'اختيار ملف' -> QFileDialog\nimages_folder = csv_path.parent / 'images'"]
    C --> D["csv_parser.parse_csv_text\n(strips BOM, checks required header columns)"]
    D -- "CsvFormatError" --> E["Error shown: missing columns listed"]
    D -- ok --> F["csv_importer.classify_rows\n(per-row NEW / EXISTS / INVALID, see rules above)"]
    F --> G["Preview table populated\n(status, category, names, price, image, note)"]
    G --> H["Owner picks exists_action: تجاهل (skip) / تحديث (update price+image)"]
    H --> I["'تأكيد الاستيراد' clicked"]
    I --> J["ImportWorker (QThread, its OWN sqlite3 connection)\n-> csv_importer.apply_import"]
    J --> K["BEGIN transaction"]
    K --> L["For each row:\nINVALID -> counted, skipped\nNEW -> categories_repo.create_category (if needed)\n+ images.save_product_image (if image found)\n+ products_repo.create_product(needs_price_review=True)\nEXISTS + skip -> counted, no write\nEXISTS + update -> products_repo.set_price_from_import\n(price+image updated, needs_price_review STAYS True)"]
    L --> M["progress_callback per row -> QProgressBar"]
    M --> N["COMMIT (or ROLLBACK + re-raise on any exception)"]
    N --> O["succeeded(counts) signal\n-> audit_repo.log('menu_csv_import', details=counts)"]
    N -- "exception" --> P["failed(message) signal -> status label shows error"]
    O --> Q["Dialog stays open with summary;\nMenuScreen reloads categories + products on dialog close"]
```

Re-running the same CSV with `exists_action=skip` (the default) is a
no-op for already-imported rows (idempotent), per the module docstring.
Newly imported products are flagged `needs_price_review=True` so the
owner must later use "تأكيد السعر" in the products table.

---

## 6. Unconfirmed / Incomplete Items

- **No explicit "no products match" / "no free tables" UI state**: both
  `ProductGrid`/`ProductsTable` and the chooser grid simply render an
  empty grid/table when the underlying list is empty; no dedicated
  Arabic empty-state message was found for these specific cases (unlike
  `ar.POS_EMPTY_CART` and `ar.TABLES_NO_TAKEAWAY_ORDERS`, which do exist).
- **`ShiftRequiredError` in `PaymentDialog`**: `orders_service.pay` can
  raise `ShiftRequiredError` when `settings.require_open_shift` is "1"
  and no shift is open, but `PaymentDialog._on_pay` only catches
  `SessionRunningError` — a `ShiftRequiredError` here is not explicitly
  handled in `payment_dialog.py` and would propagate as an unhandled
  exception from this dialog's code path. It's unclear whether a
  higher-level handler (shell/app-level exception hook) catches and
  reports it, since that layer was out of scope for this document.
  Worth checking `derby/app.py` or a global excepthook if this matters.
  **Update:** in this document's read-only scope we only confirm the
  dialog itself doesn't catch it — whether it's handled elsewhere is
  unconfirmed.
- **Table chooser grid inside `PosScreen`**: `_build_chooser_page` is a
  secondary table-selection UI duplicating the Tables screen's grid; the
  relationship/priority between navigating via the Tables screen vs.
  this in-POS chooser (which seems reachable only before any table is
  ever opened from Tables) wasn't fully traced — both call the same
  `open_table`/`start_takeaway_pending` methods, so behavior should be
  identical, but which one the shell actually routes to by default was
  not determined from these files alone.
- **CreditSaleDialog / آجل flow**: `PaymentDialog._on_credit` delegates
  to `derby/features/customers/credit_sale_dialog.py`, which is a
  separate feature (`derby/features/customers/`) explicitly out of this
  task's scope — only its entry point and that it can set `paid_order`
  are documented here.
- **PlayStation session stop/billing internals**: deliberately not
  detailed per the task instructions — only the POS-side linkage
  (`device_id` on the order, the `ps_time` line, the provisional-price
  label, and the owner-approval gate on removing a `ps_time` line) is
  covered here.
