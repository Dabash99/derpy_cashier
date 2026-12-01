# شاشات نقطة البيع (POS)، المنتجات، والطاولات

تتناول هذه الوثيقة الشاشات التشغيلية الثلاث الأساسية في Derby: شاشة
الكاشير/نقطة البيع (POS)، شاشة المنتجات الخاصة بالمالك فقط، وشاشة
الطاولات. جميع القيم المالية في هذه الوثيقة هي أعداد صحيحة بالقرش
(انظر `derby/core/utils/money.py`، و`CLAUDE.md`).

## جدول المحتويات

1. [شاشة نقطة البيع (الكاشير)](#1-شاشة-نقطة-البيع-الكاشير)
2. [شاشة المنتجات](#2-شاشة-المنتجات)
3. [شاشة الطاولات](#3-شاشة-الطاولات)
4. [مخططات التدفق](#4-مخططات-التدفق)
   - 4.1 فاتورة جديدة — تيك أواي
   - 4.2 فاتورة جديدة — طاولة داخل الكافيه
   - 4.3 فاتورة جديدة — جهاز بلايستيشن (الربط من جهة نقطة البيع فقط)
   - 4.4 إضافة / حذف / تعديل عنصر في السلة
   - 4.5 اختيار الإضافات (Add-ons)
   - 4.6 نقل فاتورة (move_order_dialog.py)
   - 4.7 الدفع (كاش / إنستاباي)
   - 4.8 تطبيق الخصم + بوابة موافقة المالك
   - 4.9 إلغاء الطلب + بوابة رقم PIN الخاص بالمالك
5. [تدفق استيراد/تصدير CSV للمنتجات](#5-تدفق-استيرادتصدير-csv-للمنتجات)
6. [عناصر غير مؤكدة / غير مكتملة](#6-عناصر-غير-مؤكدة--غير-مكتملة)

---

## 1. شاشة نقطة البيع (الكاشير)

**الملف:** `derby/features/pos/pos_screen.py` (`PosScreen`)

### الغرض

هي الشاشة التي يستخدمها الكاشير لبناء وتحصيل طلب واحد في كل مرة، سواء
كان تيك أواي، أو طاولة داخل الكافيه، أو (بشكل غير مباشر) جهاز
بلايستيشن. وهي عبارة عن `QStackedWidget` بصفحتين: **صفحة اختيار**
(اختيار طاولة فاضية أو بدء تيك أواي) و**صفحة العمل** (شبكة المنتجات +
السلة).

### عناصر الواجهة

| العنصر | الـ Widget | ملاحظات |
|---|---|---|
| شبكة الاختيار | `QGridLayout` من `QPushButton` | زر واحد لكل طاولة نشطة فاضية (`tables_repo.list_tables(active_only=True)` مطروحًا منها أي طاولة لديها طلب مفتوح)، بأربعة أعمدة. `pos_screen.py:_refresh_chooser` |
| زر "تيك أواي" | `QPushButton` | يبدأ مسودة تيك أواي فاضية معلّقة. `pos_screen.py:_build_chooser_page` |
| عنوان الطلب | `QLabel` (role="title") | اسم الطاولة/الجهاز، أو تسمية التيك أواي، أو `ar.TABLES_TAKEAWAY_SECTION` |
| زر "دفع" | `QPushButton` (primary) | في الشريط العلوي، ويُضاف أولًا بحيث يضعه اتجاه RTL أقرب إلى حافة البداية؛ يكون معطّلًا أثناء تشغيل جلسة بلايستيشن (`CartPanel.pay_allowed_changed`) |
| زر "إلغاء الطلب" | `QPushButton` (danger) | في الشريط العلوي |
| زر "رجوع" | `QPushButton` | يعود إلى صفحة الاختيار |
| `ProductGrid` | `derby/features/pos/product_grid.py` | أزرار الفئات + بحث عربي + شبكة بطاقات متجاوبة |
| `CartPanel` | `derby/features/pos/cart_panel.py` | عناصر السلة، الإجمالي الفرعي/الخصم/الإجمالي، زر الخصم |

### إنشاء الطلب بشكل مؤجّل (Lazy)

فتح طاولة فاضية (`open_table`) أو بدء تيك أواي (`start_takeaway_pending`)
**لا** ينشئ صفًا في `orders` بعد — بل يُنشئ فقط حالة "معلّقة" في
الذاكرة (`_pending_table_id` / `_pending_is_takeaway` /
`_pending_label`). يتم إنشاء الصف بشكل مؤجّل عبر
`_materialize_pending_order()` في اللحظة التي يُضاف فيها أول عنصر
(`pos_screen.py:127-144`). الدوال `orders_service.get_or_create_table_order`
و`orders_service.create_takeaway_order` هما من يقومان بعملية الإدخال
الفعلية (`orders_repo.create_order`). مغادرة الشاشة
(`PosScreen.leave_screen`) تتجاهل أي اختيار معلّق لم يُحوَّل إلى صف
بعد، وتستدعي `orders_service.auto_cancel_empty_open_orders` لتنظيف أي
طلب انتهى به الأمر مفتوحًا بصفر عناصر (مثلًا إذا أُزيلت كل عناصره
مجددًا).

### الأزرار / الإجراءات — التتبّع الكامل

| الزر / الإجراء | المُعالِج (Handler) | سلسلة استدعاء قاعدة البيانات |
|---|---|---|
| زر اختيار التيك أواي | `start_takeaway_pending(None)` | لا كتابة في قاعدة البيانات بعد (معلّق فقط) |
| زر اختيار الطاولة | `_on_start_table` → `open_table(table_id)` | `orders_repo.get_open_order_for_table`؛ وإن لم يوجد، تبقى الحالة معلّقة |
| الضغط على بطاقة منتج | `_on_product_clicked` | إن كان للمنتج مجموعات إضافات نشطة، يُفتح `AddonDialog` أولًا؛ ثم `_materialize_pending_order()` → `orders_service.add_item` → `orders_repo.create_order_item` / `create_item_addon` / `update_item_qty` (في حالة الدمج) → `orders_service.recompute_totals` → `orders_repo.update_order_totals` |
| "دفع" | `_on_pay_requested` | حواجز: لا يوجد طلب بعد، أو `subtotal_piasters <= 0` → `QMessageBox.warning`؛ وإلا يُفتح `PaymentDialog`؛ عند القبول، `print_invoice` ثم `_on_back_to_chooser` |
| "إلغاء الطلب" | `_on_cancel_requested` | إن لم يتحوّل الطلب إلى صف بعد، يغادر فقط؛ وإلا `cancel_order_ui.confirm_and_cancel_order` → `orders_service.cancel` → `orders_repo.mark_order_cancelled` + `audit_repo.log` |
| طلب خصم (من `CartPanel`) | `_on_discount_requested` | يفتح `DiscountDialog` (لا يفعل شيئًا إن لم يوجد طلب) |
| "رجوع" | `_on_back_to_chooser` | `leave_screen()` (تنظيف) ثم يعرض صفحة الاختيار |

### التنقّل بالرجوع (زر السهم، "رجوع"، Esc)

تتذكّر `PosScreen` الشاشةَ التي فُتحت منها صفحة العمل في
`self._came_from` (`pos_screen.py:57-61`) — وهو مفتاح نصي بسيط
(`"tables"` / `"playstation"` / `"daily_stats"`، أي لوحة المعلومات) أو
`None` إذا فُتحت من شبكة الاختيار الخاصة بهذه الشاشة نفسها. يُضبط هذا
المفتاح من `open_table()`، و`open_order()`، و
`start_takeaway_pending()`، وكل منها يأخذ معامل `came_from` اختياريًا
(`pos_screen.py:111-147, 226-231`)، ويُربَط لكل مصدر على حدة داخل
`MainWindow._build_screens` (`main_window.py:169-205`): تتصل شاشتا
الطاولات/البلايستيشن وبطاقات الطلبات المفتوحة في لوحة المعلومات كل
منها عبر دالة lambda صغيرة تمرّر مفتاح شاشتها الخاص (ملاحظة: مفتاح
شاشة لوحة المعلومات هو `"daily_stats"`، لا `"dashboard"`، بما يطابق
مُدخلها في `self._screens`).

تتجمّع ثلاثة محفّزات كلها في دالة واحدة هي `PosScreen.go_back()`
(`pos_screen.py:260-267`): زر السهم للرجوع (زر `QPushButton` مربّع
بخاصية `property("variant", "iconSquare")` وأيقونة PNG مُركَّبة
مسبقًا `icons.icon("arrow_back", variant="dark")` — وليس حرفًا
نصيًّا من يونيكود — مع تلميح/اسم وصولي `ar.POS_BACK_ARROW_TOOLTIP`،
يُضاف أولًا في `QHBoxLayout` الخاص بالرأس بحيث يضعه انعكاس RTL في
الزاوية العلوية عند حافة البداية)، وزر "رجوع" النصي الموجود من قبل،
ومفتاح Esc — المُربَط في
`MainWindow.keyPressEvent` (`main_window.py:281-300`) عبر تجاوز
(override) لدالة `keyPressEvent` (لا عبر `QShortcut`، حتى يعمل بشكل
حتمي بصرف النظر عن خصوصيات تركيز مدير النوافذ) يُعطَّل أثناء فتح نافذة
حوار منبثقة أو أثناء تركيز عنصر من نوع
`QLineEdit`/`QTextEdit`/`QPlainTextEdit` (`main_window.py:302-316`)،
ولا يعمل إلا عندما تكون `PosScreen.is_on_working_page()` صحيحة.

تعرض `go_back()` ← `_on_back_to_chooser()` (`pos_screen.py:269-280`)
دائمًا صفحة الاختيار الخاصة بهذه الشاشة نفسها أولًا — خيار افتراضي
آمن لا يحتاج إلى التحقّق من المصدر — ثم تُصدر إشارة `back_requested`
حاملةً مفتاح `came_from` المحفوظ (أو `""` إن لم يوجد). تقوم
`MainWindow._on_pos_back_requested` (`main_window.py:229-239`)
بالإضافة إلى ذلك بالتنقّل بالشريط الجانبي/مكدّس المحتوى إلى تلك
الشاشة **فقط إذا كان المفتاح لا يزال يُسمّي شاشة موجودة فعليًا في
`self._screens`** — إن كانت شاشة المصدر غائبة (مثلًا أُخفيت بسبب
تغيّر الدور) أو لم تُضبط أصلًا، يبقى المستخدم على شاشة اختيار نقطة
البيع المعروضة فعلًا، وهو السلوك الاحتياطي الموثَّق. يعمل هذا أيضًا
بعد نجاح الدفع أو الإلغاء (كلاهما يمرّان عبر `go_back()`)، لذا يُمسح
المصدر بشكل صحيح عند كل خروج من صفحة العمل، لا فقط عند الضغط الصريح
على زر الرجوع.

### حالات الفراغ / الأخطاء

- **لا توجد طاولات فاضية**: شبكة الاختيار تكون فاضية ببساطة (لم تُعثر على رسالة حالة فراغ صريحة في الكود — انظر "غير مؤكد").
- **السلة فاضية وتم الضغط على دفع**: `ar.POS_ERROR_EMPTY_CART_PAY` عبر `QMessageBox.warning`، سواء لم يتحوّل الطلب إلى صف بعد أو كان `subtotal_piasters <= 0`.
- **لا يوجد طلب بعد وتم الضغط على خصم**: `QMessageBox.information(ar.POS_CART_TITLE, ar.POS_EMPTY_CART)`.
- **السلة بلا عناصر**: `CartPanel.reload` يعرض `ar.POS_EMPTY_CART` كملصق واحد.
- **جلسة بلايستيشن قيد التشغيل**: `CartPanel._set_running_session` يعطّل زر الدفع ويعرض `ar.POS_PS_SESSION_RUNNING_HINT` بالإضافة إلى ملصق سعر مؤقت يتحدّث بشكل مباشر (`ar.POS_PS_PROVISIONAL_LINE`، يتحدّث كل ثانية عبر `QTimer`).

### لوحة السلة (`derby/features/pos/cart_panel.py`)

تُعاد بناؤها من قاعدة البيانات في كل `reload()`. كل سطر يعرض الاسم +
إجمالي السطر؛ أسطر المنتجات غير المرتبطة ببلايستيشن تحصل على
−/الكمية/+ /ملاحظة/حذف؛ أسطر بلايستيشن (`ps_time`) تحصل على زر حذف
فقط (مع بوابة موافقة المالك، انظر النظير في §4.6 — بالفعل راجع
"remove_ps_item" في جدول §1 أدناه).

| الإجراء | المُعالِج | استدعاء قاعدة البيانات |
|---|---|---|
| `−` / `+` الكمية | `_on_change_qty` | `orders_service.change_qty` (يرفع `QuantityOutOfRangeError` إذا خرجت القيمة عن نطاق 1–99، ويتم التعامل معها بتجاهلها) |
| الكمية تصل إلى 0 | `_on_change_qty` → `_on_remove_item` | `orders_service.remove_item` → `orders_repo.delete_order_item` + `recompute_totals` |
| "ملاحظة" | `_on_edit_note` عبر `QInputDialog` | `orders_service.set_item_note` → `orders_repo.update_item_note` |
| "حذف" على سطر منتج | `_on_remove_item` | `orders_service.remove_item` |
| "حذف" على سطر `ps_time` | `_on_remove_ps_item` | مربع تأكيد؛ إن لم يكن طالب الحذف هو المالك، `ask_for_owner_pin`؛ ثم `orders_service.remove_ps_item` → `ps_sessions_repo.mark_voided` + `orders_repo.delete_order_item` + `recompute_totals`؛ يُلتقط فيها `WrongApprovalPinError` / `ApprovalLockedOutError` |
| "خصم" | يُصدر إشارة `discount_requested`، تتم معالجتها في `PosScreen._on_discount_requested` | — |

---

## 2. شاشة المنتجات

**الملف:** `derby/features/menu/menu_screen.py` (`MenuScreen`) — شاشة
خاصة بالمالك فقط، تحتوي على تبويبين: المنتجات، ومجموعات الإضافات.

### الغرض

إدارة كتالوج المنتجات: الفئات، المنتجات (الاسم/السعر/الصورة/حالة
التفعيل/مجموعات الإضافات/الوصفة)، مجموعات الإضافات وإضافاتها، واستيراد
وتصدير CSV.

### تبويب المنتجات

| العنصر | الـ Widget | ملاحظات |
|---|---|---|
| صندوق البحث | `QLineEdit` | `arabic_search.filter_products_by_search` — يوحّد صيغ الألف/الياء/التاء المربوطة ويحذف التشكيل (`menu/arabic_search.py`) |
| خانة اختيار "إظهار غير النشط" | `QCheckBox` | يبدّل `active_only` في `products_repo.list_products` |
| خانة اختيار "المحذوفة" | `QCheckBox` (`ar.MENU_SHOW_ARCHIVED_CHECKBOX`، `menu_screen.py:_show_archived_checkbox`) | تُحوِّل `ProductsTable`/`CategoriesPanel`/`AddonGroupsPanel` إلى وضع العناصر المؤرشفة: تعرض فقط الصفوف المؤرشفة وتُبدِّل صف الإجراءات إلى "استعادة"/"حذف نهائي" — انظر [الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy) أدناه |
| "إضافة منتج" | `QPushButton` | يفتح `ProductDialog` (وضع الإضافة) |
| "استيراد CSV" | `QPushButton` | يفتح `ImportDialog` |
| "تصدير CSV" | `QPushButton` | `QFileDialog.getSaveFileName` → `csv_export.export_menu_csv` |
| `ProductsTable` | في الوسط | صورة مصغّرة/name_ar/name_en/السعر/الحالة/شارة "تحتاج مراجعة" |
| `CategoriesPanel` | على اليمين (حسب RTL) | قائمة الفئات، إضافة/إعادة تسمية/تحريك/تفعيل |

#### أزرار جدول المنتجات

| الزر | المُعالِج | استدعاء قاعدة البيانات |
|---|---|---|
| نقر مزدوج على الصف / "تعديل" | `_on_edit_product` | يفتح `ProductDialog(product_id=...)` (معطّل في وضع العناصر المؤرشفة) |
| "تعطيل/تفعيل" | `_on_toggle_product_active` | `products_repo.set_active` |
| "تأكيد السعر" | `_on_confirm_price` | `products_repo.confirm_price` (يمسح `needs_price_review` دون تغيير السعر) |
| "حذف" (بتنسيق خطر) | `_on_delete_clicked` → `menu_screen._on_delete_product` | `menu_service.delete_product` — انظر [الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy) أدناه |
| "استعادة" (وضع العناصر المؤرشفة فقط) | `_on_restore_clicked` → `menu_screen._on_restore_product` | `menu_service.restore_product` |
| "حذف نهائي" (وضع العناصر المؤرشفة فقط، بتنسيق خطر) | `_on_permanent_delete_clicked` → `menu_screen._on_permanent_delete_product` | `menu_service.permanently_delete_archived_product` |

#### مربع حوار المنتج (`derby/features/menu/product_dialog.py`)

الحقول: قائمة اختيار الفئة، name_ar، name_en، السعر
(`price_parsing.parse_product_price`، صارم: الأرقام العربية-الهندية
مقبولة، بحد أقصى منزلتين عشريتين، يرفض القيم السالبة/الفاضية)، الصورة
(اختيار/إزالة — الكتابة على القرص تُؤجَّل حتى الحفظ)، خانة اختيار
التفعيل، زر الوصفة (معطّل حتى يحصل المنتج على معرّف)، قائمة اختيار
مجموعات الإضافات.

عند الحفظ (`_on_save`):
1. يتحقق من اختيار الفئة، وأن name_ar ليس فاضيًا، وأن الاسم ليس مكررًا في تلك الفئة (`products_repo.is_name_duplicate`).
2. يحلّل السعر؛ وفي حالة `ValueError` يعرض `ar.MENU_PRODUCT_ERROR_PRICE_INVALID`.
3. يحدد إجراء الصورة (الاحتفاظ/التعيين/الإزالة) عبر `_resolve_image_file` → `images.save_product_image` / `images.delete_product_image` (الكتابة الفعلية على القرص تحدث هنا فقط).
4. `products_repo.create_product` (جديد) أو `products_repo.update_product` (تعديل، ويمسح أيضًا `needs_price_review`).
5. `addons_repo.set_product_addon_groups` (استبدال كامل).
6. إذا كان تعديلًا وتغيّر السعر، `audit_service.log("product_price_changed", ...)`.

#### لوحة الفئات (`derby/features/menu/categories_panel.py`)

| الزر | المُعالِج | استدعاء قاعدة البيانات |
|---|---|---|
| "إضافة" | `_on_add` | يتحقق من عدم الفراغ + عدم التكرار (`categories_repo.is_name_duplicate`) → `categories_repo.create_category` |
| "إعادة تسمية" | `_on_rename` | `categories_repo.rename_category` |
| "تحريك لأعلى/لأسفل" | `_on_move` | `categories_repo.move_category` (يبدّل `sort_order` مع الجار) |
| "تعطيل/تفعيل" | `_on_toggle_active` | `categories_repo.set_active` |
| "حذف" (بتنسيق خطر) | `_on_delete` | `menu_service.delete_category` — إذا كانت الفئة لا تزال تحتوي منتجات غير مؤرشفة، يُفتح `_CategoryDeleteChoiceDialog` أولًا (انظر [الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy) أدناه) |
| "استعادة" (وضع العناصر المؤرشفة فقط) | `_on_restore` | `menu_service.restore_category` |
| "حذف نهائي" (وضع العناصر المؤرشفة فقط، بتنسيق خطر) | `_on_permanent_delete` | `menu_service.permanently_delete_archived_category` |

التعطيل (`is_active`) والحذف/الأرشفة هما حالتان مستقلتان ومتعامدتان
منذ إضافة ميزة الحذف/الأرشفة أدناه — يمكن أن تكون الفئة أو المنتج
معطَّلًا (مخفيًا عن الكاشير، وقابلًا للتعديل) دون أن يكون مؤرشفًا على
الإطلاق. قبل هذه الميزة، كانت الفئات/المنتجات لا تُحذف نهائيًا أبدًا،
فقط تُعطَّل؛ انظر
[الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy)
للقواعد الحالية.

### الحذف والأرشفة والاستعادة (`menu_service.py`)

**الملف:** `derby/features/menu/menu_service.py` — الوحدة الوحيدة التي
يمر عبرها كل إجراء حذف/أرشفة/استعادة في شاشة المنتجات (أبدًا عبر وحدات
`*_repo` مباشرة)؛ وهي تعيد التحقق من `permissions.can_manage_menu` بنفسها
كبوابة ثانية على مستوى الخدمة، حتى وإن كانت شاشة المنتجات كاملة مخفية
أصلًا عن غير المالك من خلال الشريط الجانبي.

**الأرشفة مقابل الحذف النهائي — قاعدة القرار.** الضغط على "حذف" لمنتج،
أو فئة، أو إضافة، أو مجموعة إضافات لا يسأل المالك مطلقًا عن الاختيار
بين الأرشفة والحذف النهائي — النظام هو من يقرّر، بناءً على ما إذا كان
للصف أي "تاريخ استخدام" سابق أم لا:

| نوع الصف | فحص "وجود تاريخ" | إن وُجد تاريخ | إن لم يوجد |
|---|---|---|---|
| منتج | `menu_service.product_has_history` — تم طلبه فعلًا (`orders_repo.product_has_order_history`) أو له وصفة (`recipes_repo.has_recipe`) | **أرشفة** (`products_repo.archive_product`) | **حذف نهائي** (مسح الوصفة، فك ربط مجموعات الإضافات، حذف ملف الصورة، ثم `products_repo.delete_product`) |
| إضافة | `menu_service.addon_has_history` — تم اختيارها فعلًا في طلب (`orders_repo.addon_has_order_history`) أو لها وصفة | **أرشفة** | **حذف نهائي** (مسح الوصفة، ثم `addons_repo.delete_addon`) |
| فئة | وجود أي منتج غير مؤرشف **أو** مؤرشف لا يزال يشير إليها بعد تنفيذ خطوة المنتجات أدناه | **أرشفة** (`categories_repo.archive_category`) | **حذف نهائي** (`categories_repo.delete_category`) |
| مجموعة إضافات | وجود أي إضافة غير مؤرشفة **أو** مؤرشفة لا تزال تشير إليها بعد تنفيذ خطوة الإضافات أدناه | **أرشفة** (`addons_repo.archive_group`) | **حذف نهائي** (`addons_repo.delete_group`) |

الصف الذي أُرشف (لا الذي حُذف نهائيًا — فذاك الصف يكون قد اختفى
بالكامل) قد يفقد تاريخه لاحقًا (مثلًا تُمسح وصفته) ويمكن حينها حذفه
نهائيًا عبر "حذف نهائي"
(`permanently_delete_archived_product`/`..._addon`/`..._category`/
`..._addon_group`) — كل واحدة من هذه الدوال ترفع `ValueError` عادية إذا
كان الصف لا يزال له تاريخ، أو — بالنسبة لحاوية — لا يزال شيء يشير
إليها، فالواجهة من المفترض أن تعرض زر "حذف نهائي" فقط عندما يكون
نجاحه مضمونًا.

**الأرشفة تُعيد تسمية الصف، فتُحرِّر الاسم فورًا.** أرشفة منتج تضبط
`is_archived=1`، وتسجّل `archived_at_utc`، وتنسخ `name_ar` الحالي إلى
عمود جديد `archived_name_ar`، وتُعيد تسمية `name_ar` الفعلي إلى
"<الاسم> (محذوف #id)" — ونفس النمط للفئات/مجموعات الإضافات/الإضافات
(`archived_name`، بدون لاحقة `_ar`؛ تُضيف الهجرة (migration) رقم 0020
الأعمدة الثلاثة — `is_archived`، و`archived_at_utc`، و
`archived_name`/`archived_name_ar` — إلى الجداول الأربعة كلها). هذا ما
يسمح للمالك بإنشاء صف جديد بالاسم نفسه الذي استخدمه الصف المؤرشَف
فورًا، دون التعارض مع قيد `UNIQUE(category_id, name_ar)` في `products`
(الفئات/المجموعات/الإضافات لديها فقط فحص تكرار على مستوى التطبيق، بلا
قيد في قاعدة البيانات، لكن الأرشفة تُعيد تسميتها بالطريقة نفسها
للتناسق). "استعادة"
(`restore_product`/`restore_category`/`restore_addon`/
`restore_addon_group`) تُعيد الاسم الأصلي `archived_name(_ar)` بشكل
افتراضي، أو تقبل اسمًا جديدًا يكتبه المالك؛ وفي كلتا الحالتين، إذا كان
ذلك الاسم بالضبط مُستخدَمًا الآن لعنصر آخر، تُرفع `NameConflictError`
ويُطلب اسم مختلف بدلًا منه.

**فلتر "المحذوفة".** تفعيله في `MenuScreen`
(`ar.MENU_SHOW_ARCHIVED_CHECKBOX`) يُعيد استعلام كل قائمة بـ
`include_archived=True`/المؤرشفة فقط، ويستدعي
`ProductsTable.set_archived_mode(True)` (ونظيرها في
`CategoriesPanel`/`AddonGroupsPanel`) — وهذا يُبدِّل صف الإجراءات من
مجموعة التعديل/التفعيل/تأكيد السعر/الحذف الاعتيادية إلى مجموعة
استعادة فقط/حذف نهائي فقط (`products_table.py:_apply_archived_mode`)،
بدل عرض المجموعتين معًا.

**مربع حوار حذف فئة تحتوي منتجات.** تتطلب `delete_category` استراتيجية
(`strategy`) صريحة بمجرد أن تحتوي الفئة أي منتج غير مؤرشف — استدعاؤها
بلا استراتيجية يرفع `CategoryHasProductsError`، التي يلتقطها
`categories_panel.py:_on_delete` لفتح `_CategoryDeleteChoiceDialog`
(`categories_panel.py:38-90`): مربع حوار مشروط بزري اختيار، أبدًا
باختيار صامت —
- **"نقل المنتجات"** (`STRATEGY_MOVE`، مُحدَّد مسبقًا كلما وُجدت فئة
  أخرى): قائمة `QComboBox` بكل فئة *أخرى*؛ عند التأكيد، يُنقَل كل
  منتج غير مؤرشف في الفئة المحذوفة إليها (`products_repo.move_to_category`)
  بعد التحقق من عدم تعارض أي من أسمائها في الفئة الهدف
  (`NameConflictError` إن وُجد تعارض)، ثم تُحذف/تُؤرشف الفئة (الفاضية
  الآن من المنتجات غير المؤرشفة) وفقًا للجدول أعلاه.
- **"حذف المنتجات مع القسم"** (`STRATEGY_DELETE_WITH_PRODUCTS`،
  مُحدَّد مسبقًا/مفروض عند عدم وجود فئة أخرى للنقل إليها): يُمرَّر كل
  منتج غير مؤرشف عبر `delete_product` نفسها (فيُؤرشف أو يُحذف نهائيًا
  كل واحد بحسب تاريخه الخاص)، ثم تتبعه الفئة.

زر "حذف" في تبويب مجموعات الإضافات لمجموعة يتبع الشكل نفسه (حذف كل ما
بداخل المجموعة أولًا) — `delete_addon_group`: يُحذف/يُؤرشف كل إضافة
غير مؤرشفة في المجموعة عبر `delete_addon`، ثم تُزال روابط
المنتج/الإضافة الخاصة بالمجموعة، ثم تُؤرشف المجموعة نفسها أو تُحذف
نهائيًا — لكن بلا خيار نقل، فإضافات المجموعة ليس لها مكان آخر تنتقل
إليه.

**استيراد/تصدير CSV وكل مُنتقي يواجه الكاشير يتجاهل الصفوف المؤرشفة
افتراضيًا** — `csv_export.export_menu_csv`، والقائمة الرئيسية لتبويب
المنتجات، و`ProductGrid`، و`AddonDialog` كلها لا ترى سوى الصفوف غير
المؤرشفة إلا إذا كانت الشاشة نفسها في وضع فلتر الأرشيف صريحًا.

**تسجيل العمليات (Audit)**: كل إجراء هنا يُسجَّل عبر
`audit_service.log` تحت رمز إجراء خاص به — `product_archived`/
`product_deleted`/`product_restored`، و`category_archived`/
`category_deleted`/`category_restored`/`category_products_moved`،
و`addon_archived`/`addon_deleted`/`addon_restored`،
و`addon_group_archived`/`addon_group_deleted`/`addon_group_restored` —
كل واحد مع `summary_ar` يُسمّي الصف، وفي حالة محاولة مرفوضة، سجلّ
`permission_denied` بمستوى خطورة `SEVERITY_WARNING`
(`menu_service.py:65-75`).

### تبويب مجموعات الإضافات (`derby/features/menu/addon_groups_panel.py`)

عمودان (الإضافات على اليسار، المجموعات على اليمين حسب RTL).

| الزر | المُعالِج | استدعاء قاعدة البيانات |
|---|---|---|
| "إضافة" (مجموعة) | `_on_add_group` | `addons_repo.create_group` |
| "حفظ" (مجموعة) | `_on_save_group` | `addons_repo.update_group` (الاسم، min_select، max_select — `None` تعني بلا حد) |
| "تعطيل/تفعيل" (مجموعة) | `_on_toggle_group_active` | `addons_repo.set_group_active` |
| "حذف" (مجموعة، بتنسيق خطر) | `_on_delete_group` | `menu_service.delete_addon_group` — انظر [الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy) أعلاه |
| "استعادة" (مجموعة، وضع العناصر المؤرشفة) | `_on_restore_group` | `menu_service.restore_addon_group` |
| "حذف نهائي" (مجموعة، وضع العناصر المؤرشفة، بتنسيق خطر) | `_on_permanent_delete_group` | `menu_service.permanently_delete_archived_addon_group` |
| "إضافة" (إضافة) | `_on_add_addon` | يتحقق من الاسم والسعر عبر `price_parsing.parse_product_price` → `addons_repo.create_addon` |
| "تعطيل/تفعيل" (إضافة) | `_on_toggle_addon_active` | `addons_repo.set_addon_active` |
| "حذف" (إضافة، بتنسيق خطر) | `_on_delete_addon` | `menu_service.delete_addon` |
| "استعادة" (إضافة، وضع العناصر المؤرشفة) | `_on_restore_addon` | `menu_service.restore_addon` |
| "حذف نهائي" (إضافة، وضع العناصر المؤرشفة، بتنسيق خطر) | `_on_permanent_delete_addon` | `menu_service.permanently_delete_archived_addon` |
| زر الوصفة (إضافة) | `_on_edit_addon_recipe` | يفتح `RecipeEditorDialog` (ميزة المخزون، خارج نطاق هذه الوثيقة) |

### حالات الفراغ / الأخطاء

- اسم فئة/منتج مكرر → ملصق خطأ أحمر داخلي (`ar.MENU_CATEGORY_ERROR_NAME_TAKEN` / `ar.MENU_PRODUCT_ERROR_NAME_TAKEN`)، بلا كتابة في قاعدة البيانات.
- نص سعر غير صالح → `ar.MENU_PRODUCT_ERROR_PRICE_INVALID` / `ar.MENU_ADDON_ERROR_PRICE_INVALID`.
- صورة غير صالحة/غير قابلة للقراءة → `ar.MENU_PRODUCT_ERROR_IMAGE_INVALID` (`images.InvalidImageError`).
- قائمة منتجات فاضية بعد الفلترة → `ProductsTable.set_products([])` يعرض جدولًا بصفر صفوف فقط (لم يُعثر على رسالة "لا توجد منتجات" صريحة — انظر "غير مؤكد").
- حذف فئة لا تزال تحتوي منتجات غير مؤرشفة، بدون اختيار استراتيجية بعد
  → `menu_service.CategoryHasProductsError`، يلتقطها `categories_panel.py`
  لفتح `_CategoryDeleteChoiceDialog` (انظر
  [الحذف والأرشفة والاستعادة](#الحذف-والأرشفة-والاستعادة-menu_servicepy)).
- استعادة صف مؤرشف (أو نقل منتجات فئة) إلى اسم مُستخدَم فعلًا لعنصر
  آخر → `menu_service.NameConflictError` → `ar.MENU_RESTORE_NAME_CONFLICT_MESSAGE`،
  مع طلب اسم جديد.
- الحذف النهائي لصف مؤرشف لا يزال له تاريخ (أو — لفئة/مجموعة — لا يزال
  شيء يشير إليها) → `ValueError` عادية من `menu_service` — من المفترض
  أن تعرض الواجهة زر "حذف نهائي" فقط عندما يكون نجاحه مضمونًا.

---

## 3. شاشة الطاولات

**الملف:** `derby/features/tables/tables_screen.py` (`TablesScreen`) —
تبويب 1 "الطاولات" (شبكة)، تبويب 2 "إدارة الطاولات" (خاص بالمالك فقط،
`permissions.manage_tables`).

### الغرض

نظرة عامة على كل طاولة داخل الكافيه (فاضية/مشغولة) بالإضافة إلى كل
طلب تيك أواي مفتوح، مع إجراءات سريعة (فتح، دفع، نقل، إلغاء) دون الحاجة
للدخول إلى شاشة الكاشير الكاملة في الحالات البسيطة.

### عناصر واجهة تبويب الشبكة

| العنصر | ملاحظات |
|---|---|
| صف "طلب تيك أواي جديد" | `QPushButton` + تسمية اختيارية `QLineEdit`؛ يُصدر إشارة `takeaway_requested(label)` (تتم معالجتها بواسطة الـ shell المالك، الذي يوجّهها إلى `PosScreen.start_takeaway_pending`) |
| بطاقات التيك أواي | بطاقة واحدة لكل صف من `orders_repo.list_open_takeaway_orders`؛ تُعرض `ar.TABLES_NO_TAKEAWAY_ORDERS` إن لم توجد |
| بطاقات الطاولات | شبكة بأربعة أعمدة، بطاقة واحدة لكل طاولة نشطة (`tables_repo.list_tables(active_only=True)`) |

### حالات بطاقة الطاولة (`_build_table_card`)

| الحالة | المعروض | أزرار الإجراء |
|---|---|---|
| فاضية (بلا طلب مفتوح) | الاسم + "فاضية" | النقر → يُصدر إشارة `table_selected(table_id)` (تُوجَّه إلى `PosScreen.open_table`، التي تنشئ الصف بشكل مؤجّل فقط) |
| طلب مفتوح بصفر عناصر | الاسم + "طلب فاضي" | "إغلاق" → `_on_close_empty_order` → `orders_service.cancel` (بلا موافقة — لا يوجد ما يُفقَد) |
| طلب مفتوح وله عناصر | الاسم، "مشغولة"، الإجمالي، وقت الفتح، شارة "من يوم سابق" إذا كانت `orders_service.is_from_previous_business_day` | النقر على البطاقة → يُصدر إشارة `order_opened(order_id)`؛ "نقل الطلب" → `_on_move_order` → `MoveOrderDialog` (كلا النوعين مسموح) |

### أزرار بطاقة التيك أواي (`_build_takeaway_card`)

| الزر | المُعالِج | استدعاء قاعدة البيانات |
|---|---|---|
| (البطاقة كاملة، إن كانت فاضية) "إغلاق" | `_on_close_empty_order` | `orders_service.cancel` |
| "فتح" | يُصدر إشارة `order_opened` | تُوجَّه إلى `PosScreen.open_order` |
| "دفع" | `_on_quick_pay` | يفتح `PaymentDialog` مباشرة من شاشة الطاولات؛ عند القبول، `print_invoice` + `reload()` |
| "نقل لطاولة" | `_on_move_to_table` | `MoveOrderDialog(allowed_kinds=("table",))` |
| "إلغاء الطلب" | `_on_cancel_takeaway` | `cancel_order_ui.confirm_and_cancel_order` |

### لوحة إدارة الطاولات (`derby/features/tables/tables_management_panel.py`، خاص بالمالك فقط)

| الزر | المُعالِج | استدعاء قاعدة البيانات | قاعدة العمل |
|---|---|---|---|
| "إضافة" | `_on_add` | `tables_repo.create_table` | الاسم مطلوب |
| "إعادة تسمية" | `_on_rename` | `tables_repo.rename_table` | الاسم مطلوب |
| تحريك لأعلى/لأسفل | `_on_move` | `tables_repo.move_table` | يبدّل `sort_order` |
| "تعطيل/تفعيل" | `_on_toggle_active` | `tables_repo.set_active` | **تعطيل طاولة فيها طلب مفتوح مرفوض**: `ar.TABLES_ERROR_CANNOT_DISABLE_BUSY` إذا لم تكن `orders_repo.get_open_order_for_table` تساوي `None` (`tables_management_panel.py:142-155`) |

### حالات الفراغ / الأخطاء

- لا توجد طاولات نشطة → الشبكة فاضية ببساطة.
- لا توجد طلبات تيك أواي مفتوحة → ملصق `ar.TABLES_NO_TAKEAWAY_ORDERS`.
- هدف نقل الطلب مشغول → `ar.TABLES_MOVE_ERROR_BUSY` (`TableBusyError`/`DeviceBusyError`).
- النقل مرفوض بسبب جلسة بلايستيشن قيد التشغيل → `ar.PS_ERROR_SESSION_RUNNING` (`SessionRunningError`).
- تعطيل طاولة مشغولة → `ar.TABLES_ERROR_CANNOT_DISABLE_BUSY`.

---

## 4. مخططات التدفق

### 4.1 فاتورة جديدة — تيك أواي

```mermaid
flowchart TD
    A["الكاشير يضغط 'تيك أواي' (شاشة الاختيار أو شاشة الطاولات)"] --> B["PosScreen.start_takeaway_pending(label)\npos_screen.py:115"]
    B --> C["حالة معلّقة فقط — لا يوجد صف في قاعدة البيانات بعد"]
    C --> D["الكاشير يضغط على بطاقة منتج"]
    D --> E{"هل له مجموعات إضافات نشطة؟"}
    E -- نعم --> F["AddonDialog.exec_()"]
    F --> G["_materialize_pending_order()\npos_screen.py:127"]
    E -- لا --> G
    G --> H["orders_service.create_takeaway_order\n-> orders_repo.create_order (status='open')"]
    H --> I["orders_service.add_item\n-> orders_repo.create_order_item / create_item_addon\n-> recompute_totals -> update_order_totals"]
    I --> J["CartPanel.reload()"]
    J --> K{"عناصر أخرى؟ / دفع؟"}
    K -- إضافة المزيد --> D
    K -- "دفع" --> L["انظر تدفق الدفع 4.7"]
```

### 4.2 فاتورة جديدة — طاولة داخل الكافيه

```mermaid
flowchart TD
    A["الكاشير يضغط على بطاقة طاولة فاضية"] --> B["TablesScreen.table_selected أو شبكة اختيار PosScreen"]
    B --> C["PosScreen.open_table(table_id)\npos_screen.py:94"]
    C --> D["orders_repo.get_open_order_for_table"]
    D -- "الطلب موجود" --> E["PosScreen.open_order(order_id)\nتحميل السلة الحالية"]
    D -- "لا يوجد طلب" --> F["تعيين حالة معلّقة (_pending_table_id)\nلا يوجد صف في قاعدة البيانات بعد"]
    F --> G["الكاشير يضغط على بطاقة منتج"]
    G --> H["_materialize_pending_order()"]
    H --> I["orders_service.get_or_create_table_order\n-> orders_repo.create_order(table_id, status='open')"]
    I --> J["orders_service.add_item (انظر 4.4)"]
    J --> K{"دفع / إلغاء / رجوع؟"}
    K -- "دفع" --> L["انظر تدفق الدفع 4.7"]
    K -- "إلغاء" --> M["انظر تدفق الإلغاء 4.9"]
```

### 4.3 فاتورة جديدة — جهاز بلايستيشن (الربط من جهة نقطة البيع فقط)

```mermaid
flowchart TD
    A["الكاشير يفتح طلب جهاز بلايستيشن\n(من شاشة ميزة البلايستيشن الخاصة بها)"] --> B["orders_service.get_or_create_device_order\n-> orders_repo.create_order(device_id=..., status='open')"]
    B --> C["PosScreen.open_order(order_id)"]
    C --> D["يتم تعيين order['device_id'] -> عنوان الطلب يعرض اسم الجهاز\npos_screen.py:199-201"]
    D --> E["CartPanel يكتشف device_id\n-> ps_sessions_repo.get_running_session"]
    E -- "جلسة قيد التشغيل" --> F["زر الدفع معطّل، يُعرض سعر مؤقت مباشر\ncart_panel.py:_set_running_session"]
    E -- "لا جلسة قيد التشغيل" --> G["تمت إضافة سطر ps_time مسبقًا كعنصر طلب\n(يمكن أيضًا إضافة أسطر منتجات عادية)"]
    F --> H["تم إيقاف الجلسة في مكان آخر\n(تفاصيل التحصيل/التسعير: انظر وثيقة ميزة البلايستيشن)"]
    H --> I["يتم إنشاء عنصر طلب ps_time -> تعرضه السلة،\nولا يُحذف إلا عبر remove_ps_item بموافقة المالك"]
    G --> J["يصبح الدفع متاحًا: انظر 4.7"]
```
*تفصيل توقيت/تسعير/تدوير جلسات البلايستيشن موثّق في وثيقة نظرة عامة
على ميزة البلايستيشن، وليس هنا — انظر `derby/features/playstation/pricing.py`
وقاعدة تدوير البلايستيشن في `CLAUDE.md`.*

### 4.4 إضافة / حذف / تعديل عنصر في السلة

```mermaid
flowchart TD
    A["النقر على بطاقة منتج"] --> B{"مجموعات إضافات مرتبطة ونشطة؟"}
    B -- نعم --> C["AddonDialog.exec_()\naddon_dialog.py"]
    C -- تم الإلغاء --> Z1["لا شيء"]
    C -- تم القبول --> D["orders_service.add_item"]
    B -- لا --> D
    D --> E{"هل يوجد سطر موجود يمكن دمجه؟\n(نفس المنتج، نفس الإضافات، بلا ملاحظة)"}
    E -- نعم --> F["orders_repo.update_item_qty (qty += 1)"]
    E -- لا --> G["orders_repo.create_order_item\n+ create_item_addon لكل إضافة"]
    F --> H["orders_service.recompute_totals\n-> orders_repo.update_order_totals"]
    G --> H
    H --> I["commit؛ bus.notify()؛ CartPanel.reload()"]

    J["زر +/- في CartPanel"] --> K["CartPanel._on_change_qty"]
    K --> L{"الكمية الجديدة < 1؟"}
    L -- نعم --> M["_on_remove_item -> orders_service.remove_item\n-> orders_repo.delete_order_item"]
    L -- لا --> N["orders_service.change_qty\n-> orders_repo.update_item_qty"]
    M --> H
    N --> H

    O["زر 'ملاحظة'"] --> P["QInputDialog -> orders_service.set_item_note\n-> orders_repo.update_item_note"]

    Q["'حذف' على سطر ps_time"] --> R{"طالب الحذف هو المالك؟"}
    R -- لا --> S["ask_for_owner_pin"]
    S -- تم الإلغاء --> Z2["لا شيء"]
    R -- نعم --> T["orders_service.remove_ps_item\n-> ps_sessions_repo.mark_voided\n-> orders_repo.delete_order_item"]
    S -- "الرقم صحيح" --> T
    T --> H
```

### 4.5 اختيار الإضافات (Add-ons)

```mermaid
flowchart TD
    A["فتح AddonDialog لـ product_id"] --> B["addons_repo.get_product_group_ids"]
    B --> C["لكل مجموعة نشطة: addons_repo.list_addons(active_only=True)\nmax_select==1 -> QRadioButton (QButtonGroup)، وإلا QCheckBox"]
    C --> D["الكاشير يحدد/يختار الإضافات"]
    D --> E["النقر على 'تأكيد' -> _on_confirm"]
    E --> F["addon_selection.validate_and_snapshot_addons\n(الحد الأدنى/الأقصى لكل مجموعة، فحوصات التفعيل)"]
    F -- "AddonSelectionError" --> G["يُعرض ar.ADDON_DIALOG_ERROR_SELECTION داخليًا"]
    F -- "تم بنجاح" --> H["dialog.accept()؛ يُعاد selected_addon_ids() إلى pos_screen"]
    H --> I["orders_service.add_item(..., addon_ids, ...)\n-> يعيد التحقق + يأخذ لقطة للاسم/السعر\n-> orders_repo.create_item_addon لكل إضافة"]
```

### 4.6 نقل فاتورة (move_order_dialog.py)

```mermaid
flowchart TD
    A["النقر على 'نقل الطلب' / 'نقل لطاولة'\n(بطاقة طاولة أو بطاقة تيك أواي في شاشة الطاولات)"] --> B["فتح MoveOrderDialog\nallowed_kinds=('table','device') أو ('table',)"]
    B --> C["قائمة الطاولات الفاضية (باستثناء الحالية)\n+ أجهزة البلايستيشن الفاضية (إن سُمح بذلك)\nعبر orders_repo.get_open_order_for_table/device"]
    C --> D["المستخدم يختار الهدف، ويضغط موافق"]
    D --> E["orders_service.move_order(order_id, target_table_id / target_device_id)"]
    E --> F{"هل لجهاز الطلب الحالي جلسة ps قيد التشغيل؟"}
    F -- نعم --> G["يُرفع SessionRunningError\n-> يُعرض ar.PS_ERROR_SESSION_RUNNING"]
    F -- لا --> H{"هل الطاولة/الجهاز الهدف لديه طلب مفتوح مسبقًا؟"}
    H -- نعم --> I["يُرفع TableBusyError / DeviceBusyError\n-> يُعرض ar.TABLES_MOVE_ERROR_BUSY"]
    H -- لا --> J["orders_repo.set_order_location\n(يُعيّن عمود الهدف، ويُفرغ الآخر -\nلا يدمج أبدًا، ولا يُعيّن كليهما أبدًا)"]
    J --> K["audit_repo.log('order_moved', ...)\ncommit؛ bus.notify()"]
    K --> L["dialog.accept()؛ TablesScreen.reload()"]
```

### 4.7 الدفع (كاش / إنستاباي)

```mermaid
flowchart TD
    A["النقر على 'دفع' (PosScreen أو الدفع السريع في شاشة الطاولات)"] --> B{"الطلب غير موجود أو subtotal<=0؟"}
    B -- نعم --> C["تحذير ar.POS_ERROR_EMPTY_CART_PAY، وتوقف"]
    B -- لا --> D["فتح PaymentDialog مع الطلب"]
    D --> E["الكاشير يكتب اختياريًا مبلغ 'المستلَم'\n-> يُحسب الباقي في الواجهة فقط، ولا يُخزَّن أبدًا"]
    E --> F{"الزر المضغوط"}
    F -- "كاش / إنستاباي" --> G["orders_service.pay(order_id, method, user)"]
    F -- "آجل (credit)" --> H["فتح CreditSaleDialog\n(derby/features/customers — ميزة منفصلة، غير مفصّلة هنا)"]
    G --> I{"هل للجهاز جلسة ps قيد التشغيل؟"}
    I -- نعم --> J["يُرفع SessionRunningError\n-> يُعرض ar.PS_ERROR_SESSION_RUNNING"]
    I -- لا --> K{"settings.require_open_shift=1 ولا يوجد ورديّة مفتوحة؟"}
    K -- نعم --> L["يُرفع ShiftRequiredError (ينتشر دون معالجة\nهنا - انظر غير مؤكد)"]
    K -- لا --> M["orders_repo.next_invoice_no\n+ orders_repo.mark_order_paid (status='paid')\n+ set_shift_id إذا كانت هناك ورديّة مفتوحة\n+ stock_service.apply_sale_deductions\n+ إذا كان كاش: drawer_repo.create_entry(TYPE_SALE_CASH)"]
    M --> N["commit؛ bus.notify()"]
    N --> O["dialog.accept()؛ إعادة paid_order"]
    O --> P["print_invoice(order_id, is_copy=False)\n-> InvoiceDialog على الشاشة (لا طابعة فعلية بعد)"]
    P --> Q["PosScreen._on_back_to_chooser / TablesScreen.reload()"]
```

### 4.8 تطبيق الخصم + بوابة موافقة المالك

```mermaid
flowchart TD
    A["النقر على 'خصم' في CartPanel"] --> B{"هل يوجد طلب حالي؟"}
    B -- لا --> C["رسالة معلومات ar.POS_EMPTY_CART، وتوقف"]
    B -- نعم --> D["فتح DiscountDialog\n(أزرار جاهزة من discount_presets_repo.list_presets)"]
    D --> E["يُعرض حقل رقم PIN للمالك فقط إذا كان المستخدم الطالب ليس المالك"]
    E --> F["النقر على 'تطبيق' -> _on_apply"]
    F --> G["discount_math.compute_discount_piasters\n(ثابت=القرش كما هو؛ نسبة=تقريب نصف لأعلى)"]
    G --> H{"السبب فاضي؟"}
    H -- نعم --> I["DiscountReasonRequiredError\n-> ar.DISCOUNT_ERROR_REASON_REQUIRED"]
    H -- لا --> J{"الخصم أكبر من الإجمالي الفرعي؟"}
    J -- نعم --> K["DiscountExceedsSubtotalError\n-> ar.DISCOUNT_ERROR_EXCEEDS_SUBTOTAL"]
    J -- لا --> L["owner_approval.resolve_approver"]
    L --> M{"المستخدم الطالب هو المالك؟"}
    M -- نعم --> N["approver_id = المستخدم الطالب؛ لا حاجة لرقم PIN"]
    M -- لا --> O["owner_approval.verify_owner_pin(pin)\n(يتحقق أولًا من قفل تسجيل الدخول العام)"]
    O -- "رقم PIN خاطئ" --> P["WrongApprovalPinError -> ar.DISCOUNT_ERROR_WRONG_PIN\n(يسجّل أيضًا محاولة فاشلة عبر آلية القفل)"]
    O -- "مقفل" --> Q["ApprovalLockedOutError -> ar.LOGIN_ERROR_LOCKED"]
    O -- "صحيح" --> N
    N --> R["orders_repo.set_order_discount\n+ recompute_totals؛ commit؛ bus.notify()"]
    R --> S["audit_service.log('discount_applied' / 'discount_preset_used',\nseverity=WARNING)"]
    S --> T["dialog.accept()؛ CartPanel.reload()"]

    U["النقر على 'إزالة الخصم' -> _on_remove"] --> L
    L --> V["orders_repo.clear_order_discount + recompute_totals"]
    V --> W["audit_service.log('discount_removed')"]
```

### 4.9 إلغاء الطلب + بوابة رقم PIN الخاص بالمالك

```mermaid
flowchart TD
    A["النقر على 'إلغاء الطلب'\n(الشريط العلوي في PosScreen / بطاقة تيك أواي في شاشة الطاولات)"] --> B{"الطلب موجود كصف فعلي؟"}
    B -- لا --> C["العودة فقط؛ لا شيء للإلغاء"]
    B -- نعم --> D["confirm_and_cancel_order(cancel_order_ui.py)"]
    D --> E["QMessageBox.question - تأكيد نعم/لا"]
    E -- لا --> F["لا شيء"]
    E -- نعم --> G{"للطلب عناصر والطالب ليس المالك؟"}
    G -- نعم --> H["ask_for_owner_pin (مربع حوار OwnerPinPrompt)"]
    H -- تم الإلغاء --> F
    G -- لا --> I["orders_service.cancel(order_id, user, approving_pin)"]
    H -- "تم إدخال الرقم" --> J["owner_approval.resolve_approver -> verify_owner_pin"]
    J -- "خاطئ/مقفل" --> K["WrongApprovalPinError / ApprovalLockedOutError\n-> ar.DISCOUNT_ERROR_WRONG_PIN / ar.LOGIN_ERROR_LOCKED"]
    J -- "صحيح" --> I
    I --> L["orders_repo.mark_order_cancelled (status='cancelled')\n+ audit_repo.log('order_cancelled')"]
    L --> M["commit؛ bus.notify()"]
    M --> N["PosScreen._on_back_to_chooser / TablesScreen.reload()"]
```
ملاحظة: طلب مفتوح بصفر عناصر (بطاقة طاولة "طلب فاضي" / تيك أواي "طلب
فاضي") يُغلَق عبر **نفس** `orders_service.cancel`، لكن الواجهة تتجاوز
مربع حوار التأكيد ورقم PIN بالكامل لأن `has_items` تكون `false`
(`tables_screen.py:_on_close_empty_order`).

---

## 5. تدفق استيراد/تصدير CSV للمنتجات

**الملفات:** `derby/features/menu/csv_parser.py` (تحليل خام)،
`derby/features/menu/csv_importer.py` (تصنيف + تطبيق على قاعدة
البيانات)، `derby/features/menu/import_dialog.py` (الواجهة + خيط
تنفيذ في الخلفية)، `derby/features/menu/csv_export.py` (التصدير).

### التصدير

تمر `export_menu_csv` على كل فئة (حتى غير النشطة) وكل منتج فيها،
وتكتب `category,name_ar,name_en,price,currency,image_file`
(`csv_parser.REQUIRED_COLUMNS`) كنص UTF-8 مع BOM (Excel على ويندوز
يحتاج BOM للنص العربي) عبر `csv_parser.write_csv_text`.

### قواعد التحقق عند الاستيراد (`csv_importer.classify_row`)

يكون الصف `INVALID` (يُتجاهل بالكامل، ولا يُكتَب أبدًا) إذا:
- `currency` ليست `"EGP"` بالضبط (بدون حساسية لحالة الأحرف) → "عملة غير مدعومة"
- `category` فاضية → "القسم مطلوب"
- `name_ar` فاضي → "الاسم بالعربي مطلوب"
- `price` فشل في `price_parsing.parse_product_price` → "السعر غير صحيح: ..."

وإلا يكون الصف `NEW` أو `EXISTS` (يُطابَق عبر
`categories_repo.get_category_by_name` + `products_repo.find_product_by_name`
على أساس الفئة + name_ar). إذا كان `image_file` موجودًا ولكن الملف
غير موجود تحت `<csv_folder>/images/`، يُعيَّن `missing_image=True` مع
ملاحظة، ولكن الصف يستمر في المعالجة (تُتخطّى الصورة فقط عند التطبيق).

### تدفق الاستيراد

```mermaid
flowchart TD
    A["المالك يضغط 'استيراد CSV'"] --> B["فتح ImportDialog"]
    B --> C["'اختيار ملف' -> QFileDialog\nimages_folder = csv_path.parent / 'images'"]
    C --> D["csv_parser.parse_csv_text\n(يحذف BOM، يتحقق من أعمدة الرأس المطلوبة)"]
    D -- "CsvFormatError" --> E["يُعرض خطأ: الأعمدة الناقصة مذكورة"]
    D -- "تم بنجاح" --> F["csv_importer.classify_rows\n(لكل صف NEW / EXISTS / INVALID، انظر القواعد أعلاه)"]
    F --> G["تُعبَّأ جدول المعاينة\n(الحالة، الفئة، الأسماء، السعر، الصورة، ملاحظة)"]
    G --> H["المالك يختار exists_action: تجاهل (skip) / تحديث (تحديث السعر+الصورة)"]
    H --> I["النقر على 'تأكيد الاستيراد'"]
    I --> J["ImportWorker (QThread، باتصال sqlite3 خاص به)\n-> csv_importer.apply_import"]
    J --> K["بدء معاملة (BEGIN)"]
    K --> L["لكل صف:\nINVALID -> يُحصَى، يُتجاهل\nNEW -> categories_repo.create_category (إن لزم)\n+ images.save_product_image (إن وُجدت الصورة)\n+ products_repo.create_product(needs_price_review=True)\nEXISTS + تجاهل -> يُحصَى، بلا كتابة\nEXISTS + تحديث -> products_repo.set_price_from_import\n(يتم تحديث السعر+الصورة، ويبقى needs_price_review صحيحًا)"]
    L --> M["progress_callback لكل صف -> QProgressBar"]
    M --> N["COMMIT (أو ROLLBACK + إعادة رفع الخطأ عند أي استثناء)"]
    N --> O["إشارة succeeded(counts)\n-> audit_repo.log('menu_csv_import', details=counts)"]
    N -- "استثناء" --> P["إشارة failed(message) -> ملصق الحالة يعرض الخطأ"]
    O --> Q["يبقى مربع الحوار مفتوحًا مع الملخّص؛\nتُعيد MenuScreen تحميل الفئات + المنتجات عند إغلاق مربع الحوار"]
```

إعادة تشغيل نفس ملف CSV مع `exists_action=skip` (الافتراضي) لا يُنتج
أي تأثير على الصفوف المستوردة مسبقًا (عملية متكررة الأثر/idempotent)،
وفقًا لتوثيق الوحدة البرمجية (docstring). المنتجات المستوردة حديثًا
تُعلَّم بـ `needs_price_review=True` بحيث يجب على المالك استخدام "تأكيد
السعر" لاحقًا في جدول المنتجات.

---

## 6. عناصر غير مؤكدة / غير مكتملة

- **لا توجد حالة واجهة صريحة لـ "لا توجد منتجات مطابقة" / "لا توجد
  طاولات فاضية"**: كل من `ProductGrid`/`ProductsTable` وشبكة الاختيار
  تعرضان شبكة/جدولًا فاضيًا ببساطة عندما تكون القائمة الأساسية فاضية؛
  لم يُعثر على رسالة حالة فراغ عربية مخصّصة لهاتين الحالتين بالتحديد
  (بخلاف `ar.POS_EMPTY_CART` و`ar.TABLES_NO_TAKEAWAY_ORDERS`، وهما
  موجودتان فعلًا).
- **`ShiftRequiredError` في `PaymentDialog`**: يمكن لـ
  `orders_service.pay` أن يرفع `ShiftRequiredError` عندما تكون
  `settings.require_open_shift` تساوي "1" ولا توجد ورديّة مفتوحة، لكن
  `PaymentDialog._on_pay` تلتقط فقط `SessionRunningError` — أي أن
  `ShiftRequiredError` هنا غير مُعالَجة بشكل صريح في
  `payment_dialog.py` وستنتشر كاستثناء غير مُعالَج من مسار كود هذا
  مربع الحوار. من غير الواضح ما إذا كانت هناك طبقة أعلى (مُعالِج
  استثناءات على مستوى الـ shell/التطبيق) تلتقط هذا الاستثناء وتُبلغ
  عنه، لأن تلك الطبقة كانت خارج نطاق هذه الوثيقة. يستحق الأمر مراجعة
  `derby/app.py` أو وجود excepthook عام إذا كان هذا الأمر مهمًا.
  **تحديث:** في نطاق هذه الوثيقة المحدود بالقراءة فقط، نؤكد فقط أن
  مربع الحوار نفسه لا يلتقط هذا الاستثناء — أما ما إذا كان مُعالَجًا
  في مكان آخر فهذا غير مؤكد.
- **شبكة اختيار الطاولات داخل `PosScreen`**: `_build_chooser_page` هي
  واجهة ثانوية لاختيار الطاولة تكرّر شبكة شاشة الطاولات؛ لم يُتتبَّع
  بالكامل العلاقة/الأولوية بين التنقّل عبر شاشة الطاولات وبين هذا
  مُنتقي الاختيار الداخلي في شاشة نقطة البيع (الذي يبدو أنه لا يُمكن
  الوصول إليه إلا قبل فتح أي طاولة من شاشة الطاولات) — كلاهما يستدعي
  نفس الدالتين `open_table`/`start_takeaway_pending`، فمن المفترض أن
  يكون السلوك متطابقًا، لكن أيًّا منهما يوجّه إليه الـ shell فعليًا
  بشكل افتراضي لم يتحدَّد من هذه الملفات وحدها.
- **تدفق CreditSaleDialog / آجل**: تُفوِّض `PaymentDialog._on_credit`
  إلى `derby/features/customers/credit_sale_dialog.py`، وهي ميزة
  منفصلة (`derby/features/customers/`) خارج نطاق هذه المهمة بشكل
  صريح — فقط نقطة دخولها وأنها قادرة على تعيين `paid_order` موثّقتان
  هنا.
- **تفاصيل إيقاف جلسة البلايستيشن/التحصيل**: لم تُفصَّل عمدًا وفقًا
  لتعليمات المهمة — فقط الربط من جهة نقطة البيع (`device_id` على
  الطلب، سطر `ps_time`، ملصق السعر المؤقت، وبوابة موافقة المالك على
  حذف سطر `ps_time`) موثّق هنا.
