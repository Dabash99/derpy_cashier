# قاعدة البيانات

المصدر الوحيد للحقيقة: `derby/core/db/migrations.py` (المخطط، عبر
ترحيلات (migrations) مرتَّبة يحدِّدها `PRAGMA user_version`) و
`derby/core/db/connection.py` (إعداد الاتصال). ملف SQLite في
`%APPDATA%\Derby\derby.db` (`derby/core/utils/paths.py`). كل اتصال
يضبط `PRAGMA journal_mode=WAL` و `PRAGMA foreign_keys=ON`
(`derby/core/db/connection.py:connect`). كل كود SQL موجود في وحدات
`*_repo.py` تحت `derby/core/db/`؛ كود الميزات لا يكتب SQL خام مطلقًا
بنفسه.

## جدول المحتويات

1. [تاريخ الترحيلات](#تاريخ-الترحيلات)
2. [الجداول بحسب كل ترحيل، بالتفصيل](#الجداول-بحسب-كل-ترحيل-بالتفصيل)
3. [مخطط ER](#مخطط-er)
4. [مصفوفة الجداول × المستودعات × مناطق الميزات](#مصفوفة-الجداول--المستودعات--مناطق-الميزات)
5. [غير مؤكد](#غير-مؤكد)

## تاريخ الترحيلات

21 ترحيلًا (migration) بالإجمالي (`derby/core/db/migrations.py:MIGRATIONS`)،
تُطبَّق بالترتيب عبر `run_pending_migrations`، كل واحد منها مغلَّف في
`BEGIN`/`COMMIT` خاص به، ويُسجَّل بترقية `PRAGMA user_version` إلى
الفهرس (index) الخاص بالترحيل (مبدوءًا من 1). قاعدة الملف نفسه، كما
وردت في docstring الوحدة وفي `CLAUDE.md`، هي "دائمًا أضِف في النهاية،
ولا تُعدِّل ترحيلًا سابقًا أبدًا" — الترحيل 0011 موجود خصيصًا لإصلاح
حالة خُرقت فيها هذه القاعدة مرة واحدة، في وقت مبكر من التطوير (انظر
أدناه).

| # | الدالة | ماذا تفعل | النوع |
|---|-----------|---------------|------|
| 0001 | `_migration_0001_initial` | تُنشئ `users`، `settings`، `audit_log` | إضافي (جداول جديدة) |
| 0002 | `_migration_0002_menu` | تُنشئ `categories`، `products`، `addon_groups`، `addons`، `product_addon_groups` | إضافي |
| 0003 | `_migration_0003_cashier` | تُنشئ `tables`، `orders`، `order_items`، `order_item_addons`؛ 4 فهارس + فهرسان فريدان جزئيان؛ تزرع إعداد `next_invoice_no` و3 ترابيزات افتراضية | إضافي |
| 0004 | `_migration_0004_playstation` | تُنشئ `ps_devices`، `ps_sessions`؛ **تضيف `order_items.ps_session_id`**؛ فهرسان + فهرسان فريدان جزئيان؛ مُحفِّزان (triggers) يفرضان ألا يكون للطلبات (orders) كلٌّ من `table_id` و`device_id` معًا؛ تزرع إعداد `ps_long_session_hours` وجهازين افتراضيين | مختلط: جداول إضافية + تطوير `order_items` (عمود جديد) + تطوير `orders` (مُحفِّزات جديدة على جدول قائم) |
| 0005 | `_migration_0005_expenses` | تُنشئ `expense_categories`، `recurring_expenses`، `expenses`؛ فهرسان (أحدهما على جدول `orders` القائم)؛ تزرع 6 تصنيفات مصروفات افتراضية | إضافي (+ فهرس واحد على `orders`) |
| 0006 | `_migration_0006_closing` | تُنشئ `day_closures`، `backup_log`؛ فهرسان؛ تزرع 5 إعدادات | إضافي |
| 0007 | `_migration_0007_supplies` | تُنشئ `supplies`؛ فهرس واحد | إضافي |
| 0008 | `_migration_0008_order_label` | **تضيف `orders.label`** | تطوير لـ `orders` |
| 0009 | `_migration_0009_inventory` | تُنشئ `stock_items`، `suppliers`، `purchases`، `purchase_lines`، `recipe_lines`، `stock_movements`، `drawer_entries`، `drawer_counts`؛ **تضيف `order_items.cost_at_sale_piasters`** و**`ps_devices.hourly_cost_piasters`**؛ 7 فهارس؛ تزرع تصنيف مصروفات "مشتريات"؛ **تُعبِّئ بأثر رجعي `drawer_entries`** من كل طلب مدفوع نقدًا وكل مصروف فعّال موجود مسبقًا (مُعلَّم بـ `is_historical=1`) | مختلط: جداول إضافية + تطوير `order_items`/`ps_devices` + تعبئة بيانات بأثر رجعي |
| 0010 | `_migration_0010_stock_movement_business_date` | **تضيف `stock_movements.business_date`**؛ تُعبِّئها بأثر رجعي لكل صف قائم باستخدام نفس قاعدة `business_date()` المستخدمة في الطلبات/المصروفات؛ فهرس واحد | تطوير `stock_movements` + تعبئة بيانات بأثر رجعي |
| 0011 | `_migration_0011_drawer_entries_is_historical_repair` | إصلاح دفاعي: يضيف `drawer_entries.is_historical` **فقط إذا أظهر `PRAGMA table_info` أنه غير موجود** (انحراف مخطط حقيقي ناتج عن تعديل الترحيل 0009 في مكانه في وقت مبكر من التطوير، قبل أي إصدار منشور — بلا تأثير (no-op) على أي قاعدة بيانات مُنشأة من migrations.py الحالي)؛ إذا أُضيف، يُعبِّئ كل صف قائم ليصبح تاريخيًا | إصلاح / تطوير دفاعي لـ `drawer_entries` |
| 0012 | `_migration_0012_audit_log_v2` | **تضيف إلى `audit_log`**: `business_date`، `user_name`، `entity_type`، `entity_id`، `summary_ar`، `details_json`، `severity`؛ تُعبِّئ `business_date`/`user_name` بأثر رجعي للصفوف القائمة؛ 5 فهارس؛ **مُحفِّزان يجعلان `audit_log` إضافة فقط (append-only)** (كل من UPDATE/DELETE يُنفِّذ `RAISE(ABORT)`) | تطوير `audit_log` (أعمدة + مُحفِّزات) + تعبئة بيانات بأثر رجعي |
| 0013 | `_migration_0013_backups_v2` | **تضيف إلى `backup_log`**: `app_version`، `schema_version`؛ تزرع 4 إعدادات | تطوير `backup_log` |
| 0014 | `_migration_0014_shifts_employees_payroll` | تُنشئ `shifts`، `employees`، `attendance`، `payroll_lines`، `payroll_payments`؛ **تضيف `orders.shift_id`** و**`drawer_entries.shift_id`**؛ 6 فهارس؛ تزرع إعداد `require_open_shift` وتصنيف مصروفات "مرتبات" | مختلط: جداول إضافية + تطوير `orders`/`drawer_entries` |
| 0015 | `_migration_0015_customers_credit` | تُنشئ `customers`، `customer_ledger`، `extra_drawer_entries`؛ **تضيف `orders.customer_id`**؛ 4 فهارس؛ تزرع 3 إعدادات | مختلط: جداول إضافية + تطوير `orders` |
| 0016 | `_migration_0016_extras` | تُنشئ `discount_presets`؛ **تضيف `stock_items.target_qty`**؛ فهرس واحد؛ تزرع 10 إعدادات (مفاتيح/حدود تنبيهات) | مختلط: جدول إضافي + تطوير `stock_items` |
| 0017 | `_migration_0017_window_fullscreen` | تزرع إعداد `window_fullscreen` فقط — بلا تغيير في المخطط | بيانات فقط (زرع إعداد) |
| 0018 | `_migration_0018_ps_matches` | **تضيف إلى `ps_devices`**: `single_match_price_piasters`، `multi_match_price_piasters`؛ تُنشئ `ps_matches`؛ فهرس واحد + فهرس فريد جزئي واحد؛ **تُعيد بناء `order_items`** (SQLite لا تدعم `ALTER` لقيد `CHECK`) لتوسيع CHECK الخاص بـ `kind` ليشمل `'ps_match'` وإضافة العمود الجديد القابل للقيمة الفارغة `ps_match_id`، في نفس إعادة البناء — تنسخ كل صف قائم، تحذف الجدول القديم، وتعيد تسمية الجديد | مختلط: جدول إضافي (`ps_matches`) + تطوير `ps_devices` (أعمدة جديدة) + إعادة بناء `order_items` (توسيع CHECK + عمود جديد) |
| 0019 | `_migration_0019_ps_prepaid` | تُنشئ `ps_prepaid_timers`؛ فهرس واحد + فهرس فريد جزئي واحد؛ **تضيف إلى `ps_sessions`**: `is_prepaid`، `prepaid_timer_id`، `prepaid_event_kind`، `minimum_waived`؛ فهرس واحد؛ تزرع 4 إعدادات (`ps_alarm_sound_enabled`، `ps_prewarn_minutes`، `ps_alarm_repeat_seconds`، `ps_prepaid_last_mode`) | مختلط: جدول إضافي (`ps_prepaid_timers`) + تطوير `ps_sessions` (أعمدة جديدة) + زرع إعدادات |
| 0020 | `_migration_0020_menu_archiving` | **تضيف إلى `products`، `categories`، `addon_groups`، `addons`** (الأربعة كلها، نفس الأعمدة الثلاثة لكل منها): `is_archived` (`INTEGER NOT NULL DEFAULT 0`)، `archived_at_utc` (`TEXT`)، `archived_name`/`archived_name_ar` (`TEXT`، تستخدم `products` اللاحقة `_ar`، والثلاثة الأخرى لا تستخدمانها)؛ 4 فهارس (`idx_<table>_is_archived`، واحد لكل جدول) | تطوير `products`/`categories`/`addon_groups`/`addons` (أعمدة + فهارس جديدة، بلا جدول جديد) |
| 0021 | `_migration_0021_ps_alarm_sound_volume` | تزرع إعدادين فقط — بلا تغيير في المخطط: `ps_alarm_sound` (`""`، بمعنى "استخدم أفضل/أول ملف مرفق"، يُحلّ عند الاستخدام بواسطة `ps_alarm_catalog.default_sound_key()`) و `ps_alarm_volume` (`"100"`) | بيانات فقط (زرع إعدادات) |

الترحيلات التي **تُطوِّر** جدولًا أنشأه ترحيل سابق (عمود جديد، فهرس
جديد، مُحفِّز جديد، أو تعبئة بأثر رجعي لصفوف قائمة)، بدلًا من إنشاء
جداول جديدة فقط، هي: 0004، 0005 (فهرس فقط)، 0008، 0009، 0010، 0011،
0012، 0013، 0014، 0015، 0016، 0018، 0019، 0020. الترحيلات التي هي
**إضافية بحتة** (جداول/ فهارس جديدة فقط، بلا لمس لشكل جدول سابق):
0001، 0002، 0003، 0006، 0007. الترحيلان 0017 و0021 لا يلمسان المخطط
مطلقًا، فقط بيانات `settings`. الترحيل 0018 هو الوحيد الذي **يُعيد
بناء** جدولًا كاملًا (`order_items`) بدلًا من تطويره بـ `ALTER TABLE`،
لأن SQLite لا تملك طريقة عند `ALTER` لتوسيع قيد `CHECK`.

## الجداول بحسب كل ترحيل، بالتفصيل

قوائم الأعمدة أدناه هي الشكل **النهائي** لكل جدول (بما في ذلك الأعمدة
التي أضافتها ترحيلات لاحقة)، مُجمَّعة تحت الترحيل الذي أنشأ الجدول
أولًا؛ سطر "إضافات لاحقة" تحت كل جدول يوضِّح أي ترحيل أضاف أي عمود.

### الترحيل 0001 — الأولي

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

**`settings`** — مخزن مفتاح/قيمة، كل القيم الافتراضية تُطبَّق عند بدء
التشغيل عبر `settings_repo.ensure_defaults`
- `key` TEXT PK
- `value` TEXT

**`audit_log`** (انظر الترحيل 0012 للأعمدة المُضافة لاحقًا)
- `id` INTEGER PK AUTOINCREMENT
- `at_utc` TEXT NOT NULL
- `user_id` INTEGER → `users.id`
- `action` TEXT NOT NULL
- `details` TEXT
- إضافات لاحقة (0012): `business_date` TEXT، `user_name` TEXT،
  `entity_type` TEXT، `entity_id` INTEGER، `summary_ar` TEXT،
  `details_json` TEXT، `severity` TEXT NOT NULL DEFAULT 'info'
- إضافة فقط (append-only) منذ 0012: المُحفِّزان `trg_audit_log_no_update` /
  `trg_audit_log_no_delete` يُلغيان أي UPDATE/DELETE.

### الترحيل 0002 — المنيو

**`categories`** (انظر الترحيل 0020 للأعمدة المُضافة لاحقًا)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- إضافات لاحقة (0020، حذف/أرشفة المنيو): `is_archived` INTEGER NOT
  NULL DEFAULT 0، `archived_at_utc` TEXT، `archived_name` TEXT
- فهرس (0020): `idx_categories_is_archived`

**`products`** (انظر الترحيل 0020 للأعمدة المُضافة لاحقًا)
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
- إضافات لاحقة (0020): `is_archived` INTEGER NOT NULL DEFAULT 0،
  `archived_at_utc` TEXT، `archived_name_ar` TEXT
- فهرس (0020): `idx_products_is_archived`

**`addon_groups`** (انظر الترحيل 0020 للأعمدة المُضافة لاحقًا)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `min_select` INTEGER NOT NULL DEFAULT 0
- `max_select` INTEGER
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- إضافات لاحقة (0020): `is_archived` INTEGER NOT NULL DEFAULT 0،
  `archived_at_utc` TEXT، `archived_name` TEXT
- فهرس (0020): `idx_addon_groups_is_archived`

**`addons`** (انظر الترحيل 0020 للأعمدة المُضافة لاحقًا)
- `id` INTEGER PK AUTOINCREMENT
- `group_id` INTEGER NOT NULL → `addon_groups.id`
- `name` TEXT NOT NULL
- `price_delta_piasters` INTEGER NOT NULL CHECK ≥ 0
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- إضافات لاحقة (0020): `is_archived` INTEGER NOT NULL DEFAULT 0،
  `archived_at_utc` TEXT، `archived_name` TEXT
- فهرس (0020): `idx_addons_is_archived`

**`product_addon_groups`** (جدول ربط)
- `product_id` INTEGER NOT NULL → `products.id`
- `group_id` INTEGER NOT NULL → `addon_groups.id`
- PK (`product_id`, `group_id`)

### الترحيل 0003 — الكاشير (tables، orders، order_items)

**`tables`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1

**`orders`** (انظر الترحيلات اللاحقة للأعمدة المُضافة بعد 0003)
- `id` INTEGER PK AUTOINCREMENT
- `invoice_no` INTEGER — فريد عندما لا يكون NULL (`idx_orders_invoice_no`)
- `table_id` INTEGER → `tables.id`
- `device_id` INTEGER — جهاز بلايستيشن، اكتسب معناه في الترحيل 0004 → `ps_devices.id`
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
- إضافات لاحقة: `label` TEXT (0008)، `shift_id` INTEGER → `shifts.id` (0014)،
  `customer_id` INTEGER → `customers.id` (0015)
- الفهارس: `idx_orders_status`، `idx_orders_business_date`،
  `idx_orders_table_status`، `idx_orders_business_date_status` (0005)،
  `idx_orders_shift_id` (0014)، `idx_orders_customer_id` (0015)
- فهارس فريدة جزئية: طلب مفتوح واحد لكل ترابيزة
  (`idx_orders_one_open_per_table`، `table_id IS NOT NULL AND status='open'`)،
  طلب مفتوح واحد لكل جهاز (`idx_orders_one_open_per_device`، 0004)،
  و`idx_orders_invoice_no` (`invoice_no IS NOT NULL`)
- المُحفِّزات (0004): `trg_orders_table_device_exclusive_insert` /
  `..._update` يُلغيان العملية إذا كان كلٌّ من `table_id` و`device_id`
  مضبوطين — الطلب هو واحد فقط من ثلاثة: ترابيزة صالة، جهاز بلايستيشن،
  أو طلب تيك أواي (كلاهما NULL).

**`order_items`** (CHECK الخاص بـ `kind` اتَّسع في 0018 — انظر ملاحظة
ذلك الترحيل حول سبب احتياجه لإعادة بناء كامل للجدول بدل `ALTER TABLE`
بسيطة)
- `id` INTEGER PK AUTOINCREMENT
- `order_id` INTEGER NOT NULL → `orders.id`
- `kind` TEXT NOT NULL CHECK IN ('product','ps_time','ps_match') (اتَّسع من `('product','ps_time')` في 0018)
- `product_id` INTEGER → `products.id`
- `name_snapshot` TEXT NOT NULL
- `unit_price_snapshot_piasters` INTEGER NOT NULL
- `qty` INTEGER NOT NULL CHECK BETWEEN 1 AND 99
- `line_total_piasters` INTEGER NOT NULL
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- إضافات لاحقة: `ps_session_id` INTEGER → `ps_sessions.id` (0004)،
  `cost_at_sale_piasters` INTEGER (0009)، `ps_match_id` INTEGER →
  `ps_matches.id` (0018)
- الفهرس: `idx_order_items_order_id`

**`order_item_addons`**
- `id` INTEGER PK AUTOINCREMENT
- `order_item_id` INTEGER NOT NULL → `order_items.id`
- `addon_id` INTEGER → `addons.id`
- `name_snapshot` TEXT NOT NULL
- `price_delta_snapshot_piasters` INTEGER NOT NULL

البيانات المزروعة: `settings.next_invoice_no = '1'`؛ 3 ترابيزات
افتراضية (`ترابيزة 1-3`).

### الترحيل 0004 — بلايستيشن

**`ps_devices`** (انظر الترحيلَين 0009/0018 للأعمدة المُضافة بعده)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `single_rate_piasters_per_hour` INTEGER NOT NULL DEFAULT 0
- `multi_rate_piasters_per_hour` INTEGER NOT NULL DEFAULT 0
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- إضافات لاحقة: `hourly_cost_piasters` INTEGER NOT NULL DEFAULT 0
  (0009)، `single_match_price_piasters` INTEGER NOT NULL DEFAULT 0
  (0018)، `multi_match_price_piasters` INTEGER NOT NULL DEFAULT 0
  (0018)

**`ps_sessions`** (انظر الترحيل 0019 للأعمدة المُضافة بعده)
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
- إضافات لاحقة (0019، الدفع المقدم لبلايستيشن): `is_prepaid` INTEGER
  NOT NULL DEFAULT 0، `prepaid_timer_id` INTEGER →
  `ps_prepaid_timers.id`، `prepaid_event_kind` TEXT CHECK IN
  ('start','extend') OR NULL، `minimum_waived` INTEGER NOT NULL
  DEFAULT 0 (تُستخدَم فقط عبر "كمّل بالساعة" — انظر
  `04-playstation.md`)
- الفهارس: `idx_ps_sessions_device_stopped`، `idx_ps_sessions_order_id`،
  `idx_ps_sessions_prepaid_timer_id` (0019)
- فهرس فريد جزئي: جلسة واحدة قيد التشغيل لكل جهاز
  (`idx_ps_sessions_one_running_per_device`، `stopped_at_utc IS NULL`)

تضيف أيضًا `order_items.ps_session_id` (انظر جدول الترحيل 0003 أعلاه)،
ومُحفِّزات استبعادية ترابيزة/جهاز في `orders`، وفهرس طلب مفتوح واحد
لكل جهاز، وتزرع إعداد `ps_long_session_hours` وجهازين افتراضيين
(`بلاي ستيشن 1`/`2`).

### الترحيل 0005 — المصروفات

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
- `replaced_by_id` INTEGER → `expenses.id` (مرجع ذاتي: المصروف البديل
  لمصروف أُلغي)
- `created_by` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- الفهرس: `idx_expenses_date_status`

تضيف أيضًا `idx_orders_business_date_status` على `orders`. تزرع 6
تصنيفات مصروفات افتراضية.

### الترحيل 0006 — الإغلاق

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
- الفهرس: `idx_day_closures_business_date`

**`backup_log`** (انظر الترحيل 0013 للأعمدة المُضافة بعده)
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
- إضافات لاحقة (0013): `app_version` TEXT، `schema_version` INTEGER
- الفهرس: `idx_backup_log_target_verified`

تزرع 5 إعدادات (`closing_enabled`، `backup_keep_count`،
`whatsapp_method`، `last_exit_backup_utc`، `app_first_run_date`).

### الترحيل 0007 — المستلزمات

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
- الفهرس: `idx_supplies_status_priority`

### الترحيل 0008 — تسمية الطلب (order_label)

يُطوِّر `orders`: يضيف `label` TEXT (تسمية نصية حرة اختيارية لطلب
تيك أواي).

### الترحيل 0009 — المخزون

**`stock_items`** (انظر الترحيل 0016 للعمود المُضاف بعده)
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL UNIQUE
- `unit` TEXT NOT NULL CHECK IN ('g','kg','ml','l','piece')
- `current_qty` REAL NOT NULL DEFAULT 0
- `min_qty` REAL NOT NULL DEFAULT 0
- `avg_cost_piasters` REAL NOT NULL DEFAULT 0 — تكلفة الجرام/المليلتر
  الواحد تكون كسرية بشكل منتظم، فعلى عكس حقول المال الأخرى هذا الحقل
  REAL، وليس عددًا صحيحًا من القروش
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- إضافة لاحقة: `target_qty` REAL (0016)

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
- الفهرس: `idx_purchases_paid`

**`purchase_lines`**
- `id` INTEGER PK AUTOINCREMENT
- `purchase_id` INTEGER NOT NULL → `purchases.id`
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `qty` REAL NOT NULL CHECK > 0
- `unit_cost_piasters` REAL NOT NULL
- `total_cost_piasters` INTEGER NOT NULL
- الفهرس: `idx_purchase_lines_purchase`

**`recipe_lines`**
- `id` INTEGER PK AUTOINCREMENT
- `owner_type` TEXT NOT NULL CHECK IN ('product','addon') — متعدد
  الأشكال (polymorphic)، بلا FK (لأن SQLite لا يستطيع الإشارة إلى
  "أيّ جدول يسمّيه owner_type")
- `owner_id` INTEGER NOT NULL — `products.id` أو `addons.id`، حسب
  `owner_type`
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `qty_per_unit` REAL NOT NULL CHECK > 0
- UNIQUE (`owner_type`, `owner_id`, `stock_item_id`)
- الفهرس: `idx_recipe_lines_owner`

**`stock_movements`** (انظر الترحيل 0010 للعمود المُضاف بعده)
- `id` INTEGER PK AUTOINCREMENT
- `stock_item_id` INTEGER NOT NULL → `stock_items.id`
- `movement_type` TEXT NOT NULL CHECK IN ('purchase','sale','waste','adjustment','return')
- `qty_delta` REAL NOT NULL
- `unit_cost_snapshot_piasters` REAL NOT NULL DEFAULT 0
- `ref_type` TEXT
- `ref_id` INTEGER — مرجع متعدد الأشكال (مثلًا إلى صف في
  `purchases`/`orders`)، بلا FK
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- إضافة لاحقة: `business_date` TEXT (0010)
- الفهارس: `idx_stock_movements_item_date`، `idx_stock_movements_ref`،
  `idx_stock_movements_business_date` (0010)

**`drawer_entries`** (انظر الترحيلين 0011/0014 للأعمدة المُضافة بعده)
- `id` INTEGER PK AUTOINCREMENT
- `entry_type` TEXT NOT NULL CHECK IN ('opening','sale_cash','expense','purchase','deposit','withdrawal','refund','count_adjustment')
- `amount_delta_piasters` INTEGER NOT NULL
- `ref_type` TEXT
- `ref_id` INTEGER — مرجع متعدد الأشكال، بلا FK
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- إضافات لاحقة: `is_historical` INTEGER NOT NULL DEFAULT 0 (أُضيف
  أصلًا بواسطة 0009 — انظر ملاحظة الإصلاح الدفاعي في الترحيل 0011
  أدناه) و`shift_id` INTEGER → `shifts.id` (0014)
- الفهارس: `idx_drawer_entries_created_at`، `idx_drawer_entries_shift_id` (0014)

**`drawer_counts`**
- `id` INTEGER PK AUTOINCREMENT
- `expected_piasters` INTEGER NOT NULL
- `counted_piasters` INTEGER NOT NULL
- `difference_piasters` INTEGER NOT NULL
- `denominations_json` TEXT
- `user_id` INTEGER NOT NULL → `users.id`
- `created_at_utc` TEXT NOT NULL
- الفهرس: `idx_drawer_counts_created_at`

تضيف أيضًا `order_items.cost_at_sale_piasters` و
`ps_devices.hourly_cost_piasters`؛ تزرع تصنيف مصروفات "مشتريات"؛
تُعبِّئ `drawer_entries` بأثر رجعي من الطلبات المدفوعة نقدًا والمصروفات
الفعّالة الموجودة مسبقًا (`is_historical=1`).

### الترحيل 0010 — تاريخ العمل لحركة المخزون (stock_movement_business_date)

يُطوِّر `stock_movements`: يضيف `business_date` TEXT، مُعبَّأ بأثر
رجعي لكل صف قائم عبر `business_date()` + `business_close_time` (نفس
القاعدة المستخدمة في الطلبات/المصروفات)؛ يضيف
`idx_stock_movements_business_date`.

### الترحيل 0011 — إصلاح is_historical في drawer_entries

إصلاح دفاعي ومشروط لـ `drawer_entries` (انظر الجدول أعلاه) — يضيف
`is_historical` فقط إذا كان غير موجود بالفعل في هذه القاعدة، ثم يُعلِّم
كل صف قائم كتاريخي. بلا تأثير (no-op) على أي قاعدة بيانات مُنشأة من
migrations.py الحالي (العمود موجود مسبقًا من 0009).

### الترحيل 0012 — audit_log الإصدار الثاني

يُطوِّر `audit_log` (انظر الجدول أعلاه): يضيف `business_date`،
`user_name`، `entity_type`، `entity_id`، `summary_ar`، `details_json`،
`severity`؛ يُعبِّئ `business_date`/`user_name` بأثر رجعي؛ يضيف 5
فهارس؛ يضيف المُحفِّزين الخاصين بالإضافة فقط (append-only).

### الترحيل 0013 — النسخ الاحتياطي الإصدار الثاني

يُطوِّر `backup_log`: يضيف `app_version`، `schema_version`؛ يزرع 4
إعدادات (`backup_monthly_keep_count`، `backup_warning_days`،
`backup_auto_hours`، `backup_on_exit_enabled`).

### الترحيل 0014 — الشيفتات/الموظفون/الرواتب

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
- الفهارس: `idx_shifts_user_status`، `idx_shifts_business_date`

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
- الفهرس: `idx_attendance_employee_date`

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
- الفهرس: `idx_payroll_lines_employee`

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
- الفهرس: `idx_payroll_payments_employee_month`

تضيف أيضًا `orders.shift_id` و`drawer_entries.shift_id`؛ تزرع إعداد
`require_open_shift` وتصنيف مصروفات "مرتبات".

### الترحيل 0015 — العملاء والدين (customers_credit)

**`customers`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `phone` TEXT
- `notes` TEXT
- `credit_limit_piasters` INTEGER
- `is_active` INTEGER NOT NULL DEFAULT 1
- `created_at_utc` TEXT NOT NULL
- الفهرس: `idx_customers_active_name`

**`customer_ledger`** — إضافة فقط (append-only) بالاتفاق (لا تخضع أبدًا
لـ UPDATE/DELETE؛ أي تصحيح هو صف `reversal` جديد)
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
- الفهارس: `idx_customer_ledger_customer`، `idx_customer_ledger_business_date`

**`extra_drawer_entries`** — سجل نقدي ثانٍ موازٍ، إضافة فقط، خاص
بـ `customer_payment_cash`، مُبقًى منفصلًا لأن قيد CHECK على
`drawer_entries.entry_type` لا يمكن توسيعه عبر `ALTER TABLE` في SQLite
- `id` INTEGER PK AUTOINCREMENT
- `entry_type` TEXT NOT NULL CHECK IN ('customer_payment_cash')
- `amount_delta_piasters` INTEGER NOT NULL
- `ref_type` TEXT
- `ref_id` INTEGER
- `shift_id` INTEGER → `shifts.id` (بلا FK معلَن في SQL، لكنه مُستخدَم
  كواحد)
- `user_id` INTEGER → `users.id`
- `note` TEXT
- `created_at_utc` TEXT NOT NULL
- الفهرس: `idx_extra_drawer_entries_created_at`

تضيف أيضًا `orders.customer_id`؛ تزرع 3 إعدادات
(`cashiers_may_sell_on_credit`، `default_customer_credit_limit_piasters`،
`customer_overdue_days`).

### الترحيل 0016 — إضافات متفرقة (extras)

**`discount_presets`**
- `id` INTEGER PK AUTOINCREMENT
- `name` TEXT NOT NULL
- `kind` TEXT NOT NULL CHECK IN ('percent','fixed')
- `amount` INTEGER NOT NULL CHECK > 0
- `is_active` INTEGER NOT NULL DEFAULT 1
- `sort_order` INTEGER NOT NULL DEFAULT 0
- `created_at_utc` TEXT NOT NULL
- الفهرس: `idx_discount_presets_active`

تضيف أيضًا `stock_items.target_qty` REAL (قابل لأن يكون NULL؛ يُحسَب
افتراضيًا كـ `min_qty * 2` عند القراءة إن لم يكن مضبوطًا — انظر
`derby/features/inventory/reorder_service.py`، لا `derby/features/supplies`)؛
تزرع 10 إعدادات متعلقة بالتنبيهات.

### الترحيل 0017 — ملء الشاشة للنافذة (window_fullscreen)

بلا تغيير في المخطط — يزرع `settings.window_fullscreen = '0'` فقط.

### الترحيل 0018 — ماتشات البلايستيشن (ps_matches)

يضيف `ps_devices.single_match_price_piasters` /
`multi_match_price_piasters` (انظر جدول الترحيل 0004 أعلاه).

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
- الفهرس: `idx_ps_matches_order_id`
- فهرس فريد جزئي: سطر نشط واحد (غير ملغًى) لكل مجموعة
  order_id/device_id/mode/price (`idx_ps_matches_active_line`،
  `(order_id, device_id, mode, price_snapshot_piasters) WHERE
  voided_at_utc IS NULL`) — مفتاح الدمج الذي تبحث عنه
  `ps_matches_repo.find_active_line` قبل زيادة `order_items.qty` لسطر
  موجود بدل إنشاء صف جديد (انظر قسم الماتشات في `04-playstation.md`)

كما **تُعيد بناء `order_items`** (انظر جدول الترحيل 0003 أعلاه لشكله
النهائي): SQLite لا تدعم `ALTER` لقيد `CHECK`، فيُوسَّع CHECK الخاص
بـ `order_items.kind` ليضيف `'ps_match'` بإنشاء `order_items_new`
بالشكل الجديد (مع إضافة العمود الجديد القابل للقيمة الفارغة
`ps_match_id` في نفس الخطوة)، ونسخ كل صف قائم عمودًا بعمود، وحذف
`order_items` القديم، وإعادة تسمية الجدول الجديد في مكانه، وإعادة
إنشاء `idx_order_items_order_id`.

### الترحيل 0019 — الدفع المقدم لبلايستيشن (ps_prepaid)

يضيف إلى `ps_sessions`: `is_prepaid`، `prepaid_timer_id`،
`prepaid_event_kind`، `minimum_waived` (انظر جدول الترحيل 0004 أعلاه).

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
- الفهرس: `idx_ps_prepaid_timers_device_id`
- فهرس فريد جزئي: عدّاد واحد قيد التشغيل لكل جهاز
  (`idx_ps_prepaid_timers_one_running_per_device`، `status =
  'running'` — نظير الدفع المقدم لفهرس `ps_sessions`
  `idx_ps_sessions_one_running_per_device` أعلاه؛ يمكن للجهاز أن يملك
  على الأكثر سطر `ps_sessions` واحدًا قيد التشغيل **و** سطر
  `ps_prepaid_timers` واحدًا قيد التشغيل في نفس الوقت، لكن ليس كلاهما
  معًا أبدًا — يُفرَض ذلك بالكود، لا بقيد عبر الجدولَين، لأن SQLite لا
  تملك طريقة للتعبير عن ذلك بين جدولين)

سطر `ps_prepaid_timers` لا يُحذَف أبدًا — فقط يُعلَّم `stopped` مع
`ended_reason`، بنفس انضباط "لا حذف، بل تعليم" الذي تتبعه
`ps_sessions`/`ps_matches`. كل حدث مالي على عدّاد (البدء الأولي، أو
تمديد "تمديد بمبلغ" لاحق) هو سطر `ps_sessions` **مستقل** ونهائي بذاته
(`is_prepaid=1`، و `prepaid_timer_id` يُشير إلى هذا الجدول، و
`prepaid_event_kind` تكون `'start'` أو `'extend'`) بدل إجمالي متراكم
يُحتفَظ به في هذا الجدول — انظر قسم الدفع المقدم في
`04-playstation.md` للمنطق الكامل وحسابات العدّاد. تزرع 4 إعدادات:
`ps_alarm_sound_enabled` (`"1"`)، `ps_prewarn_minutes` (`"5"`)،
`ps_alarm_repeat_seconds` (`"10"`)، `ps_prepaid_last_mode`
(`"single"`).

### الترحيل 0020 — menu_archiving

حذف/أرشفة خاصة بالمالك فقط للمنيو (انظر
`derby/features/menu/menu_service.py` وقسم "الحذف والأرشفة والاستعادة"
في `03-screens-pos-menu-tables.md`). يضيف نفس الأعمدة الثلاثة إلى
الجداول الأربعة الخاصة بالمنيو (انظر تعريف كل جدول أعلاه):
`is_archived` INTEGER NOT NULL DEFAULT 0، و`archived_at_utc` TEXT،
و`archived_name`/`archived_name_ar` TEXT (تستخدم `products` الاسم
بلاحقة `_ar`، بما يطابق `name_ar` الموجود مسبقًا؛ بينما
`categories`/`addon_groups`/`addons` تستخدم `archived_name` البسيط) —
بالإضافة إلى فهرس `idx_<table>_is_archived` واحد لكل جدول. لا جدول
جديد، ولا تعبئة بأثر رجعي (كل صف قائم يُضبط افتراضيًا على
`is_archived=0`). يُعاد تسمية الصف المؤرشَف إلى
`"<الاسم> (محذوف #id)"` في لحظة أرشفته، فيُحرَّر اسمه الأصلي لإعادة
الاستخدام فورًا — انظر توثيق الوحدة البرمجية (docstring) المقتبس في
`03-screens-pos-menu-tables.md` لمعرفة لماذا إعادة التسمية، وليس
علامة "محذوف" مستقلة فقط، هي ما يجعل ذلك ممكنًا دون التعارض مع قيد
`UNIQUE(category_id, name_ar)` في `products`.

### الترحيل 0021 — ps_alarm_sound_volume

بلا تغيير في المخطط — تزرع إعدادين فقط: `ps_alarm_sound` (`""`،
بمعنى "استخدم أفضل/أول ملف مرفق"، يُحلّ عند الاستخدام بواسطة
`ps_alarm_catalog.default_sound_key()` بدلًا من ضبطه في هذا الترحيل
نفسه، إذ يعتمد الملف الافتراضي الفعلي على محتوى `assets/alarm`) و
`ps_alarm_volume` (`"100"`). يدعم انتقال منبّه الدفع المقدم لبلايستيشن
من `winsound.MessageBeep` بسيط إلى تشغيل ملف صوت حقيقي عبر MCI بمستوى
صوت يضبطه المالك — انظر قسم مُجدوِل منبّه الدفع المقدم في
`13-background-timers.md` وقسم "ملف صوت منبّه الدفع المقدم" في
`10-settings.md`.

## مخطط ER

مُجمَّع من أجل سهولة القراءة: جداول المنيو/الكتالوج، الكاشير/الطلبات،
بلايستيشن، المخزون، النقدية/الدرج، الأفراد/الموارد البشرية، والجداول
المتعلقة بالتقارير مُعروضة مع مفاتيحها الخارجية (foreign keys)
الحقيقية. `settings`، `audit_log`، `backup_log`، `discount_presets`،
`recurring_expenses`، `suppliers`، `supplies`،
`purchases`/`purchase_lines`، `drawer_counts`، و`extra_drawer_entries`
مُبسَّطة أو محذوفة من نص المخطط حيث لن تزيد إلا التشويش بلا قصة مفاتيح
خارجية محورية؛ أعمدتها موثَّقة بالكامل أعلاه. `PS_MATCHES` و
`PS_PREPAID_TIMERS` (الترحيلان 0018/0019) مُدرَجان بالكامل، لأنهما
جديدان ومحوريان لمنطقة ميزة البلايستيشن ولهما مفاتيح خارجية حقيقية
تستحق العرض.

ملاحظة: مخطط Mermaid أدناه يبقى بأسماء الجداول والأعمدة وصياغة
العلاقات كما هي في المصدر الإنجليزي دون أي ترجمة، لأنها معرّفات مخطط
(schema identifiers) لا نص وصفي.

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

## مصفوفة الجداول × المستودعات × مناطق الميزات

مبنيَّة من `grep -rl "<repo>" derby/features/` بالإضافة إلى تمييز يدوي
لتداخل الأسماء بين `categories_repo`/`expense_categories_repo` (تم
التحقق منه بقراءة كل سطر استيراد مطابق). "مناطق الميزات" هي المجلدات
من المستوى الأعلى تحت `derby/features/` التي تستورد المستودع (أسماء
المجلدات هي أسماء المناطق المطلوبة: pos، menu، tables، playstation،
inventory، expenses، employees، shifts، reports، closing، customers،
settings، audit — وتظهر أيضًا `dashboard`، `auth`، `shell`، و`supplies`
لأنها مستوردات حقيقية في أدلة grep).

| الجدول/الجداول | ملف المستودع | مناطق الميزات (من grep) |
|---|---|---|
| `users` | `users_repo.py` | audit, auth, employees, inventory, playstation, pos, settings, shell, shifts, supplies |
| `settings` | `settings_repo.py` | auth, closing, customers, dashboard, employees, expenses, inventory, playstation, pos, reports, settings, shell, shifts, supplies |
| `audit_log` | `audit_repo.py` | audit, auth, closing, expenses, inventory, menu, playstation, pos, settings, supplies |
| `categories` | `categories_repo.py` | menu, pos, reports (+ `csv_export.py`/`csv_importer.py`/`product_dialog.py` تحت menu) |
| `products` | `products_repo.py` | menu, pos |
| `addon_groups`، `addons`، `product_addon_groups` | `addons_repo.py` | menu, pos |
| `tables` | `tables_repo.py` | closing, dashboard, pos, tables |
| `orders`، `order_items`، `order_item_addons` | `orders_repo.py` | closing, customers, dashboard, inventory, playstation, pos, reports, shifts, tables |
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
| `purchases`، `purchase_lines` | `purchases_repo.py` | dashboard, inventory |
| `recipe_lines` | `recipes_repo.py` | inventory, menu |
| `stock_movements` | `stock_movements_repo.py` | inventory, reports |
| `drawer_entries`، `drawer_counts`، `extra_drawer_entries` | `drawer_repo.py` | closing, customers, dashboard, employees, expenses, inventory, pos, shifts |
| `shifts` | `shifts_repo.py` | customers, dashboard, pos, shifts |
| `employees` | `employees_repo.py` | employees |
| `attendance` | `attendance_repo.py` | employees |
| `payroll_lines`، `payroll_payments` | `payroll_repo.py` | employees |
| `customers` | `customers_repo.py` | customers, dashboard |
| `customer_ledger` | `customer_ledger_repo.py` | customers |
| `discount_presets` | `discount_presets_repo.py` | pos |
| (لا يوجد — يقرأ مباشرة من orders/order_items/ps_sessions/expenses/stock_movements) | `reports_repo.py` | reports |

ملاحظات على المصفوفة:
- `reports_repo.py` لا جدول مخصص له؛ هو يُنفِّذ عمليات ربط (join)
  تجميعية للقراءة فقط (`list_paid_orders_in_range`،
  `list_product_item_rows`، `list_ps_item_rows`) عبر `orders`،
  `order_items`، `products`، `categories`، و`ps_sessions` من أجل
  `derby/features/reports/report_service.py`. يستعلم
  `report_service.py` أيضًا بشكل مباشر من `expenses_repo`،
  `expense_categories_repo`، و`stock_movements_repo` لأرقام
  المصروفات/الربح وتكلفة الهدر (انظر قسم اتفاقيات "Reports" في
  `CLAUDE.md`).
- `dashboard` (إحصائيات اليوم) هو مجلد ميزة مستقل عن `reports`، حسب
  `CLAUDE.md`، لكنه يتشارك عدة مستودعات معها (`orders_repo`،
  `ps_devices_repo`، `ps_sessions_repo`، `customers_repo`،
  `purchases_repo`، `stock_items_repo`، `shifts_repo`، `tables_repo`،
  `settings_repo`، `drawer_repo`).
- `audit` (شاشة "سجل العمليات") يقرأ من `audit_repo`/`users_repo` فقط؛
  تقريبًا كل منطقة ميزة أخرى (`auth`، `closing`، `expenses`،
  `inventory`، `menu`، `playstation`، `pos`، `settings`، `supplies`)
  هي *كاتبة* في `audit_log` عبر `audit_repo.log`/`record`، كما يصف
  docstring الوحدة.

## غير مؤكد

- من الواضح أن `order_items.name_snapshot`،
  `unit_price_snapshot_piasters`، و
  `order_item_addons.name_snapshot`/`price_delta_snapshot_piasters` هي
  نسخ لحظية (point-in-time) من اسم وسعر المنتج/الإضافة (بحيث لا يُغيِّر
  تعديل لاحق في المنيو فاتورة سابقة أبدًا)، لكن كود الخدمة الدقيق الذي
  يكتبها لم يُقرأ في هذه الجولة (تمت قراءة طبقة المستودع (repo) فقط
  بالكامل، حسب نطاق المهمة) — سلوكها وقت الكتابة مُستنتَج من تسمية
  الأعمدة وتعليق `cost_at_sale_piasters` في الترحيل 0009، وليس مُتحقَّقًا
  منه مباشرة مقابل `derby/features/pos/orders_service.py`.
- `stock_movements.ref_type`/`ref_id` و`drawer_entries.ref_type`/
  `ref_id` (وكذلك `extra_drawer_entries.ref_type`/`ref_id`) هي مراجع
  متعددة الأشكال (polymorphic) بالاتفاق (بلا FK، لأن SQLite لا يستطيع
  الإشارة إلى "أيّ جدول يسمّيه ref_type") — طبقة المستودع لا تُقيِّد أو
  تقرأ أبدًا القيم المحتملة لـ `ref_type` بما يتجاوز ما هو ظاهر في
  مواضع الاستدعاء (`'order'`، `'expense'`، `'purchase'` تظهر في تعبئة
  migrations.py بأثر رجعي وفي docstring/أنواع drawer_repo الخاصة بالوحدة)،
  فلم يتسنَّ تأكيد المجموعة الكاملة من قيم `ref_type` المستخدمة حاليًا
  بشكل تام دون قراءة كل ملف خدمة يستدعي
  `create_entry`/`create_movement`.
- `extra_drawer_entries.shift_id` لا يحمل عبارة `FOREIGN KEY` في جملة
  `CREATE TABLE` (بخلاف `drawer_entries.shift_id`، الذي لا يحمل واحدة
  أيضًا، لأنه أُضيف عبر `ALTER TABLE ADD COLUMN` بسيط في الترحيل 0014 —
  لا يمكن لـ `ALTER TABLE` في SQLite إضافة قيد `FOREIGN KEY` إلى جدول
  قائم). كلا العمودين يُستخدَمان كمفاتيح خارجية بالاتفاق/بانضباط طبقة
  الخدمة فقط، وليس بإلزام على مستوى قاعدة البيانات عبر
  `PRAGMA foreign_keys=ON`. هذا مُدوَّن هنا بدلًا من عرضه كسهم FK عادي
  بلا هذا التحفُّظ.
- `recipe_lines.owner_id` وحقول `ref_id` في كلٍّ من `stock_movements`/
  `drawer_entries` هي، بالمثل، مراجع متعددة الأشكال غير مُلزَمة — تُعرَض
  في مخطط ER كعلاقات من أجل سهولة القراءة، لكنها ليست مفاتيح خارجية SQL
  حقيقية، وقاعدة `foreign_keys=ON` في SQLite لا تتحقق منها.
- تمت قراءة ملفات المستودع (repository) بالكامل؛ أما منطق الأعمال في
  طبقة *الخدمة* التي تستدعيها (آلات الحالة، قواعد الخصم/الموافقة، حسابات
  خصم المخزون، حسابات الشيفت/الدرج) فكان خارج نطاق هذه الجولة بشكل
  صريح، ولم تتم مراجعته إلا بتصفُّح docstrings المُقتبَسة داخل
  migrations.py وملفات المستودع نفسها، لا بقراءته من طرف إلى طرف.
