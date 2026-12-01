# المخزون، الوصفات، والمستلزمات

يغطي هذا المستند نظام مخزون المواد الخام (المخزون)، خصم المخزون المستند إلى
الوصفات عند الدفع، تدفق تنبيهات إعادة الطلب/انخفاض المخزون، وقائمة
"المستلزمات" الأخف وزناً والمنفصلة عنه.

الأموال في كل هذا المستند عدد صحيح من القروش (انظر `CLAUDE.md` §Conventions
و `derby/core/utils/money.py`). كميات المخزون والتكلفة المتوسطة من نوع
`REAL` (الكسور بالجرام/المل أمر شائع) — انظر التعليق في
`derby/core/db/stock_items_repo.py:1-8`.

## المحتويات

- [نظامان منفصلان: المخزون والمستلزمات](#نظامان-منفصلان-المخزون-والمستلزمات)
- [شاشة المخزون (`InventoryScreen`)](#شاشة-المخزون-inventoryscreen)
- [الوصفات (`RecipeEditorDialog`)](#الوصفات-recipeeditordialog)
- [خصم المخزون عند البيع — سلسلة الاستدعاء بالتفصيل](#خصم-المخزون-عند-البيع--سلسلة-الاستدعاء-بالتفصيل)
- [المشتريات والتكلفة بالمتوسط الموزون](#المشتريات-والتكلفة-بالمتوسط-الموزون)
- [الهدر، الجرد، ومسار الإصلاح](#الهدر-الجرد-ومسار-الإصلاح)
- [تنبيهات إعادة الطلب / انخفاض المخزون](#تنبيهات-إعادة-الطلب--انخفاض-المخزون)
- [المستلزمات (قائمة التسوق) — الخدمة والشاشة](#المستلزمات-قائمة-التسوق--الخدمة-والشاشة)
- [المخططات](#المخططات)
- [غير مؤكد](#غير-مؤكد)

## نظامان منفصلان: المخزون والمستلزمات

يسهل الخلط بينهما لكنهما منفصلان عن قصد:

- **المخزون** (`derby/features/inventory/`) — عناصر مخزون المواد الخام
  (طحين، لبن، أكواب…) بكميات، وصفات، تكلفة متوسطة موزونة، ومشتريات رسمية
  من الموردين. الشاشة: `InventoryScreen`
  (`derby/features/inventory/inventory_screen.py:45`).
- **المستلزمات** (`derby/features/supplies/`) — قائمة "أشياء يجب شراؤها"
  بسيطة (منظفات، ورق طابعة…)، بدون أي تتبع لكمية المخزون على الإطلاق.
  يمكن تحويل العنصر المشترى اختيارياً إلى مصروف حقيقي (للمالك فقط). الشاشة:
  `SuppliesScreen` (`derby/features/supplies/supplies_screen.py:47`).

## شاشة المخزون (`InventoryScreen`)

شاشة خاصة بالمالك فقط (`derby/features/inventory/inventory_screen.py`)
بها ثلاث تبويبات، تُبنى في `_build_ui` (`inventory_screen.py:54`):

### تبويب المخزون (Stock)

أعمدة الجدول: الاسم، الكمية+الوحدة، الحد الأدنى للكمية، التكلفة المتوسطة،
القيمة (الكمية × التكلفة المتوسطة)، الحالة، الإجراءات
(`inventory_screen.py:85-146`).

- **الحالة** لكل صف (`_reload_stock_tab`, `inventory_screen.py:113-120`):
  - `current_qty < 0` ← "سالب" (بيع أكثر من المتوفر)
  - وإلا `current_qty <= min_qty` ← "منخفض"
  - وإلا ← "جيد"
- **"إضافة عنصر" (Add item)** ← `StockItemDialog`
  (`inventory_dialogs.py:51`): الاسم (فريد، يُتحقق منه عبر
  `stock_items_repo.find_by_name`)، الوحدة (`g`/`kg`/`ml`/`l`/`piece`،
  `stock_items_repo.UNITS`)، الحد الأدنى للكمية، علامة التفعيل. العناصر
  الجديدة تبدأ دائماً بـ `current_qty = 0`، `avg_cost_piasters = 0`
  (`stock_items_repo.create_stock_item:19-35`).
- **"تعديل" (Edit)** ← نفس الحوار، معبّأ مسبقاً؛ يمكن إعادة التسمية، تغيير
  الوحدة، الحد الأدنى للكمية، أو إلغاء التفعيل.
- زر **"شراء" (Purchase)** في أي صف يفتح نفس حوار `PurchaseDialog` الذي
  يفتحه زر الإضافة في تبويب المشتريات (وليس مقيّداً بذلك الصف).
- **"هدر" (Waste)** ← `WasteDialog` (`inventory_dialogs.py:118`): الكمية
  (يجب أن تكون `>0`) + سبب نصي *مطلوب* ← `stock_service.record_waste`.
- **"جرد" (Stocktake)** ← `StocktakeDialog` (`inventory_dialogs.py:165`):
  يعرض الكمية الحالية، ويسمح بإدخال كمية معدودة + ملاحظة اختيارية ←
  `stock_service.record_stocktake`.
- زر **"قائمة إعادة الطلب" (Reorder list)** ← `ReorderListDialog`.
- لوحة التصدير: CSV/XLSX لجدول المخزون
  (`export_stock_csv`/`export_stock_xlsx`).

### تبويب المشتريات (Purchases)

- **إضافة مشترى** ← `PurchaseDialog` (`inventory_dialogs.py:296`): اختيار
  مورد (اختياري)، تاريخ، خانة اختيار "مدفوع"، وسطر أو أكثر
  (`_PurchaseLineRow`, `inventory_dialogs.py:261`)، كل سطر هو عنصر مخزون +
  كمية + تكلفة الوحدة؛ يُعرض إجمالي متحرك. يُحفظ عبر
  `stock_service.record_purchase`.
- جدول سجل المشتريات: التاريخ، المورد، الإجمالي، حالة الدفع/عدم الدفع،
  و(إن كان غير مدفوع) زر **"تم الدفع" (mark paid)** ←
  `stock_service.mark_purchase_paid`.
- لوحة التصدير: CSV/XLSX للمشتريات.

### تبويب الموردين (Suppliers)

- **إضافة مورد** ← `SupplierDialog` (`inventory_dialogs.py:211`): الاسم
  (مطلوب)، الهاتف، ملاحظات.
- الجدول: الاسم، الهاتف، المبلغ المستحق
  (`suppliers_repo.amount_owed_piasters` — مجموع `total_cost_piasters`
  لمشتريات هذا المورد غير المدفوعة، `suppliers_repo.py:48-53`)، زر تعديل.

## الوصفات (`RecipeEditorDialog`)

يُفتح من شاشة تعديل المنتج أو الإضافة نفسها (وليس من `InventoryScreen`
نفسها)، عبر
`derby/features/inventory/recipe_editor_dialog.py:74` (`RecipeEditorDialog`).
يُحرّر صفوف `recipe_lines`، المحددة بزوج متعدد الأشكال
`(owner_type, owner_id)` — حيث `owner_type` هو `"product"` أو `"addon"`
(`recipes_repo.OWNER_PRODUCT` / `OWNER_ADDON`، `recipes_repo.py:15-16`) —
بدلاً من مفتاح خارجي، لأن مفاتيح SQLite الخارجية لا يمكنها الإشارة إلى
"أي جدول يسميه owner_type" (توضيح في `recipes_repo.py:1-9`). عدم وجود
وصفة لعنصر ما يعني "لا يوجد خصم مخزون لهذا العنصر"، وليس خطأً.

- كل صف: عنصر مخزون + "الكمية لكل وحدة" (كمية هذا العنصر التي تستهلكها
  وحدة واحدة من المنتج/الإضافة).
- يُحسب حياً أثناء التحرير (`_recompute`, `recipe_editor_dialog.py:145`):
  - **التكلفة** = مجموع (`qty_per_unit` × `avg_cost_piasters` الحالية لعنصر
    المخزون)، مقرّبة لأقرب قرش.
  - **نسبة الهامش %** =
    `(selling_price_piasters − cost) / selling_price_piasters × 100`،
    تُعرض فقط إذا كان `selling_price_piasters > 0`.
  - هذا الهامش معاينة واجهة فقط وقت التحرير — **لا** يُخزَّن في أي مكان،
    ويُعاد حسابه دائماً مقابل التكلفة المتوسطة *الحالية* لعناصر المخزون،
    وليس أي تكلفة تاريخية.
- **الحفظ** ← `recipes_repo.set_recipe` (`recipes_repo.py:19-33`): يحذف
  *كل* الصفوف الموجودة لهذا العنصر ويعيد إدراج المجموعة الحالية — لا يوجد
  إضافة/حذف تدريجي على مستوى قاعدة البيانات، فقط في صفوف الحوار في
  الذاكرة حتى الحفظ.

## خصم المخزون عند البيع — سلسلة الاستدعاء بالتفصيل

يُحفَّز مرة واحدة لكل طلب، عند تحوّله إلى مدفوع. يوجد موضعا استدعاء ويبدو
المساران متطابقين عند نقطة النهاية:

1. `derby/features/pos/orders_service.py:377` — `pay()`، مسار الدفع
   العادي في نقطة البيع، يستدعي
   `stock_service.apply_sale_deductions(conn, order_id, requesting_user["id"])`
   مباشرة بعد `orders_repo.mark_order_paid`، وذلك داخل نفس المعاملة
   (transaction) التي تُلتزم (commit) مرة واحدة عند `orders_service.py:386`.
2. `derby/features/customers/customer_service.py:149` — سداد طلب/دين
   العميل عبر تدفق رصيد العميل يستدعي نفس
   `stock_service.apply_sale_deductions`.

داخل `apply_sale_deductions` (`stock_service.py:189-213`):

1. لكل `order_item` في الطلب (`orders_repo.list_order_items`):
   - إذا كان `kind == "product"`: يستدعي `_deduct_recipe` لوصفة المنتج
     نفسه (`recipes_repo.OWNER_PRODUCT`، مضروبة في `qty` الخاصة بالسطر)،
     ثم يستدعي `_deduct_recipe` مرة أخرى لكل إضافة من إضافاته التي لها
     `addon_id` (`recipes_repo.OWNER_ADDON`). مجموع الاثنين يُكتب مرة
     أخرى على `order_item` كـ `cost_at_sale_piasters`
     (`orders_repo.set_cost_at_sale`, `orders_repo.py:368-376`) — السطر
     الذي لا وصفة له على الإطلاق يحصل على `0`، أبداً `NULL` (تبقى `NULL`
     محجوزة للعناصر من قبل المرحلة 9، حسب التعليق في
     `orders_repo.py:369-373`).
   - إذا كان `kind == "ps_time"`: التكلفة هي `_ps_item_cost`
     (`stock_service.py:216-228`) — سطر البلايستيشن ليس له وصفة؛ تكلفته
     الممكنة الوحيدة هي `hourly_cost_piasters` الاختيارية للجهاز (0
     افتراضياً) محسوبة تناسبياً مع `billed_minutes`.
2. `_deduct_recipe` (`stock_service.py:158-186`)، لمالك وصفة واحد: لكل
   `recipe_line`، `qty_delta = -(qty_per_unit × multiplier)` (سالب =
   استهلاك)؛ يقرأ `avg_cost_piasters` الحالية لعنصر المخزون لتسعير هذا
   الخصم؛ يكتب `current_qty` الجديدة عبر `stock_items_repo.set_qty_and_cost`؛
   ويُدرج صف `stock_movements` من النوع `TYPE_SALE` مع
   `ref_type="order_item", ref_id=item["id"]`
   (`stock_movements_repo.create_movement`). **يُسمح للمخزون أن يصبح
   سالباً** — "لا يجوز أبداً منع الكافيه من البيع"
   (`stock_service.py:170-172`) — عمود الحالة/انخفاض المخزون هو ما يُظهر
   التحذير الناتج.

الرجوع عند الإلغاء (void): `orders_service.void()` (`orders_service.py:410`)
يستدعي `stock_service.reverse_sale_deductions(conn, order_id, requesting_user["id"])`
*قبل* `orders_repo.mark_order_void`. لكل حركة من نوع `TYPE_SALE` مرتبطة
بعناصر ذلك الطلب، يُدرج حركة `TYPE_RETURN` معادلة ومعكوسة ويستعيد
`stock_items.current_qty` — الصفوف الأصلية لا تُعدَّل أبداً؛ يبقى السجل
دفترياً إضافياً فقط (append-only) (`stock_service.py:231-251`).

## المشتريات والتكلفة بالمتوسط الموزون

`stock_service.record_purchase` (`stock_service.py:68-114`)، يُستدعى من
`PurchaseDialog`:

1. يتحقق من أن كل سطر `qty > 0`؛ يحسب
   `total_cost_piasters = Σ round(qty × unit_cost_piasters)`.
2. ينشئ صف `purchases`، ثم لكل سطر: ينشئ صف `purchase_lines`، يستدعي
   `_apply_weighted_average` (`stock_service.py:53-65`)، ويُدرج صف
   `stock_movements` من النوع `TYPE_PURCHASE` مع
   `unit_cost_snapshot_piasters` = تكلفة وحدة هذا السطر.
3. إذا كان المشترى مُعلَّماً كمدفوع، فإن `_file_purchase_expense`
   (`stock_service.py:127-136`) يسجّل مصروفاً عادياً تحت فئة "مشتريات"
   (يُنشَأ تلقائياً إذا لم يكن موجوداً، `_supplies_category_id`)، ويضع
   علامة الدفع على المشترى مع رابط لذلك المصروف
   (`purchases_repo.mark_paid`)، وينشئ قيداً في `drawer_repo` من نوع
   `TYPE_PURCHASE` بقيمة `-total_cost_piasters` (خروج نقدية). المشترى غير
   المدفوع يتجاوز كل هذا حتى يُستدعى `mark_purchase_paid`
   (`stock_service.py:139-152`) فيما بعد من تبويب المشتريات.

**معادلة التكلفة بالمتوسط الموزون** (`_apply_weighted_average`,
`stock_service.py:53-65`):

```
existing_qty   = max(current_qty, 0)        # negative (oversold) stock never drags the average down
existing_value = existing_qty * avg_cost_piasters
added_value    = qty_added * unit_cost_piasters
new_avg_cost   = (existing_value + added_value) / (existing_qty + qty_added)
                 # falls back to unit_cost_piasters if that denominator is 0
new_current_qty = current_qty + qty_added    # NOT clamped to 0 — the real (possibly negative) qty is kept
```

هذه هي "تكلفة العنصر" المستخدمة في كل مكان تحتاج فيه الوصفة إلى تكلفة
للوحدة: معاينة الهامش في `RecipeEditorDialog`، ولقطة التكلفة لكل عملية
بيع في `_deduct_recipe`، و `stock_service.stock_value_piasters`
(`stock_service.py:319-323`، `Σ current_qty × avg_cost_piasters` على
العناصر النشطة — هذا هو رقم "قيمة المخزون" المعروض في قسم "مراجعة
البضاعة" الخاص بالمالك فقط في `DrawerScreen`، `drawer_screen.py:227-238`).

**لا يوجد رقم ربح على مستوى العنصر مُخزَّن أو محسوب** بخلاف هذا — ربح
التقارير (صافي المبيعات − المصروفات النشطة، أساس نقدي، بدون تكلفة بضاعة
مباعة) مُعرَّف في `CLAUDE.md` §Conventions و `report_service.py`، وهو رقم
منفصل وأقل تفصيلاً من تكلفة الوصفة هذه.

## الهدر، الجرد، ومسار الإصلاح

- `stock_service.record_waste` (`stock_service.py:257-275`): يتطلب
  `qty > 0` وسبباً غير فارغ؛ يكتب حركة `TYPE_WASTE` بـ
  `qty_delta = -qty` ويُنقِص `current_qty`.
  `stock_service.waste_cost_piasters` (`stock_service.py:278-279`) يجمع
  `-qty_delta × unit_cost_snapshot_piasters` لحركات الهدر ضمن نطاق
  *تاريخ العمل* (`stock_movements_repo.sum_waste_cost_in_range`)، بما
  يطابق كيفية تحديد النطاقات للطلبات/المصروفات في أماكن أخرى.
- `stock_service.record_stocktake` (`stock_service.py:282-304`): يحسب
  `difference = counted_qty − current_qty`؛ إذا كان غير صفري، يكتب حركة
  `TYPE_ADJUSTMENT` لهذا الفرق، ثم يضبط `current_qty` مباشرة إلى القيمة
  المعدودة (وليس بجمع الحركات).
- `stock_service.recompute_current_qty` (`stock_service.py:310-316`):
  مسار الإصلاح — يعيد حساب `current_qty` كمجموع كل `qty_delta` لحركات
  `stock_movements` الخاصة بهذا العنصر ويستبدل القيمة المخزَّنة.
  `stock_movements` موثَّق على أنه "المصدر الوحيد للحقيقة بالنسبة لكمية
  المخزون"، وأن `stock_items.current_qty` مجرد انعكاس (projection)
  مخزَّن مؤقتاً (`stock_movements_repo.py:1-5`).

## تنبيهات إعادة الطلب / انخفاض المخزون

- **تعريف انخفاض المخزون**: `stock_items_repo.list_low_stock`
  (`stock_items_repo.py:51-54`) — العناصر النشطة حيث
  `current_qty <= min_qty`. هذا الشرط بالضبط هو أيضاً ما يُظهر شارة الحالة
  "منخفض" في تبويب المخزون (المخزون السالب له حالته الخاصة الأشد خطورة
  "سالب"، وله الأولوية).
- **قائمة إعادة الطلب** (`reorder_service.build_reorder_list`,
  `reorder_service.py:34-46`): لكل عنصر منخفض المخزون،
  - `target_qty` = عمود `target_qty` الخاص بالعنصر نفسه إن كان مضبوطاً
    وأكبر من `0` (`stock_items.target_qty`، الترحيل 0016)، **وإلا**
    `min_qty × 2` (`_DEFAULT_TARGET_MULTIPLIER = 2.0`,
    `reorder_service.py:17,28-31`).
  - `suggested_qty = max(0, target_qty − current_qty)`.
  - يُستنتج المورد وليس مخزَّناً: آخر مشترى تضمّن هذا عنصر المخزون
    (`purchases_repo.last_supplier_name_for_stock_item`,
    `purchases_repo.py:64-82`، مرتَّب بـ `purchase_date DESC, id DESC`،
    `LIMIT 1`)؛ العناصر التي لم تُشترى أبداً (أو اشتُريت بلا مورد) تُجمَّع
    تحت "بدون مورد".
  - مُجمَّعة كـ `{supplier_name: [ReorderLine, ...]}`.
- **`ReorderListDialog`** (`reorder_list_dialog.py:16`): جدول للقراءة
  فقط (المورد، العنصر، الحالي، المستهدف، المقترح)، بالإضافة إلى زر
  **"نسخ" (copy)** ينسخ `reorder_service.build_plain_text` إلى الحافظة
  (مُجمَّع بحسب المورد، بلا تمييز للموردين العاجلين — هذه القائمة ليس لها
  مفهوم للعجلة، على عكس `supplies`).
- يمكن تغيير الكمية المستهدفة من هنا: `reorder_service.set_target_qty`
  (`reorder_service.py:49-58`) يكتب `stock_items.target_qty` مباشرة
  ويسجّل `reorder_target_changed`.
- `InventoryScreen.low_stock_count()` (`inventory_screen.py:244-245`)
  يكشف عدد عناصر انخفاض المخزون لشاشات أخرى (مثلاً شارة في الشريط
  الجانبي) لاستعلامه دون تكرار الاستعلام.

## المستلزمات (قائمة التسوق) — الخدمة والشاشة

ليس نظام مخزون: العناصر هنا **لا تتبع كمية** على الإطلاق، فقط ملاحظة
نصية حرة `quantity_note`
(`derby/features/supplies/supplies_service.py:1-8`).

- **الحالات**: `needed` ← `bought` ← اختيارياً تُحوَّل إلى مصروف؛ أو
  `needed` ← `dropped` (إلغاء). ثوابت `supplies_repo.STATUS_*`.
- **الأولوية**: عادية / عاجلة (`PRIORITY_NORMAL`/`PRIORITY_URGENT`).
- **الشاشة** (`SuppliesScreen`, `supplies_screen.py:47`): صف إضافة سريع
  (الاسم، ملاحظة الكمية، الأولوية، زر الإضافة)؛ فلتر (مطلوب / مشترى /
  الكل) + بحث نصي حر؛ قائمة قابلة للتمرير من البطاقات.
  - **"شراء" (mark bought)** ← `supplies_service.mark_bought` (أي
    مستخدم).
  - **"تعديل" (edit)** ← `SupplyEditDialog`.
  - **"إلغاء" (cancel)**، مع رسالة تأكيد ←
    `supplies_service.cancel_supply` (الحالة ← `dropped`، أبداً حذف
    نهائي — "يبقى في سجل التدقيق والتاريخ"، `supplies_service.py:81-90`).
  - بعد الشراء، إذا كان المستخدم يملك صلاحية
    `permissions.manage_supplies_costs` ولم يُحوَّل العنصر بعد: **"تحويل
    لمصروف" (convert to expense)** ← `ConvertToExpenseDialog` ←
    `supplies_service.convert_to_expense` (`supplies_service.py:93-130`):
    للمالك فقط (يُتحقق منه مزدوجاً على مستوى الخدمة أيضاً، وإلا تُرفع
    `PermissionDeniedError`)، يجب أن تكون حالة العنصر `bought`، ويجب أن
    تكون التكلفة `> 0`؛ يُنشئ مصروفاً حقيقياً
    (`expenses_service.create_expense`، تحت الفئة المختارة، بوصف يحمل
    اسم العنصر) ويربطه مجدداً عبر `supplies_repo.set_cost_and_expense`.
  - **"نسخ القائمة" (copy list)** و **"واتساب" (send via WhatsApp)**:
    كلاهما يُنشئ نفس القائمة النصية للعناصر التي ما زالت مطلوبة (مع
    تمييز العاجل) عبر `supplies_service.copy_list_as_text`
    (`supplies_service.py:137-149`)؛ واتساب يمر عبر تسليم مُبادر من
    المستخدم في `derby/core/integrations/whatsapp.py` (لا يُنشئ هذا
    التطبيق أي طلب HTTP — انظر `CLAUDE.md` §Hard constraint 1).

كل من المستلزمات ومشتريات المخزون يمكن أن تُنتج في النهاية صف
`expenses`، لكن عبر فئات مختلفة وأوصاف افتراضية مختلفة: مشترى رسمي من
`stock_service.record_purchase` (مدفوع) يُسجَّل تحت "مشتريات"؛ المستلزم
المحوَّل يُسجَّل تحت أي فئة يختارها المالك في `ConvertToExpenseDialog`
(الافتراضي "أدوات شغل" إن وُجدت).

## المخططات

### خصم المخزون عند البيع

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

### تدفق تنبيه إعادة الطلب / انخفاض المخزون

```mermaid
flowchart TD
    A[stock_items_repo.list_low_stock\nكمية حالية <= الحد الأدنى، النشطة فقط] --> B{لكل عنصر منخفض المخزون}
    B --> C[target_qty = item.target_qty إن كان مضبوطاً وأكبر من صفر\nوإلا min_qty * 2]
    C --> D[suggested_qty = max(0, target_qty - current_qty)]
    D --> E[supplier = purchases_repo.last_supplier_name_for_stock_item\nمورد آخر سطر مشترى، وإلا "بدون مورد"]
    E --> F[تجميع في {supplier: [ReorderLine...]}]
    F --> G[جدول ReorderListDialog]
    G --> H[نسخ -> نص عادي إلى الحافظة]
    F -.يمكن للمالك التعديل.-> I[reorder_service.set_target_qty\nيكتب stock_items.target_qty]
```

## غير مؤكد

- تعريفات SQL/الأعمدة الدقيقة لـ `stock_items.target_qty` (الترحيل
  0016) وبنية الجداول الكاملة لـ `stock_movements`/`recipe_lines`/
  `purchases`/`purchase_lines`/`suppliers` استُنتجت من استخدام طبقة
  المستودعات (repositories)، وليس من قراءة مباشرة لـ
  `derby/core/db/migrations.py`.
- لم يُتحقَّق مما إذا كانت أي شاشة بخلاف `RecipeEditorDialog` تُظهر
  معاينة تكلفة/هامش الوصفة (مثل شاشات تعديل المنتج/الإضافة التي تفتحه) —
  فقط الحوار نفسه قُرئ.
- لم يُتتبَّع ما إذا كان `InventoryScreen.low_stock_count()` مرتبطاً
  فعلياً بشارة في الشريط الجانبي/لوحة المعلومات أبعد من العثور على
  الدالة نفسها.
- فحص الصلاحية الدقيق الذي يحكم كامل `InventoryScreen` (للمالك فقط، حسب
  توضيحه الخاص) لم يُتتبَّع إلى
  `derby/features/auth/permissions.py` — فقط استدعاءات الصلاحية الخاصة
  بكل ميزة في `SuppliesScreen` و `DrawerScreen` قُرئت.
- `derby/features/menu/price_parsing.py` (المستخدم في
  `ConvertToExpenseDialog` لتحليل التكلفة المكتوبة) لم يُفتح؛ صيغة
  الإدخال المقبولة بالضبط مفترَضة من السياق، وليست مؤكَّدة.
