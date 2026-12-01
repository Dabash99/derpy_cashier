# Inventory, Recipes, and Supplies

This covers the raw-material inventory system (المخزون), recipe-based
stock deduction at checkout, the reorder/low-stock alert flow, and the
separate, lighter-weight "supplies" shopping list.

Money throughout is an integer number of piasters (see `CLAUDE.md` §Conventions
and `derby/core/utils/money.py`). Stock quantities and average cost are `REAL`
(fractional grams/ml are routine) — see
`derby/core/db/stock_items_repo.py:1-8` comment.

## Table of Contents
- [Two separate systems: inventory vs. supplies](#two-separate-systems-inventory-vs-supplies)
- [Inventory screen (`InventoryScreen`)](#inventory-screen-inventoryscreen)
- [Recipes (`RecipeEditorDialog`)](#recipes-recipeeditordialog)
- [Stock deduction on sale — exact call chain](#stock-deduction-on-sale--exact-call-chain)
- [Purchases and weighted-average costing](#purchases-and-weighted-average-costing)
- [Waste, stocktake, and the repair path](#waste-stocktake-and-the-repair-path)
- [Reorder / low-stock alerts](#reorder--low-stock-alerts)
- [Supplies (shopping list) — service and screen](#supplies-shopping-list--service-and-screen)
- [Diagrams](#diagrams)
- [Unconfirmed](#unconfirmed)

## Two separate systems: inventory vs. supplies

These are easy to conflate but are deliberately separate:

- **Inventory** (`derby/features/inventory/`) — raw-material stock items
  (flour, milk, cups…) with quantities, recipes, weighted-average cost,
  and formal purchases from suppliers. Screen: `InventoryScreen`
  (`derby/features/inventory/inventory_screen.py:45`).
- **Supplies** (`derby/features/supplies/`) — a simple "things to buy"
  shopping list (detergent, printer paper…), with no stock quantity
  tracking at all. A bought item can optionally be converted into a real
  expense (owner only). Screen: `SuppliesScreen`
  (`derby/features/supplies/supplies_screen.py:47`).

## Inventory screen (`InventoryScreen`)

Owner-only screen (`derby/features/inventory/inventory_screen.py`) with
three tabs, built in `_build_ui` (`inventory_screen.py:54`):

### Stock tab

Table columns: name, qty+unit, min qty, average cost, value (qty × avg
cost), status, actions (`inventory_screen.py:85-146`).

- **Status** per row (`_reload_stock_tab`, `inventory_screen.py:113-120`):
  - `current_qty < 0` → "سالب" (negative/oversold)
  - else `current_qty <= min_qty` → "منخفض" (low)
  - else → "جيد" (OK)
- **"إضافة عنصر" (Add item)** → `StockItemDialog`
  (`inventory_dialogs.py:51`): name (unique, checked via
  `stock_items_repo.find_by_name`), unit (`g`/`kg`/`ml`/`l`/`piece`,
  `stock_items_repo.UNITS`), min qty, active flag. New items always start
  at `current_qty = 0`, `avg_cost_piasters = 0`
  (`stock_items_repo.create_stock_item:19-35`).
- **"تعديل" (Edit)** → same dialog, pre-filled; can rename, change unit,
  min qty, or deactivate.
- **"شراء" (Purchase)** button on any row opens the same `PurchaseDialog`
  as the Purchases tab's add button (not scoped to that row).
- **"هدر" (Waste)** → `WasteDialog` (`inventory_dialogs.py:118`): qty
  (must be `>0`) + a *required* reason text → `stock_service.record_waste`.
- **"جرد" (Stocktake)** → `StocktakeDialog` (`inventory_dialogs.py:165`):
  shows current qty, lets the user enter a counted qty + optional note →
  `stock_service.record_stocktake`.
- **"قائمة إعادة الطلب" (Reorder list)** button → `ReorderListDialog`.
- Export panel: CSV/XLSX of the stock table
  (`export_stock_csv`/`export_stock_xlsx`).

### Purchases tab

- **Add purchase** → `PurchaseDialog` (`inventory_dialogs.py:296`):
  pick a supplier (optional), a date, a "مدفوع" (paid) checkbox, and one
  or more line rows (`_PurchaseLineRow`, `inventory_dialogs.py:261`),
  each a stock item + qty + unit cost; a running total is shown. Saves
  via `stock_service.record_purchase`.
- Purchase history table: date, supplier, total, paid/unpaid status, and
  (if unpaid) a **"تم الدفع" (mark paid)** button →
  `stock_service.mark_purchase_paid`.
- Export panel: CSV/XLSX of purchases.

### Suppliers tab

- **Add supplier** → `SupplierDialog` (`inventory_dialogs.py:211`): name
  (required), phone, notes.
- Table: name, phone, amount owed (`suppliers_repo.amount_owed_piasters`
  — sum of `total_cost_piasters` for that supplier's unpaid purchases,
  `suppliers_repo.py:48-53`), edit button.

## Recipes (`RecipeEditorDialog`)

Opened from a product's or add-on's own edit screen (not from
`InventoryScreen` itself), via
`derby/features/inventory/recipe_editor_dialog.py:74` (`RecipeEditorDialog`).
It edits `recipe_lines` rows, keyed by a polymorphic
`(owner_type, owner_id)` pair — `owner_type` is `"product"` or `"addon"`
(`recipes_repo.OWNER_PRODUCT` / `OWNER_ADDON`, `recipes_repo.py:15-16`) —
rather than a foreign key, since SQLite FKs can't target "whichever table
owner_type names" (`recipes_repo.py:1-9` docstring). A missing recipe for
an owner means "no stock deduction for this item," not an error.

- Each row: a stock item + "qty per unit" (how much of that stock item
  one unit of the product/add-on consumes).
- Live-computed, as you edit (`_recompute`, `recipe_editor_dialog.py:145`):
  - **Cost** = Σ (`qty_per_unit` × that stock item's current
    `avg_cost_piasters`), rounded to the nearest piaster.
  - **Margin %** = `(selling_price_piasters − cost) / selling_price_piasters × 100`,
    shown only if `selling_price_piasters > 0`.
  - This margin is a UI-only preview at edit time — it is **not** stored
    anywhere, and recomputes against the stock items' *current* average
    cost, not any historical cost.
- **Save** → `recipes_repo.set_recipe` (`recipes_repo.py:19-33`): deletes
  *all* existing lines for that owner and re-inserts the current set —
  there is no incremental add/remove on the DB side, only in the dialog's
  in-memory rows until Save.

## Stock deduction on sale — exact call chain

Triggered once per order, when it transitions to paid. Two call sites
exist and both paths look the same at the leaf:

1. `derby/features/pos/orders_service.py:377` — `pay()`, the normal POS
   checkout path, calls `stock_service.apply_sale_deductions(conn, order_id, requesting_user["id"])`
   right after `orders_repo.mark_order_paid`, still inside the same
   transaction that is committed once at `orders_service.py:386`.
2. `derby/features/customers/customer_service.py:149` — paying off a
   customer's credit/order via the customer-credit flow calls the same
   `stock_service.apply_sale_deductions`.

Inside `apply_sale_deductions` (`stock_service.py:189-213`):

1. For every `order_item` on the order (`orders_repo.list_order_items`):
   - If `kind == "product"`: calls `_deduct_recipe` for the product's own
     recipe (`recipes_repo.OWNER_PRODUCT`, multiplied by the line's `qty`),
     then `_deduct_recipe` again for every one of its add-ons that has an
     `addon_id` (`recipes_repo.OWNER_ADDON`). The sum of both is written
     back onto the order_item as `cost_at_sale_piasters`
     (`orders_repo.set_cost_at_sale`, `orders_repo.py:368-376`) — a line
     with no recipe at all gets `0`, never `NULL` (NULL stays reserved
     for pre-Phase-9 items, per the comment at `orders_repo.py:369-373`).
   - If `kind == "ps_time"`: cost is `_ps_item_cost` (`stock_service.py:216-228`)
     — a PlayStation line has no recipe; its only possible cost is the
     device's optional `hourly_cost_piasters` (0 by default) pro-rated by
     `billed_minutes`.
2. `_deduct_recipe` (`stock_service.py:158-186`), for one recipe owner:
   for every `recipe_line`, `qty_delta = -(qty_per_unit × multiplier)`
   (negative = consumption); reads the stock item's current
   `avg_cost_piasters` to price this deduction; writes the new
   `current_qty` via `stock_items_repo.set_qty_and_cost`; inserts a
   `stock_movements` row of type `TYPE_SALE` with
   `ref_type="order_item", ref_id=item["id"]`
   (`stock_movements_repo.create_movement`). **Stock is allowed to go
   negative** — "the cafe must never be blocked from selling"
   (`stock_service.py:170-172`) — the low-stock/status column is what
   surfaces the resulting warning.

Reversal on void: `orders_service.void()` (`orders_service.py:410`) calls
`stock_service.reverse_sale_deductions(conn, order_id, requesting_user["id"])`
*before* `orders_repo.mark_order_void`. For every `TYPE_SALE` movement
tied to that order's items, it inserts an equal-and-opposite `TYPE_RETURN`
movement and restores `stock_items.current_qty` — original rows are never
edited; the ledger stays append-only (`stock_service.py:231-251`).

## Purchases and weighted-average costing

`stock_service.record_purchase` (`stock_service.py:68-114`), called from
`PurchaseDialog`:

1. Validates each line has `qty > 0`; computes
   `total_cost_piasters = Σ round(qty × unit_cost_piasters)`.
2. Creates the `purchases` row, then for each line: creates a
   `purchase_lines` row, calls `_apply_weighted_average`
   (`stock_service.py:53-65`), and inserts a `stock_movements` row of
   type `TYPE_PURCHASE` with `unit_cost_snapshot_piasters` = that line's
   unit cost.
3. If the purchase is marked paid, `_file_purchase_expense`
   (`stock_service.py:127-136`) files a normal expense under the
   "مشتريات" category (auto-created if missing,
   `_supplies_category_id`), marks the purchase paid with a link to that
   expense (`purchases_repo.mark_paid`), and creates a `drawer_repo`
   entry of type `TYPE_PURCHASE` for `-total_cost_piasters` (cash out).
   An unpaid purchase skips all of this until `mark_purchase_paid`
   (`stock_service.py:139-152`) is called later from the Purchases tab.

**Weighted-average cost formula** (`_apply_weighted_average`,
`stock_service.py:53-65`):

```
existing_qty   = max(current_qty, 0)        # negative (oversold) stock never drags the average down
existing_value = existing_qty * avg_cost_piasters
added_value    = qty_added * unit_cost_piasters
new_avg_cost   = (existing_value + added_value) / (existing_qty + qty_added)
                 # falls back to unit_cost_piasters if that denominator is 0
new_current_qty = current_qty + qty_added    # NOT clamped to 0 — the real (possibly negative) qty is kept
```

This is the "item cost" used everywhere a recipe needs a per-unit cost:
`RecipeEditorDialog`'s margin preview, `_deduct_recipe`'s per-sale cost
snapshot, and `stock_service.stock_value_piasters`
(`stock_service.py:319-323`, `Σ current_qty × avg_cost_piasters` over
active items — this is the "قيمة المخزون" figure shown in `DrawerScreen`'s
owner-only "مراجعة البضاعة" / goods-review section,
`drawer_screen.py:227-238`).

There is **no item-level profit figure stored or computed** beyond this —
report-level profit (net sales − active expenses, cash basis, no COGS)
is defined in `CLAUDE.md` §Conventions and `report_service.py`, and is a
separate, coarser figure than this recipe cost.

## Waste, stocktake, and the repair path

- `stock_service.record_waste` (`stock_service.py:257-275`): requires
  `qty > 0` and a non-empty reason; writes a `TYPE_WASTE` movement with
  `qty_delta = -qty` and decrements `current_qty`.
  `stock_service.waste_cost_piasters` (`stock_service.py:278-279`) sums
  `-qty_delta × unit_cost_snapshot_piasters` for waste movements in a
  *business-date* range (`stock_movements_repo.sum_waste_cost_in_range`),
  matching how orders/expenses are ranged elsewhere.
- `stock_service.record_stocktake` (`stock_service.py:282-304`): computes
  `difference = counted_qty − current_qty`; if nonzero, writes a
  `TYPE_ADJUSTMENT` movement for that difference, then sets `current_qty`
  to the counted value directly (not by summing movements).
- `stock_service.recompute_current_qty` (`stock_service.py:310-316`): the
  repair path — recomputes `current_qty` as the sum of all that item's
  `stock_movements.qty_delta` and overwrites the cached value.
  `stock_movements` is documented as "the single source of truth for
  stock quantity," with `stock_items.current_qty` a cached projection
  (`stock_movements_repo.py:1-5`).

## Reorder / low-stock alerts

- **Low-stock definition**: `stock_items_repo.list_low_stock`
  (`stock_items_repo.py:51-54`) — active items where
  `current_qty <= min_qty`. This exact condition is also what drives the
  "منخفض" status badge on the stock tab (negative stock gets its own,
  more severe "سالب" status instead, taking priority).
- **Reorder list** (`reorder_service.build_reorder_list`,
  `reorder_service.py:34-46`): for each low-stock item,
  - `target_qty` = the item's own `target_qty` column if set and `> 0`
    (`stock_items.target_qty`, migration 0016), **else**
    `min_qty × 2` (`_DEFAULT_TARGET_MULTIPLIER = 2.0`, `reorder_service.py:17,28-31`).
  - `suggested_qty = max(0, target_qty − current_qty)`.
  - Supplier is inferred, not stored: the most recent purchase that
    included this stock item
    (`purchases_repo.last_supplier_name_for_stock_item`,
    `purchases_repo.py:64-82`, ordered by `purchase_date DESC, id DESC`,
    `LIMIT 1`); items never purchased (or bought with no supplier) are
    grouped under "بدون مورد" (no supplier).
  - Grouped `{supplier_name: [ReorderLine, ...]}`.
- **`ReorderListDialog`** (`reorder_list_dialog.py:16`): read-only table
  (supplier, item, current, target, suggested), plus a **"نسخ" (copy)**
  button that copies `reorder_service.build_plain_text` to the clipboard
  (grouped by supplier, urgent-supplier-agnostic — this list has no
  urgency concept, unlike `supplies`).
- Target qty can be changed from here: `reorder_service.set_target_qty`
  (`reorder_service.py:49-58`) writes `stock_items.target_qty` directly
  and logs `reorder_target_changed`.
- `InventoryScreen.low_stock_count()` (`inventory_screen.py:244-245`)
  exposes the low-stock count for other screens (e.g. a sidebar badge)
  to query without duplicating the query.

## Supplies (shopping list) — service and screen

Not a stock system: items here have **no quantity tracking**, only a
free-text `quantity_note` (`derby/features/supplies/supplies_service.py:1-8`
docstring).

- **Statuses**: `needed` → `bought` → optionally converted to an expense;
  or `needed` → `dropped` (cancel). `supplies_repo.STATUS_*` constants.
- **Priority**: normal / urgent (`PRIORITY_NORMAL`/`PRIORITY_URGENT`).
- **Screen** (`SuppliesScreen`, `supplies_screen.py:47`): quick-add row
  (name, quantity note, priority, add button); filter (needed / bought /
  all) + free-text search; a scrollable list of cards.
  - **"شراء" (mark bought)** → `supplies_service.mark_bought` (any user).
  - **"تعديل" (edit)** → `SupplyEditDialog`.
  - **"إلغاء" (cancel)**, with a confirm prompt → `supplies_service.cancel_supply`
    (status → `dropped`, never a hard delete — "stays in the audit trail
    and history," `supplies_service.py:81-90`).
  - Once bought, if the owner has `permissions.manage_supplies_costs`
    and it has not already been converted: **"تحويل لمصروف" (convert to
    expense)** → `ConvertToExpenseDialog` → `supplies_service.convert_to_expense`
    (`supplies_service.py:93-130`): owner-only (double-checked at the
    service layer too, raising `PermissionDeniedError` otherwise), the
    supply must be `bought`, cost must be `> 0`; creates a real expense
    (`expenses_service.create_expense`, under the chosen category,
    described with the supply's name) and links it back via
    `supplies_repo.set_cost_and_expense`.
  - **"نسخ القائمة" (copy list)** and **"واتساب" (send via WhatsApp)**:
    both build the same plain-text list of still-needed items (urgent
    marked) via `supplies_service.copy_list_as_text`
    (`supplies_service.py:137-149`); WhatsApp goes through
    `derby/core/integrations/whatsapp.py`'s user-initiated hand-off (no
    HTTP request made by this process — see `CLAUDE.md` §Hard constraint 1).

Supplies and inventory purchases both ultimately can produce an
`expenses` row, but through different categories and different default
descriptions: a formal `stock_service.record_purchase` (paid) files
under "مشتريات"; a converted supply files under whatever category the
owner picks in `ConvertToExpenseDialog` (defaulting to "أدوات شغل" if
present).

## Diagrams

### Stock deduction on sale

```mermaid
sequenceDiagram
    participant UI as POS checkout (pay button)
    participant OS as orders_service.pay()
    participant SS as stock_service.apply_sale_deductions
    participant RR as recipes_repo
    participant SI as stock_items_repo
    participant SM as stock_movements_repo
    participant OR as orders_repo

    UI->>OS: pay(order_id, payment_method)
    OS->>OR: mark_order_paid()
    OS->>SS: apply_sale_deductions(order_id, user_id)
    loop each order_item
        alt kind == product
            SS->>RR: list_recipe_lines(product)
            loop each recipe line (+ each add-on's recipe lines)
                SS->>SI: get_stock_item() / set_qty_and_cost(current_qty - qty_per_unit*multiplier)
                SS->>SM: create_movement(TYPE_SALE, qty_delta<0, ref=order_item)
            end
            SS->>OR: set_cost_at_sale(item_id, total_line_cost)
        else kind == ps_time
            SS->>OR: set_cost_at_sale(item_id, device hourly_cost pro-rated)
        end
    end
    OS->>OS: if cash: drawer_repo.create_entry(TYPE_SALE_CASH, +total)
    OS->>OS: conn.commit() (single transaction)
```

### Reorder / low-stock alert flow

```mermaid
flowchart TD
    A[stock_items_repo.list_low_stock\ncurrent_qty <= min_qty, active only] --> B{For each low-stock item}
    B --> C[target_qty = item.target_qty if set and > 0\nelse min_qty * 2]
    C --> D[suggested_qty = max(0, target_qty - current_qty)]
    D --> E[supplier = purchases_repo.last_supplier_name_for_stock_item\nmost recent purchase line's supplier, else "بدون مورد"]
    E --> F[Group into {supplier: [ReorderLine...]}]
    F --> G[ReorderListDialog table]
    G --> H[نسخ (copy) -> clipboard plain text]
    F -.owner can edit.-> I[reorder_service.set_target_qty\nwrites stock_items.target_qty]
```

## Unconfirmed

- The exact SQL/column definitions for `stock_items.target_qty`
  (migration 0016) and the full `stock_movements`/`recipe_lines`/
  `purchases`/`purchase_lines`/`suppliers` table schemas were inferred
  from repository usage, not read directly from
  `derby/core/db/migrations.py`.
- Whether any screen besides `RecipeEditorDialog` surfaces the recipe
  cost/margin preview (e.g. the product/add-on edit screens that open
  it) was not verified — only the dialog itself was read.
- Whether `InventoryScreen.low_stock_count()` is actually wired into a
  sidebar/dashboard badge was not traced beyond finding the method.
- The exact permission check gating the whole `InventoryScreen` (owner
  only, per its docstring) was not traced to `derby/features/auth/permissions.py`
  — only `SuppliesScreen`'s and `DrawerScreen`'s per-feature permission
  calls were read.
- `derby/features/menu/price_parsing.py` (used by `ConvertToExpenseDialog`
  to parse the typed cost) was not opened; its exact accepted input
  format is assumed from context, not verified.
