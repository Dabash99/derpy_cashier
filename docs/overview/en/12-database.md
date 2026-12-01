# Database

Source of truth: `derby/core/db/migrations.py` (schema, via ordered
migrations keyed off `PRAGMA user_version`) and `derby/core/db/connection.py`
(connection setup). SQLite file at `%APPDATA%\Derby\derby.db`
(`derby/core/utils/paths.py`). Every connection sets
`PRAGMA journal_mode=WAL` and `PRAGMA foreign_keys=ON`
(`derby/core/db/connection.py:connect`). All SQL lives in `*_repo.py`
modules under `derby/core/db/`; feature code never writes raw SQL itself.

## Table of contents

1. [Migration history](#migration-history)
2. [Tables by migration, in full](#tables-by-migration-in-full)
3. [ER diagram](#er-diagram)
4. [Tables × repositories × feature areas matrix](#tables--repositories--feature-areas-matrix)
5. [Unconfirmed](#unconfirmed)

## Migration history

21 migrations total (`derby/core/db/migrations.py:MIGRATIONS`), applied in
order by `run_pending_migrations`, each wrapped in its own `BEGIN`/`COMMIT`
and recorded by bumping `PRAGMA user_version` to the migration's 1-based
index. The file's own rule, stated in its module docstring and in
`CLAUDE.md`, is "always append, never edit a past migration" — migration
0011 exists specifically to repair a case where that rule was broken once,
early in development (see below).

| # | Function | What it does | Kind |
|---|-----------|---------------|------|
| 0001 | `_migration_0001_initial` | Creates `users`, `settings`, `audit_log` | Additive (new tables) |
| 0002 | `_migration_0002_menu` | Creates `categories`, `products`, `addon_groups`, `addons`, `product_addon_groups` | Additive |
| 0003 | `_migration_0003_cashier` | Creates `tables`, `orders`, `order_items`, `order_item_addons`; 4 indexes + 2 unique partial indexes; seeds `next_invoice_no` setting and 3 default tables | Additive |
| 0004 | `_migration_0004_playstation` | Creates `ps_devices`, `ps_sessions`; **adds `order_items.ps_session_id`**; 2 indexes + 2 unique partial indexes; 2 triggers enforcing orders can't have both `table_id` and `device_id`; seeds `ps_long_session_hours` setting and 2 default devices | Mixed: additive tables + evolves `order_items` (new column) + evolves `orders` (new triggers on existing table) |
| 0005 | `_migration_0005_expenses` | Creates `expense_categories`, `recurring_expenses`, `expenses`; 2 indexes (one on the existing `orders` table); seeds 6 default expense categories | Additive (+ one index on `orders`) |
| 0006 | `_migration_0006_closing` | Creates `day_closures`, `backup_log`; 2 indexes; seeds 5 settings | Additive |
| 0007 | `_migration_0007_supplies` | Creates `supplies`; 1 index | Additive |
| 0008 | `_migration_0008_order_label` | **Adds `orders.label`** | Evolves `orders` |
| 0009 | `_migration_0009_inventory` | Creates `stock_items`, `suppliers`, `purchases`, `purchase_lines`, `recipe_lines`, `stock_movements`, `drawer_entries`, `drawer_counts`; **adds `order_items.cost_at_sale_piasters`** and **`ps_devices.hourly_cost_piasters`**; 7 indexes; seeds a "مشتريات" expense category; **backfills `drawer_entries`** from every existing paid-cash order and active expense (marked `is_historical=1`) | Mixed: additive tables + evolves `order_items`/`ps_devices` + data backfill |
| 0010 | `_migration_0010_stock_movement_business_date` | **Adds `stock_movements.business_date`**; backfills it for every existing row using the same `business_date()` rule as orders/expenses; 1 index | Evolves `stock_movements` + data backfill |
| 0011 | `_migration_0011_drawer_entries_is_historical_repair` | Defensive repair: adds `drawer_entries.is_historical` **only if `PRAGMA table_info` shows it's missing** (real-world schema drift from editing migration 0009 in place during early dev, before any release shipped — a no-op on any DB created from the current migrations.py); if added, backfills every existing row to historical | Repair / defensive evolution of `drawer_entries` |
| 0012 | `_migration_0012_audit_log_v2` | **Adds to `audit_log`**: `business_date`, `user_name`, `entity_type`, `entity_id`, `summary_ar`, `details_json`, `severity`; backfills `business_date`/`user_name` for existing rows; 5 indexes; **2 triggers making `audit_log` append-only** (UPDATE/DELETE both `RAISE(ABORT)`) | Evolves `audit_log` (columns + triggers) + data backfill |
| 0013 | `_migration_0013_backups_v2` | **Adds to `backup_log`**: `app_version`, `schema_version`; seeds 4 settings | Evolves `backup_log` |
| 0014 | `_migration_0014_shifts_employees_payroll` | Creates `shifts`, `employees`, `attendance`, `payroll_lines`, `payroll_payments`; **adds `orders.shift_id`** and **`drawer_entries.shift_id`**; 6 indexes; seeds `require_open_shift` setting and a "مرتبات" expense category | Mixed: additive tables + evolves `orders`/`drawer_entries` |
| 0015 | `_migration_0015_customers_credit` | Creates `customers`, `customer_ledger`, `extra_drawer_entries`; **adds `orders.customer_id`**; 4 indexes; seeds 3 settings | Mixed: additive tables + evolves `orders` |
| 0016 | `_migration_0016_extras` | Creates `discount_presets`; **adds `stock_items.target_qty`**; 1 index; seeds 10 settings (alert toggles/thresholds) | Mixed: additive table + evolves `stock_items` |
| 0017 | `_migration_0017_window_fullscreen` | Seeds `window_fullscreen` setting only — no schema change | Data-only (settings seed) |
| 0018 | `_migration_0018_ps_matches` | **Adds to `ps_devices`**: `single_match_price_piasters`, `multi_match_price_piasters`; creates `ps_matches`; 1 index + 1 unique partial index; **rebuilds `order_items`** (SQLite cannot `ALTER` a `CHECK` constraint) to widen `kind`'s CHECK to include `'ps_match'` and add the new nullable `ps_match_id` column, in the same rebuild — copies every existing row across, drops the old table, renames the new one | Mixed: additive table (`ps_matches`) + evolves `ps_devices` (new columns) + rebuilds `order_items` (CHECK widened + new column) |
| 0019 | `_migration_0019_ps_prepaid` | Creates `ps_prepaid_timers`; 1 index + 1 unique partial index; **adds to `ps_sessions`**: `is_prepaid`, `prepaid_timer_id`, `prepaid_event_kind`, `minimum_waived`; 1 index; seeds 4 settings (`ps_alarm_sound_enabled`, `ps_prewarn_minutes`, `ps_alarm_repeat_seconds`, `ps_prepaid_last_mode`) | Mixed: additive table (`ps_prepaid_timers`) + evolves `ps_sessions` (new columns) + settings seed |
| 0020 | `_migration_0020_menu_archiving` | **Adds to `products`, `categories`, `addon_groups`, `addons`** (all four, same three columns each): `is_archived` (`INTEGER NOT NULL DEFAULT 0`), `archived_at_utc` (`TEXT`), `archived_name`/`archived_name_ar` (`TEXT`, products uses the `_ar` suffix, the other three don't); 4 indexes (`idx_<table>_is_archived`, one per table) | Evolves `products`/`categories`/`addon_groups`/`addons` (new columns + indexes, no new table) |
| 0021 | `_migration_0021_ps_alarm_sound_volume` | Seeds 2 settings only — no schema change: `ps_alarm_sound` (`""`, meaning "use the first/best bundled file", resolved at point of use by `ps_alarm_catalog.default_sound_key()`) and `ps_alarm_volume` (`"100"`) | Data-only (settings seed) |

Migrations that **evolve** a table created by an earlier migration (new
column, new index, new trigger, or a backfill of existing rows), rather
than only creating new tables, are: 0004, 0005 (index only), 0008, 0009,
0010, 0011, 0012, 0013, 0014, 0015, 0016, 0018, 0019, 0020. Migrations
that are **purely additive** (new tables/indexes only, no touch to a
prior table's shape): 0001, 0002, 0003, 0006, 0007. Migrations 0017 and
0021 touch no schema at all, only `settings` data. Migration 0018 is the
only one that **rebuilds** a table outright (`order_items`) rather than
evolving it with `ALTER TABLE`, because SQLite has no `ALTER`-time way to
widen a `CHECK` constraint.

## Tables by migration, in full

Column lists below are each table's **final** shape (including columns
added by later migrations), grouped under the migration that first
created the table; a "Later additions" line under a table notes which
migration added which column.

### Migration 0001 — initial

**`users`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `role` TEXT NOT NULL CHECK IN ('owner','cashier')
- `pin_hash` BLOB NOT NULL
- `pin_salt` BLOB NOT NULL
- `is_active` INTEGER NOT NULL DEFAULT 1
- `failed_attempts` INTEGER NOT NULL DEFAULT 0
- `locked_until_utc` TEXT
- `created_at_utc` TEXT NOT NULL

**`settings`** — key/value store, all defaults applied at startup by `settings_repo.ensure_defaults`
- `key` TEXT PK
- `value` TEXT

**`audit_log`** (see migration 0012 for the columns added later)
- `id` INTEGER PK AUTOINCREMENT
- `at_utc` TEXT NOT NULL
- `user_id` INTEGER → `users.id`
- `action` TEXT NOT NULL
- `details` TEXT
- Later additions (0012): `business_date` TEXT, `user_name` TEXT,
  `entity_type` TEXT, `entity_id` INTEGER, `summary_ar` TEXT,
  `details_json` TEXT, `severity` TEXT NOT NULL DEFAULT 'info'
- Append-only since 0012: triggers `trg_audit_log_no_update` /
  `trg_audit_log_no_delete` abort any UPDATE/DELETE.

### Migration 0002 — menu

**`categories`** (see migration 0020 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- Later additions (0020, menu delete/archive): `is_archived` INTEGER
  NOT NULL DEFAULT 0, `archived_at_utc` TEXT, `archived_name` TEXT
- Index (0020): `idx_categories_is_archived`

**`products`** (see migration 0020 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `category_id` INTEGER NOT NULL → `categories.id`
- `name_ar` TEXT NOT NULL
- `name_en` TEXT
- `price_piasters` INTEGER NOT NULL CHECK ≥ 0
- `image_file` TEXT
- `is_active` INTEGER NOT NULL DEFAULT 1
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `needs_price_review` INTEGER NOT NULL DEFAULT 0
- `created_at_utc` TEXT NOT NULL
- `updated_at_utc` TEXT NOT NULL
- UNIQUE (`category_id`, `name_ar`)
- Later additions (0020, menu delete/archive): `is_archived` INTEGER
  NOT NULL DEFAULT 0, `archived_at_utc` TEXT, `archived_name_ar` TEXT
- Index (0020): `idx_products_is_archived`

**`addon_groups`** (see migration 0020 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `min_select` INTEGER NOT NULL DEFAULT 0
- `max_select` INTEGER
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- Later additions (0020): `is_archived` INTEGER NOT NULL DEFAULT 0,
  `archived_at_utc` TEXT, `archived_name` TEXT
- Index (0020): `idx_addon_groups_is_archived`

**`addons`** (see migration 0020 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `group_id` INTEGER NOT NULL → `addon_groups.id`
- `name` TEXT NOT NULL
- `price_delta_piasters` INTEGER NOT NULL CHECK ≥ 0
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- Later additions (0020): `is_archived` INTEGER NOT NULL DEFAULT 0,
  `archived_at_utc` TEXT, `archived_name` TEXT
- Index (0020): `idx_addons_is_archived`

**`product_addon_groups`** (join table)
- `product_id` INTEGER NOT NULL → `products.id`
- `group_id` INTEGER NOT NULL → `addon_groups.id`
- PK (`product_id`, `group_id`)

### Migration 0003 — cashier (tables, orders, order_items)

**`tables`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1

**`orders`** (see later migrations for columns added after 0003)
- `id` INTEGER PK AUTOINCREMENT
- `invoice_no` INTEGER — unique when not NULL (`idx_orders_invoice_no`)
- `table_id` INTEGER → `tables.id`
- `device_id` INTEGER — PlayStation device, added meaning in migration 0004 → `ps_devices.id`
- `status` TEXT NOT NULL CHECK IN ('open','paid','cancelled','void')
- `opened_at_utc` TEXT NOT NULL
- `opened_by` INTEGER NOT NULL → `users.id`
- `paid_at_utc` TEXT
- `paid_by` INTEGER → `users.id`
- `business_date` TEXT
- `subtotal_piasters` INTEGER NOT NULL DEFAULT 0
- `discount_piasters` INTEGER NOT NULL DEFAULT 0
- `discount_reason` TEXT
- `discount_approved_by` INTEGER → `users.id`
- `total_piasters` INTEGER NOT NULL DEFAULT 0
- `payment_method` TEXT CHECK IN ('cash','instapay') OR NULL
- `voided_at_utc` TEXT
- `voided_by` INTEGER → `users.id`
- `void_reason` TEXT
- `note` TEXT
- Later additions: `label` TEXT (0008), `shift_id` INTEGER → `shifts.id` (0014),
  `customer_id` INTEGER → `customers.id` (0015)
- Indexes: `idx_orders_status`, `idx_orders_business_date`,
  `idx_orders_table_status`, `idx_orders_business_date_status` (0005),
  `idx_orders_shift_id` (0014), `idx_orders_customer_id` (0015)
- Unique partial indexes: one open order per table
  (`idx_orders_one_open_per_table`, `table_id IS NOT NULL AND status='open'`),
  one open order per device (`idx_orders_one_open_per_device`, 0004),
  and `idx_orders_invoice_no` (`invoice_no IS NOT NULL`)
- Triggers (0004): `trg_orders_table_device_exclusive_insert` /
  `..._update` abort if both `table_id` and `device_id` are set — an
  order is exactly one of dine-in table, PS device, or takeaway (both NULL).

**`order_items`** (`kind` CHECK widened at 0018 — see that migration's
note on why it required a full table rebuild rather than a plain
`ALTER TABLE`)
- `id` INTEGER PK AUTOINCREMENT
- `order_id` INTEGER NOT NULL → `orders.id`
- `kind` TEXT NOT NULL CHECK IN ('product','ps_time','ps_match') (widened from `('product','ps_time')` by 0018)
- `product_id` INTEGER → `products.id`
- `name_snapshot` TEXT NOT NULL
- `unit_price_snapshot_piasters` INTEGER NOT NULL
- `qty` INTEGER NOT NULL CHECK BETWEEN 1 AND 99
- `line_total_piasters` INTEGER NOT NULL
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- Later additions: `ps_session_id` INTEGER → `ps_sessions.id` (0004),
  `cost_at_sale_piasters` INTEGER (0009), `ps_match_id` INTEGER →
  `ps_matches.id` (0018)
- Index: `idx_order_items_order_id`

**`order_item_addons`**
- `id` INTEGER PK AUTOINCREMENT
- `order_item_id` INTEGER NOT NULL → `order_items.id`
- `addon_id` INTEGER → `addons.id`
- `name_snapshot` TEXT NOT NULL
- `price_delta_snapshot_piasters` INTEGER NOT NULL

Seeds: `settings.next_invoice_no = '1'`; 3 default tables (`ترابيزة 1-3`).

### Migration 0004 — playstation

**`ps_devices`** (see migrations 0009/0018 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `single_rate_piasters_per_hour` INTEGER NOT NULL DEFAULT 0
- `multi_rate_piasters_per_hour` INTEGER NOT NULL DEFAULT 0
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- Later additions: `hourly_cost_piasters` INTEGER NOT NULL DEFAULT 0
  (0009), `single_match_price_piasters` INTEGER NOT NULL DEFAULT 0 (0018),
  `multi_match_price_piasters` INTEGER NOT NULL DEFAULT 0 (0018)

**`ps_sessions`** (see migration 0019 for the columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `device_id` INTEGER NOT NULL → `ps_devices.id`
- `order_id` INTEGER NOT NULL → `orders.id`
- `mode` TEXT NOT NULL CHECK IN ('single','multi')
- `started_at_utc` TEXT NOT NULL
- `stopped_at_utc` TEXT
- `rate_snapshot_piasters_per_hour` INTEGER NOT NULL
- `device_name_snapshot` TEXT NOT NULL
- `actual_minutes` INTEGER
- `billed_minutes` INTEGER
- `price_piasters` INTEGER
- `order_item_id` INTEGER → `order_items.id`
- `is_final` INTEGER NOT NULL DEFAULT 0
- `started_by` INTEGER NOT NULL → `users.id`
- `stopped_by` INTEGER → `users.id`
- `voided_at_utc` TEXT
- `voided_by` INTEGER → `users.id`
- Later additions (0019, PlayStation prepaid time): `is_prepaid` INTEGER
  NOT NULL DEFAULT 0, `prepaid_timer_id` INTEGER →
  `ps_prepaid_timers.id`, `prepaid_event_kind` TEXT CHECK IN
  ('start','extend') OR NULL, `minimum_waived` INTEGER NOT NULL DEFAULT 0
  (used only by "كمّل بالساعة" — see `04-playstation.md`)
- Indexes: `idx_ps_sessions_device_stopped`, `idx_ps_sessions_order_id`,
  `idx_ps_sessions_prepaid_timer_id` (0019)
- Unique partial index: one running session per device
  (`idx_ps_sessions_one_running_per_device`, `stopped_at_utc IS NULL`)

Also adds `order_items.ps_session_id` (see migration 0003's table above),
the `orders` table/device exclusivity triggers, the one-open-order-per-
device unique index, seeds `ps_long_session_hours` setting and 2 default
devices (`بلاي ستيشن 1`/`2`).

### Migration 0005 — expenses

**`expense_categories`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1

**`recurring_expenses`**
- `id` INTEGER PK AUTOINCREMENT
- `category_id` INTEGER NOT NULL → `expense_categories.id`
- `name` TEXT NOT NULL
- `amount_piasters` INTEGER NOT NULL CHECK > 0
- `day_of_month` INTEGER NOT NULL CHECK BETWEEN 1 AND 31
- `is_active` INTEGER NOT NULL DEFAULT 1
- `last_generated_month` TEXT
- `created_at_utc` TEXT NOT NULL

**`expenses`**
- `id` INTEGER PK AUTOINCREMENT
- `category_id` INTEGER NOT NULL → `expense_categories.id`
- `amount_piasters` INTEGER NOT NULL CHECK > 0
- `expense_date` TEXT NOT NULL
- `description` TEXT
- `receipt_file` TEXT
- `recurring_id` INTEGER → `recurring_expenses.id`
- `status` TEXT NOT NULL CHECK IN ('active','void')
- `void_reason` TEXT
- `voided_by` INTEGER → `users.id`
- `voided_at_utc` TEXT
- `replaced_by_id` INTEGER → `expenses.id` (self-reference: a voided
  expense's replacement)
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_expenses_date_status`

Also adds `idx_orders_business_date_status` on `orders`. Seeds 6 default
expense categories.

### Migration 0006 — closing

**`day_closures`**
- `id` INTEGER PK AUTOINCREMENT
- `business_date` TEXT NOT NULL UNIQUE
- `revision` INTEGER NOT NULL DEFAULT 1
- `built_at_utc` TEXT NOT NULL
- `trigger` TEXT NOT NULL CHECK IN ('auto','catchup','manual','exit')
- `report_text` TEXT NOT NULL
- `invoice_count` INTEGER NOT NULL DEFAULT 0
- `net_sales_piasters` INTEGER NOT NULL DEFAULT 0
- `expenses_piasters` INTEGER NOT NULL DEFAULT 0
- `profit_piasters` INTEGER NOT NULL DEFAULT 0
- `open_orders_count` INTEGER NOT NULL DEFAULT 0
- `running_sessions_count` INTEGER NOT NULL DEFAULT 0
- `backup_file_name` TEXT
- `backup_primary_status` TEXT
- `backup_secondary_status` TEXT CHECK IN ('ok','failed','skipped','pending') OR NULL
- `backup_message` TEXT
- `sent_at_utc` TEXT
- `sent_by` INTEGER → `users.id`
- `stale` INTEGER NOT NULL DEFAULT 0
- Index: `idx_day_closures_business_date`

**`backup_log`** (see migration 0013 for columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `at_utc` TEXT NOT NULL
- `kind` TEXT NOT NULL CHECK IN ('daily','manual','exit')
- `target` TEXT NOT NULL CHECK IN ('primary','secondary')
- `path` TEXT
- `size_bytes` INTEGER
- `sha256` TEXT
- `verified` INTEGER NOT NULL DEFAULT 0
- `status` TEXT NOT NULL
- `error` TEXT
- Later additions (0013): `app_version` TEXT, `schema_version` INTEGER
- Index: `idx_backup_log_target_verified`

Seeds 5 settings (`closing_enabled`, `backup_keep_count`,
`whatsapp_method`, `last_exit_backup_utc`, `app_first_run_date`).

### Migration 0007 — supplies

**`supplies`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `quantity_note` TEXT
- `priority` TEXT NOT NULL CHECK IN ('عادي','مستعجل')
- `status` TEXT NOT NULL CHECK IN ('needed','bought','dropped')
- `note` TEXT
- `added_by` INTEGER NOT NULL → `users.id`
- `added_at_utc` TEXT NOT NULL
- `bought_by` INTEGER → `users.id`
- `bought_at_utc` TEXT
- `cost_piasters` INTEGER
- `expense_id` INTEGER → `expenses.id`
- Index: `idx_supplies_status_priority`

### Migration 0008 — order_label

Evolves `orders`: adds `label` TEXT (optional free-text label for a
takeaway order).

### Migration 0009 — inventory

**`stock_items`** (see migration 0016 for the column added after)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL UNIQUE
- `unit` TEXT NOT NULL CHECK IN ('g','kg','ml','l','piece')
- `current_qty` REAL NOT NULL DEFAULT 0
- `min_qty` REAL NOT NULL DEFAULT 0
- `avg_cost_piasters` REAL NOT NULL DEFAULT 0 — a per-gram/ml cost is
  routinely fractional, so unlike other money fields this is REAL, not
  an integer piaster count
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- Later addition: `target_qty` REAL (0016)

**`suppliers`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `phone` TEXT
- `notes` TEXT
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL

**`purchases`**
- `id` INTEGER PK AUTOINCREMENT
- `supplier_id` INTEGER → `suppliers.id`
- `purchase_date` TEXT NOT NULL
- `total_cost_piasters` INTEGER NOT NULL DEFAULT 0
- `is_paid` INTEGER NOT NULL DEFAULT 0
- `expense_id` INTEGER → `expenses.id`
- `note` TEXT
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_purchases_paid`

**`purchase_lines`**
- `id` INTEGER PK AUTOINCREMENT
- `purchase_id` INTEGER NOT NULL → `purchases.id`
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `qty` REAL NOT NULL CHECK > 0
- `unit_cost_piasters` REAL NOT NULL
- `total_cost_piasters` INTEGER NOT NULL
- Index: `idx_purchase_lines_purchase`

**`recipe_lines`**
- `id` INTEGER PK AUTOINCREMENT
- `owner_type` TEXT NOT NULL CHECK IN ('product','addon') — polymorphic,
  no FK (SQLite can't target "whichever table owner_type names")
- `owner_id` INTEGER NOT NULL — `products.id` or `addons.id`, per `owner_type`
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `qty_per_unit` REAL NOT NULL CHECK > 0
- UNIQUE (`owner_type`, `owner_id`, `stock_item_id`)
- Index: `idx_recipe_lines_owner`

**`stock_movements`** (see migration 0010 for the column added after)
- `id` INTEGER PK AUTOINCREMENT
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `movement_type` TEXT NOT NULL CHECK IN ('purchase','sale','waste','adjustment','return')
- `qty_delta` REAL NOT NULL
- `unit_cost_snapshot_piasters` REAL NOT NULL DEFAULT 0
- `ref_type` TEXT
- `ref_id` INTEGER — polymorphic ref (e.g. to a `purchases`/`orders` row), no FK
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- Later addition: `business_date` TEXT (0010)
- Indexes: `idx_stock_movements_item_date`, `idx_stock_movements_ref`,
  `idx_stock_movements_business_date` (0010)

**`drawer_entries`** (see migrations 0011/0014 for columns added after)
- `id` INTEGER PK AUTOINCREMENT
- `entry_type` TEXT NOT NULL CHECK IN ('opening','sale_cash','expense','purchase','deposit','withdrawal','refund','count_adjustment')
- `amount_delta_piasters` INTEGER NOT NULL
- `ref_type` TEXT
- `ref_id` INTEGER — polymorphic ref, no FK
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- Later additions: `is_historical` INTEGER NOT NULL DEFAULT 0 (added by
  0009 originally — see migration 0011's defensive repair note below —
  and `shift_id` INTEGER → `shifts.id` (0014)
- Index: `idx_drawer_entries_created_at`, `idx_drawer_entries_shift_id` (0014)

**`drawer_counts`**
- `id` INTEGER PK AUTOINCREMENT
- `expected_piasters` INTEGER NOT NULL
- `counted_piasters` INTEGER NOT NULL
- `difference_piasters` INTEGER NOT NULL
- `denominations_json` TEXT
- `user_id` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_drawer_counts_created_at`

Also adds `order_items.cost_at_sale_piasters` and
`ps_devices.hourly_cost_piasters`; seeds a "مشتريات" expense category;
backfills `drawer_entries` from pre-existing paid-cash orders and active
expenses (`is_historical=1`).

### Migration 0010 — stock_movement_business_date

Evolves `stock_movements`: adds `business_date` TEXT, backfilled for
every existing row via `business_date()` + `business_close_time`
(the same rule orders/expenses use); adds `idx_stock_movements_business_date`.

### Migration 0011 — drawer_entries_is_historical_repair

Defensive, conditional repair of `drawer_entries` (see table above) —
adds `is_historical` only if genuinely missing on this DB, then marks
every existing row historical. A no-op on any database created from the
current migrations.py (the column already exists from 0009).

### Migration 0012 — audit_log_v2

Evolves `audit_log` (see table above): adds `business_date`, `user_name`,
`entity_type`, `entity_id`, `summary_ar`, `details_json`, `severity`;
backfills `business_date`/`user_name`; adds 5 indexes; adds the two
append-only triggers.

### Migration 0013 — backups_v2

Evolves `backup_log`: adds `app_version`, `schema_version`; seeds 4
settings (`backup_monthly_keep_count`, `backup_warning_days`,
`backup_auto_hours`, `backup_on_exit_enabled`).

### Migration 0014 — shifts_employees_payroll

**`shifts`**
- `id` INTEGER PK AUTOINCREMENT
- `user_id` INTEGER NOT NULL → `users.id`
- `business_date` TEXT NOT NULL
- `opened_at_utc` TEXT NOT NULL
- `closed_at_utc` TEXT
- `opening_cash_piasters` INTEGER NOT NULL DEFAULT 0
- `counted_cash_piasters` INTEGER
- `expected_cash_piasters` INTEGER
- `difference_piasters` INTEGER
- `notes` TEXT
- `status` TEXT NOT NULL CHECK IN ('open','closed')
- `handed_over_to_user_id` INTEGER → `users.id`
- Indexes: `idx_shifts_user_status`, `idx_shifts_business_date`

**`employees`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `phone` TEXT
- `job_title` TEXT
- `pay_type` TEXT NOT NULL CHECK IN ('daily','monthly')
- `base_amount_piasters` INTEGER NOT NULL CHECK ≥ 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- `linked_user_id` INTEGER → `users.id`
- `created_at_utc` TEXT NOT NULL

**`attendance`**
- `id` INTEGER PK AUTOINCREMENT
- `employee_id` INTEGER NOT NULL → `employees.id`
- `business_date` TEXT NOT NULL
- `clock_in_utc` TEXT
- `clock_out_utc` TEXT
- `note` TEXT
- `corrected_by` INTEGER → `users.id`
- `correction_reason` TEXT
- `created_at_utc` TEXT NOT NULL
- Index: `idx_attendance_employee_date`

**`payroll_lines`**
- `id` INTEGER PK AUTOINCREMENT
- `employee_id` INTEGER NOT NULL → `employees.id`
- `kind` TEXT NOT NULL CHECK IN ('advance','deduction','bonus')
- `amount_piasters` INTEGER NOT NULL CHECK > 0
- `line_date` TEXT NOT NULL
- `note` TEXT
- `applied_in_payment_id` INTEGER → `payroll_payments.id`
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_payroll_lines_employee`

**`payroll_payments`**
- `id` INTEGER PK AUTOINCREMENT
- `employee_id` INTEGER NOT NULL → `employees.id`
- `year_month` TEXT NOT NULL
- `base_piasters` INTEGER NOT NULL DEFAULT 0
- `bonuses_piasters` INTEGER NOT NULL DEFAULT 0
- `advances_piasters` INTEGER NOT NULL DEFAULT 0
- `deductions_piasters` INTEGER NOT NULL DEFAULT 0
- `net_piasters` INTEGER NOT NULL DEFAULT 0
- `payment_method` TEXT NOT NULL CHECK IN ('cash','instapay')
- `expense_id` INTEGER → `expenses.id`
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_payroll_payments_employee_month`

Also adds `orders.shift_id` and `drawer_entries.shift_id`; seeds
`require_open_shift` setting and a "مرتبات" expense category.

### Migration 0015 — customers_credit

**`customers`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `phone` TEXT
- `notes` TEXT
- `credit_limit_piasters` INTEGER
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- Index: `idx_customers_active_name`

**`customer_ledger`** — append-only by convention (never UPDATEd/DELETEd;
a correction is a new `reversal` row)
- `id` INTEGER PK AUTOINCREMENT
- `customer_id` INTEGER NOT NULL → `customers.id`
- `business_date` TEXT NOT NULL
- `entry_type` TEXT NOT NULL CHECK IN ('charge','payment','adjustment','reversal')
- `amount_piasters` INTEGER NOT NULL
- `order_id` INTEGER → `orders.id`
- `payment_method` TEXT CHECK IN ('cash','instapay') OR NULL
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- Indexes: `idx_customer_ledger_customer`, `idx_customer_ledger_business_date`

**`extra_drawer_entries`** — a second, parallel append-only cash ledger
for `customer_payment_cash`, kept separate because `drawer_entries.entry_type`'s
CHECK constraint can't be widened via SQLite `ALTER TABLE`
- `id` INTEGER PK AUTOINCREMENT
- `entry_type` TEXT NOT NULL CHECK IN ('customer_payment_cash')
- `amount_delta_piasters` INTEGER NOT NULL
- `ref_type` TEXT
- `ref_id` INTEGER
- `shift_id` INTEGER → `shifts.id` (no FK declared in SQL, but used as one)
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- Index: `idx_extra_drawer_entries_created_at`

Also adds `orders.customer_id`; seeds 3 settings
(`cashiers_may_sell_on_credit`, `default_customer_credit_limit_piasters`,
`customer_overdue_days`).

### Migration 0016 — extras

**`discount_presets`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `kind` TEXT NOT NULL CHECK IN ('percent','fixed')
- `amount` INTEGER NOT NULL CHECK > 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `created_at_utc` TEXT NOT NULL
- Index: `idx_discount_presets_active`

Also adds `stock_items.target_qty` REAL (nullable; defaults to
`min_qty * 2` at read time when unset — see
`derby/features/inventory/reorder_service.py`, not `derby/features/supplies`);
seeds 10 alert-related settings.

### Migration 0017 — window_fullscreen

No schema change — seeds `settings.window_fullscreen = '0'` only.

### Migration 0018 — ps_matches

Adds `ps_devices.single_match_price_piasters` /
`multi_match_price_piasters` (see migration 0004's table above).

**`ps_matches`**
- `id` INTEGER PK AUTOINCREMENT
- `device_id` INTEGER NOT NULL → `ps_devices.id`
- `order_id` INTEGER NOT NULL → `orders.id`
- `mode` TEXT NOT NULL CHECK IN ('single','multi')
- `price_snapshot_piasters` INTEGER NOT NULL
- `device_name_snapshot` TEXT NOT NULL
- `order_item_id` INTEGER → `order_items.id`
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- `voided_at_utc` TEXT
- `voided_by` INTEGER → `users.id`
- Index: `idx_ps_matches_order_id`
- Unique partial index: one active (non-voided) line per
  order/device/mode/price (`idx_ps_matches_active_line`, `(order_id,
  device_id, mode, price_snapshot_piasters) WHERE voided_at_utc IS
  NULL`) — the merge key `ps_matches_repo.find_active_line` looks up
  before bumping an existing line's `order_items.qty` instead of
  creating a new row (see `04-playstation.md`'s Matches section)

Also **rebuilds `order_items`** (see migration 0003's table above for
its final shape): SQLite cannot `ALTER` a `CHECK` constraint, so
`order_items.kind`'s CHECK is widened to add `'ps_match'` by creating
`order_items_new` with the new shape (also adding the new, nullable
`ps_match_id` column in the same pass), copying every existing row
across column-by-column, dropping the old `order_items`, renaming the
new table into place, and recreating `idx_order_items_order_id`.

### Migration 0019 — ps_prepaid

Adds to `ps_sessions`: `is_prepaid`, `prepaid_timer_id`,
`prepaid_event_kind`, `minimum_waived` (see migration 0004's table
above).

**`ps_prepaid_timers`**
- `id` INTEGER PK AUTOINCREMENT
- `device_id` INTEGER NOT NULL → `ps_devices.id`
- `mode` TEXT NOT NULL CHECK IN ('single','multi')
- `device_name_snapshot` TEXT NOT NULL
- `started_at_utc` TEXT NOT NULL
- `status` TEXT NOT NULL CHECK IN ('running','stopped') DEFAULT 'running'
- `ended_reason` TEXT CHECK IN ('stopped_early','converted','voided') OR NULL
- `prewarned_at_utc` TEXT
- `alarm_acknowledged_at_utc` TEXT
- `stopped_at_utc` TEXT
- `stopped_by` INTEGER → `users.id`
- `started_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- Index: `idx_ps_prepaid_timers_device_id`
- Unique partial index: one running timer per device
  (`idx_ps_prepaid_timers_one_running_per_device`, `status = 'running'`
  — the prepaid-time analogue of `ps_sessions`'
  `idx_ps_sessions_one_running_per_device` above; a device can have at
  most one running `ps_sessions` row **and** at most one running
  `ps_prepaid_timers` row at the same time, but never both at once —
  enforced in code, not by a cross-table constraint, since SQLite has
  no way to express that across two tables)

A `ps_prepaid_timers` row is never deleted — it is only ever marked
`stopped` with an `ended_reason`, the same "never delete, mark instead"
discipline `ps_sessions`/`ps_matches` use. Each money event on a timer
(the initial start, or a later "تمديد بمبلغ" extension) is its own
**separate**, terminal `ps_sessions` row (`is_prepaid=1`,
`prepaid_timer_id` pointing back at this table, `prepaid_event_kind`
`'start'` or `'extend'`) rather than a running total kept on this table
— see `04-playstation.md`'s Prepaid time section for the full reasoning
and the countdown math. Seeds 4 settings: `ps_alarm_sound_enabled`
(`"1"`), `ps_prewarn_minutes` (`"5"`), `ps_alarm_repeat_seconds`
(`"10"`), `ps_prepaid_last_mode` (`"single"`).

### Migration 0020 — menu_archiving

Owner-only delete/archive for the menu (see `derby/features/menu/menu_service.py`
and `03-screens-pos-menu-tables.md`'s "Delete, archive, and restore"
section). Adds the same three columns to all four menu tables (see each
table's definition above): `is_archived` INTEGER NOT NULL DEFAULT 0,
`archived_at_utc` TEXT, and `archived_name`/`archived_name_ar` TEXT
(`products` uses the `_ar`-suffixed name, matching its existing
`name_ar`; `categories`/`addon_groups`/`addons` use the plain
`archived_name`) — plus one `idx_<table>_is_archived` index per table.
No new table, no backfill (every existing row simply defaults to
`is_archived=0`). An archived row is renamed to
`"<name> (محذوف #id)"` at the moment it's archived, freeing its
original name for reuse immediately — see the module docstring quoted
in `03-screens-pos-menu-tables.md` for why a rename, not a separate
"deleted" flag alone, is what makes that possible without touching
`products`' `UNIQUE(category_id, name_ar)` constraint.

### Migration 0021 — ps_alarm_sound_volume

No schema change — seeds two settings only: `ps_alarm_sound` (`""`,
meaning "use the first/best bundled file", resolved at the point of use
by `ps_alarm_catalog.default_sound_key()` rather than baked into this
migration, since the actual default file depends on what `assets/alarm`
contains) and `ps_alarm_volume` (`"100"`). Backs the PlayStation prepaid
alarm's move from a plain `winsound.MessageBeep` to real MCI-based sound
file playback with an owner-adjustable volume — see
`13-background-timers.md`'s prepaid alarm scheduler section and
`10-settings.md`'s "Prepaid alarm sound file" section.

## ER diagram

Grouped for readability: menu/catalog, cashier/orders, PlayStation,
inventory, cash/drawer, people/HR, and reporting-adjacent tables are
shown with their real foreign keys. `settings`, `audit_log`,
`backup_log`, `discount_presets`, `recurring_expenses`, `suppliers`,
`supplies`, `purchases`/`purchase_lines`, `drawer_counts`, and
`extra_drawer_entries` are simplified or omitted from the diagram body
where they would only add clutter without a central FK story; their
columns are fully documented above. `PS_MATCHES` and
`PS_PREPAID_TIMERS` (migrations 0018/0019) are included in full, since
they are new, central to the PlayStation feature area, and have real
foreign keys worth showing.

```mermaid
erDiagram
    USERS ||--o{ ORDERS : "opened_by/paid_by"
    USERS ||--o{ AUDIT_LOG : "user_id"
    USERS ||--o{ SHIFTS : "user_id"
    USERS ||--o{ EMPLOYEES : "linked_user_id"

    CATEGORIES ||--o{ PRODUCTS : "category_id"
    PRODUCTS ||--o{ ORDER_ITEMS : "product_id"
    PRODUCTS }o--o{ ADDON_GROUPS : "product_addon_groups"
    ADDON_GROUPS ||--o{ ADDONS : "group_id"

    TABLES ||--o{ ORDERS : "table_id"
    ORDERS ||--o{ ORDER_ITEMS : "order_id"
    ORDER_ITEMS ||--o{ ORDER_ITEM_ADDONS : "order_item_id"
    ADDONS ||--o{ ORDER_ITEM_ADDONS : "addon_id"

    PS_DEVICES ||--o{ ORDERS : "device_id"
    PS_DEVICES ||--o{ PS_SESSIONS : "device_id"
    ORDERS ||--o{ PS_SESSIONS : "order_id"
    PS_SESSIONS ||--o| ORDER_ITEMS : "order_item_id / ps_session_id"

    PS_DEVICES ||--o{ PS_MATCHES : "device_id"
    ORDERS ||--o{ PS_MATCHES : "order_id"
    PS_MATCHES ||--o| ORDER_ITEMS : "order_item_id / ps_match_id"

    PS_DEVICES ||--o{ PS_PREPAID_TIMERS : "device_id"
    PS_PREPAID_TIMERS ||--o{ PS_SESSIONS : "prepaid_timer_id (one terminal row per money event)"

    CUSTOMERS ||--o{ ORDERS : "customer_id (credit sale)"
    CUSTOMERS ||--o{ CUSTOMER_LEDGER : "customer_id"
    ORDERS ||--o| CUSTOMER_LEDGER : "order_id"

    SHIFTS ||--o{ ORDERS : "shift_id"
    SHIFTS ||--o{ DRAWER_ENTRIES : "shift_id"

    EXPENSE_CATEGORIES ||--o{ EXPENSES : "category_id"
    EXPENSES ||--o| DRAWER_ENTRIES : "ref_id (entry_type=expense)"
    ORDERS ||--o| DRAWER_ENTRIES : "ref_id (entry_type=sale_cash)"

    STOCK_ITEMS ||--o{ STOCK_MOVEMENTS : "stock_item_id"
    STOCK_ITEMS ||--o{ RECIPE_LINES : "stock_item_id"
    PRODUCTS ||--o{ RECIPE_LINES : "owner_id (owner_type=product, no FK)"
    ADDONS ||--o{ RECIPE_LINES : "owner_id (owner_type=addon, no FK)"

    EMPLOYEES ||--o{ ATTENDANCE : "employee_id"
    EMPLOYEES ||--o{ PAYROLL_LINES : "employee_id"
    EMPLOYEES ||--o{ PAYROLL_PAYMENTS : "employee_id"

    DAY_CLOSURES {
        int id
        string business_date
        int revision
        string report_text
        int net_sales_piasters
        int profit_piasters
    }

    USERS {
        int id PK
        string name
        string role
        blob pin_hash
        int is_active
    }
    ORDERS {
        int id PK
        int table_id FK
        int device_id FK
        int customer_id FK
        int shift_id FK
        string status
        string business_date
        int total_piasters
        string payment_method
    }
    ORDER_ITEMS {
        int id PK
        int order_id FK
        string kind
        int product_id FK
        int ps_session_id FK
        int ps_match_id FK
        int line_total_piasters
        int cost_at_sale_piasters
    }
    ORDER_ITEM_ADDONS {
        int id PK
        int order_item_id FK
        int addon_id FK
    }
    CATEGORIES {
        int id PK
        string name
        int is_active
    }
    PRODUCTS {
        int id PK
        int category_id FK
        string name_ar
        int price_piasters
        int is_active
    }
    ADDON_GROUPS {
        int id PK
        string name
        int min_select
        int max_select
    }
    ADDONS {
        int id PK
        int group_id FK
        int price_delta_piasters
    }
    TABLES {
        int id PK
        string name
        int is_active
    }
    PS_DEVICES {
        int id PK
        string name
        int single_rate_piasters_per_hour
        int multi_rate_piasters_per_hour
        int hourly_cost_piasters
        int single_match_price_piasters
        int multi_match_price_piasters
    }
    PS_SESSIONS {
        int id PK
        int device_id FK
        int order_id FK
        string mode
        int actual_minutes
        int billed_minutes
        int order_item_id FK
        int is_prepaid
        int prepaid_timer_id FK
    }
    PS_MATCHES {
        int id PK
        int device_id FK
        int order_id FK
        string mode
        int price_snapshot_piasters
        int order_item_id FK
        string voided_at_utc
    }
    PS_PREPAID_TIMERS {
        int id PK
        int device_id FK
        string mode
        string started_at_utc
        string status
        string ended_reason
    }
    CUSTOMERS {
        int id PK
        string name
        int credit_limit_piasters
    }
    CUSTOMER_LEDGER {
        int id PK
        int customer_id FK
        string entry_type
        int amount_piasters
        int order_id FK
    }
    EXPENSE_CATEGORIES {
        int id PK
        string name
    }
    EXPENSES {
        int id PK
        int category_id FK
        int amount_piasters
        string status
        int replaced_by_id FK
    }
    DRAWER_ENTRIES {
        int id PK
        string entry_type
        int amount_delta_piasters
        string ref_type
        int ref_id
        int shift_id FK
        int is_historical
    }
    STOCK_ITEMS {
        int id PK
        string name
        string unit
        real current_qty
        real avg_cost_piasters
    }
    STOCK_MOVEMENTS {
        int id PK
        int stock_item_id FK
        string movement_type
        real qty_delta
        string business_date
    }
    RECIPE_LINES {
        int id PK
        string owner_type
        int owner_id
        int stock_item_id FK
        real qty_per_unit
    }
    EMPLOYEES {
        int id PK
        string name
        string pay_type
        int base_amount_piasters
        int linked_user_id FK
    }
    SHIFTS {
        int id PK
        int user_id FK
        string status
        int opening_cash_piasters
    }
    ATTENDANCE {
        int id PK
        int employee_id FK
        string clock_in_utc
        string clock_out_utc
    }
    PAYROLL_LINES {
        int id PK
        int employee_id FK
        string kind
        int amount_piasters
    }
    PAYROLL_PAYMENTS {
        int id PK
        int employee_id FK
        string year_month
        int net_piasters
    }
    AUDIT_LOG {
        int id PK
        int user_id FK
        string action
        string severity
    }
```

## Tables × repositories × feature areas matrix

Built from `grep -rl "<repo>" derby/features/` plus manual disambiguation
of the `categories_repo`/`expense_categories_repo` name overlap (checked
by reading each matching import line). "Feature areas" are the top-level
folders under `derby/features/` that import the repo (folder names are
the area names requested: pos, menu, tables, playstation, inventory,
expenses, employees, shifts, reports, closing, customers, settings,
audit — `dashboard`, `auth`, `shell`, and `supplies` also appear, since
they are real importers in the grep evidence).

| Table(s) | Repo file | Feature areas (from grep) |
|---|---|---|
| `users` | `users_repo.py` | audit, auth, employees, inventory, playstation, pos, settings, shell, shifts, supplies |
| `settings` | `settings_repo.py` | auth, closing, customers, dashboard, employees, expenses, inventory, playstation, pos, reports, settings, shell, shifts, supplies |
| `audit_log` | `audit_repo.py` | audit, auth, closing, expenses, inventory, menu, playstation, pos, settings, supplies |
| `categories` | `categories_repo.py` | menu, pos, reports (+ `csv_export.py`/`csv_importer.py`/`product_dialog.py` under menu) |
| `products` | `products_repo.py` | menu, pos |
| `addon_groups`, `addons`, `product_addon_groups` | `addons_repo.py` | menu, pos |
| `tables` | `tables_repo.py` | closing, dashboard, pos, tables |
| `orders`, `order_items`, `order_item_addons` | `orders_repo.py` | closing, customers, dashboard, inventory, playstation, pos, reports, shifts, tables |
| `ps_devices` | `ps_devices_repo.py` | closing, dashboard, inventory, playstation, pos, tables |
| `ps_sessions` | `ps_sessions_repo.py` | customers, dashboard, inventory, playstation, pos, reports |
| `ps_matches` | `ps_matches_repo.py` | playstation |
| `ps_prepaid_timers` | `ps_prepaid_timers_repo.py` | playstation, pos, reports |
| `expense_categories` | `expense_categories_repo.py` | employees, expenses, inventory, reports, supplies |
| `recurring_expenses` | `recurring_expenses_repo.py` | expenses |
| `expenses` | `expenses_repo.py` | expenses, inventory, reports |
| `day_closures` | `day_closures_repo.py` | closing |
| `backup_log` | `backup_log_repo.py` | closing |
| `supplies` | `supplies_repo.py` | supplies |
| `stock_items` | `stock_items_repo.py` | closing, dashboard, inventory |
| `suppliers` | `suppliers_repo.py` | inventory |
| `purchases`, `purchase_lines` | `purchases_repo.py` | dashboard, inventory |
| `recipe_lines` | `recipes_repo.py` | inventory, menu |
| `stock_movements` | `stock_movements_repo.py` | inventory, reports |
| `drawer_entries`, `drawer_counts`, `extra_drawer_entries` | `drawer_repo.py` | closing, customers, dashboard, employees, expenses, inventory, pos, shifts |
| `shifts` | `shifts_repo.py` | customers, dashboard, pos, shifts |
| `employees` | `employees_repo.py` | employees |
| `attendance` | `attendance_repo.py` | employees |
| `payroll_lines`, `payroll_payments` | `payroll_repo.py` | employees |
| `customers` | `customers_repo.py` | customers, dashboard |
| `customer_ledger` | `customer_ledger_repo.py` | customers |
| `discount_presets` | `discount_presets_repo.py` | pos |
| `(none — reads straight from orders/order_items/ps_sessions/expenses/stock_movements)` | `reports_repo.py` | reports |

Notes on the matrix:
- `reports_repo.py` has no dedicated table of its own; it runs read-only
  aggregate joins (`list_paid_orders_in_range`, `list_product_item_rows`,
  `list_ps_item_rows`) across `orders`, `order_items`, `products`,
  `categories`, and `ps_sessions` for `derby/features/reports/report_service.py`.
  `report_service.py` additionally queries `expenses_repo`,
  `expense_categories_repo`, and `stock_movements_repo` directly for the
  expenses/profit and waste-cost figures (see `CLAUDE.md`'s Reports
  convention section).
- `dashboard` (إحصائيات اليوم) is a distinct feature folder from
  `reports`, per `CLAUDE.md`, but shares several of the same repos
  (`orders_repo`, `ps_devices_repo`, `ps_sessions_repo`, `customers_repo`,
  `purchases_repo`, `stock_items_repo`, `shifts_repo`, `tables_repo`,
  `settings_repo`, `drawer_repo`).
- `audit` (the "سجل العمليات" screen) reads `audit_repo`/`users_repo`
  only; nearly every other feature area (`auth`, `closing`, `expenses`,
  `inventory`, `menu`, `playstation`, `pos`, `settings`, `supplies`) is a
  *writer* into `audit_log` via `audit_repo.log`/`record`, as its module
  docstring describes.

## Unconfirmed

- `order_items.name_snapshot`, `unit_price_snapshot_piasters`, and
  `order_item_addons.name_snapshot`/`price_delta_snapshot_piasters` are
  clearly point-in-time copies of the product/addon name and price (so a
  later menu edit never changes a past invoice), but the exact service
  code that writes them was not read in this pass (only the repo layer
  was read in full, per the task's scope) — their write-time behavior is
  inferred from column naming and the `cost_at_sale_piasters` comment in
  migration 0009, not directly verified against
  `derby/features/pos/orders_service.py`.
- `stock_movements.ref_type`/`ref_id` and `drawer_entries.ref_type`/
  `ref_id` (and `extra_drawer_entries.ref_type`/`ref_id`) are polymorphic
  references by convention (no FK, since SQLite can't target "whichever
  table ref_type names") — the repo layer never constrains or reads
  `ref_type`'s possible values beyond what's visible in call sites
  (`'order'`, `'expense'`, `'purchase'` appear in migrations.py's
  backfill and in drawer_repo's module docstring/types), so the complete
  set of `ref_type` values in current use could not be fully confirmed
  without reading every service file that calls `create_entry`/
  `create_movement`.
- `extra_drawer_entries.shift_id` has no `FOREIGN KEY` clause in the
  `CREATE TABLE` statement (unlike `drawer_entries.shift_id`, which also
  has none either, since it was added via a plain `ALTER TABLE ADD
  COLUMN` in migration 0014 — SQLite's `ALTER TABLE` cannot add a
  `FOREIGN KEY` constraint to an existing table). Both columns are used
  as foreign keys by convention/service-layer discipline only, not
  enforced by `PRAGMA foreign_keys=ON` at the DB level. This is noted
  here rather than shown as a plain FK arrow without this caveat.
- `recipe_lines.owner_id` and `stock_movements`/`drawer_entries`'
  `ref_id` are, likewise, un-enforced polymorphic references — shown in
  the ER diagram as relationships for readability, but they are not real
  SQL foreign keys and SQLite's `foreign_keys=ON` pragma does not check them.
- Repository files were read in full; the *service*-layer business logic
  that calls them (state machines, discount/approval rules, stock
  deduction math, shift/drawer math) was explicitly out of scope for this
  pass and was only skimmed via docstrings quoted inside migrations.py
  and the repo files themselves, not read end-to-end.
