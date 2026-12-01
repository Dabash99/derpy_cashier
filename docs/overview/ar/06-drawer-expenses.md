# الدرج النقدي والمصروفات

يغطي هذا المستند الخزنة (شاشة/دفتر الدرج النقدي) والمصروفات (الفئات،
القوالب المتكررة، الإيصالات).

الأموال دائماً عدد صحيح من القروش (`CLAUDE.md` §Conventions). كلا
الدفترين **إضافي فقط (append-only)** — التصحيح يكون دائماً صفاً جديداً،
لا تعديلاً/حذفاً لصف سابق (`drawer_repo.py:1-7`, `expenses_repo.py:1-8`).

## المحتويات

- [الدرج النقدي (الخزنة)](#الدرج-النقدي-الخزنة)
- [المصروفات (المصروفات)](#المصروفات-المصروفات)
- [المخططات](#المخططات)
- [غير مؤكد](#غير-مؤكد)

## الدرج النقدي (الخزنة)

### أنواع الحركات

`drawer_repo` (`drawer_repo.py:16-23`) يُعرِّف مجموعة `entry_type`
المقيَّدة لجدول `drawer_entries` الرئيسي:

| النوع | الثابت | الإشارة | يُكتب من |
|---|---|---|---|
| الرصيد الافتتاحي | `TYPE_OPENING` | `+` (قيمة الافتتاح نفسها) | `drawer_service.open_drawer` |
| بيع نقدي | `TYPE_SALE_CASH` | `+total_piasters` | `orders_service.pay()`، فقط عند `payment_method == "cash"` (`orders_service.py:378-385`) — انستاباي لا تمس الدرج أبداً |
| مصروف مدفوع | `TYPE_EXPENSE` | `-amount_piasters` (يُعكس إلى `+amount_piasters` عند الإلغاء) | `expenses_service.create_expense` / `void_expense` / `replace_expense` |
| مشترى مدفوع | `TYPE_PURCHASE` | `-total_cost_piasters` | `stock_service._file_purchase_expense` (مشتريات المخزون المُعلَّمة كمدفوعة) |
| إيداع يدوي | `TYPE_DEPOSIT` | `+amount` | `drawer_service.record_deposit` |
| سحب يدوي | `TYPE_WITHDRAWAL` | `-amount` | `drawer_service.record_withdrawal` |
| رد نقدي | `TYPE_REFUND` | `-amount` | `drawer_service.record_cash_refund` |
| تسوية عدّ | `TYPE_COUNT_ADJUSTMENT` | `counted − expected` (إشارة أيّاً كانت) | `drawer_service.record_count`، فقط إذا كان الفرق غير صفري واختار المستدعي ذلك |

يوجد جدول ثانٍ موازٍ `extra_drawer_entries`
(`drawer_repo.py:136-193`) لأنواع الحركات التي لا يسمح بها قيد CHECK في
`drawer_entries` — حالياً فقط `TYPE_CUSTOMER_PAYMENT_CASH` (دفعة نقدية
مقابل رصيد/دين عميل). يُدمج (UNION) في الرصيد **بحسب الوقت (timestamp)**
وليس بحسب المعرّف (id)، لأن معرّفات الجدولين غير قابلة للمقارنة
(توضيح في `drawer_service.py:28-47`).

### معادلة الرصيد المتوقع ("الحي")

`drawer_service.expected_cash_piasters` (`drawer_service.py:28-47`):

```
opening = most recent LIVE (is_historical = 0) 'opening' entry
if opening is None: return None   # drawer never opened -> caller must prompt for an opening balance
live_total  = SUM(amount_delta_piasters) over drawer_entries
              WHERE is_historical = 0 AND id >= opening.id
extra_total = SUM(amount_delta_piasters) over extra_drawer_entries
              WHERE created_at_utc >= opening.created_at_utc
expected = live_total + extra_total
```

صف `opening` تاريخي/مُعاد تعبيته (من ترحيل المرحلة 9) يُستثنى عمداً من
`get_last_opening_entry` (فقط صفوف `is_historical = 0` تُعتبر مؤهَّلة) —
الترقية من مرحلة سابقة يجب ألا تجعل الكافيه يزعم فجأة أن كل مبيعاته
النقدية طوال عمره "موجودة في الدرج الآن" (تعليق في `drawer_repo.py:50-56`).

### العدّ الفعلي والفرق بين "المتوقع والمعدود"

`drawer_service.record_count` (`drawer_service.py:123-155`):

1. يتطلب درجاً مفتوحاً مسبقاً (يجب أن لا تكون
   `expected_cash_piasters` بقيمة `None`، وإلا تُرفَع
   `OpeningBalanceRequiredError`).
2. يخزّن صف `drawer_counts`: `expected_piasters`، `counted_piasters`،
   `difference_piasters = counted − expected` (يُحسب في
   `drawer_repo.create_count`, `drawer_repo.py:91-109`)، وكائن JSON
   اختياري لعدّ الفئات النقدية (الفكّة).
3. إذا كانت `record_adjustment` صحيحة (الافتراضي، والمسار الوحيد الذي
   تستخدمه الواجهة) **و** الفرق غير صفري، يُدرَج قيد
   `TYPE_COUNT_ADJUSTMENT` بذلك الفرق تماماً — "العدّ نفسه لا يعدّل/يحذف
   أي شيء أبداً... كل تصحيح هنا صف جديد" (توضيح في
   `drawer_service.py:1-11`). هكذا يُحافَظ على مطابقة الرصيد المتوقع
   الجاري للواقع الفعلي مستقبلاً دون إعادة كتابة الدفتر أبداً.
4. `DrawerCountDialog` (`drawer_dialogs.py:110-180`) يعرض النتيجة كـ
   "فائض" (الفرق > 0)، "عجز" (الفرق < 0)، أو تطابق تام.

### شاشة الدرج (`DrawerScreen`) — الأزرار والتخطيط

`derby/features/inventory/drawer_screen.py:53` (`DrawerScreen`):

- **"فتح الدرج" (Open drawer)** ← `OpenDrawerDialog`
  (`drawer_dialogs.py:18-50`): حقل مبلغ واحد (`≥ 0`) ←
  `drawer_service.open_drawer`.
- **"إيداع" (Deposit)** ← `DepositDialog`، وهو `_CashMovementDialog`
  (`drawer_dialogs.py:53-107`) بمبلغ (`> 0`) + ملاحظة *مطلوبة* ←
  `drawer_service.record_deposit`.
- **"سحب" (Withdrawal)** ← `WithdrawalDialog`، نفس الشكل ←
  `drawer_service.record_withdrawal`.
- **"جرد الدرج" (Count drawer)** ← `DrawerCountDialog`: يعرض النقدية
  المتوقعة، وتفصيلاً حسب فئات الأوراق النقدية (فئات 200/100/50/20/10/5/1
  جنيه، `DENOMINATIONS_EGP`) يُجمَع تلقائياً في حقل الإجمالي المعدود (أو
  يمكن كتابته مباشرة)، ثم `drawer_service.record_count`. أزرار
  الإيداع/السحب/العدّ معطَّلة حتى يكون للدرج رصيد افتتاحي
  (`reload`, `drawer_screen.py:185-199`).
- **جدول الدفتر**: كل صف من `drawer_entries`، الأحدث أولاً، مع وقت محلي
  (بتوقيت القاهرة)، وتسمية عربية لنوع الحركة
  (`_ENTRY_TYPE_LABELS`, `drawer_screen.py:41-50`)، المبلغ، المستخدم،
  الملاحظة.
- **جدول سجل العدّ**: قابل للتصفية حسب المستخدم، أعمدة الوقت/المستخدم/
  المتوقع/المعدود.
- **لوحة التصدير**: CSV/XLSX لكلا الدفتر وسجل العدّ
  (`export_drawer_csv`/`export_drawer_xlsx`).
- قسم **"مراجعة البضاعة" (Goods review)** — يظهر فقط إذا كانت
  `permissions.view_goods_review(user["role"])` صحيحة (للمالك فقط؛
  `_is_owner`, `drawer_screen.py:58`): قيمة المخزون
  (`stock_service.stock_value_piasters`)، عدد عناصر انخفاض المخزون
  (`stock_items_repo.list_low_stock`)، عدد عناصر المخزون السالب، إجمالي
  المستحق للموردين غير المدفوعين (`Σ total_cost_piasters` على المشتريات
  غير المدفوعة)، وملخّص:
  `total = expected_cash + stock_value − unpaid_suppliers_total`
  (`_reload_goods_review`, `drawer_screen.py:227-242`) — رقم تقريبي
  لـ "ما تساويه المنشأة الآن نقداً + بضاعة − ديون"، منفصل عن تعريف
  الربح في ميزة التقارير.

## المصروفات (المصروفات)

### الفئات

`expense_categories_repo` + `ExpenseCategoriesPanel`
(`expense_categories_panel.py:28`)، تبويب خاص بالمالك فقط داخل شاشة
المصروفات: إضافة، إعادة تسمية، إعادة ترتيب (`move_category`، يُبدِّل
`sort_order` مع عنصر مجاور)، وتعطيل/إعادة تفعيل. **تعطيل فئة لا تزال
مستخدَمة مسموح عمداً** — فقط يخفيها من الإدخالات الجديدة؛ المصروفات
السابقة تظل تشير إليها وتُعرَض بشكل عادي
(توضيح في `expense_categories_repo.py:1-6`).

فئتان يُشار إليهما من الكود بالاسم بدل معرّف ثابت:
`"مشتريات"` (مشتريات المخزون، `stock_service.SUPPLIES_EXPENSE_CATEGORY_NAME`،
تُنشأ تلقائياً إن كانت غائبة) و `"أدوات شغل"` (الاختيار الافتراضي في
`ConvertToExpenseDialog`, `supply_dialogs.py:16`، يُستخدم فقط إن كانت
موجودة — بلا إنشاء تلقائي).

### إنشاء / تعديل مصروف

`ExpenseDialog` (`expense_dialog.py:38`)، نمطان يشتركان في نفس النموذج —
إضافة (بلا مصروف موجود) أو إلغاء+استبدال (مصروف موجود يُمرَّر):

الحقول: الفئة (قائمة منسدلة، الفئات النشطة، زائداً الفئة الحالية إن
أُلغي تفعيلها منذ ذلك)، المبلغ (يُحلَّل عبر
`derby/features/menu/price_parsing.parse_product_price`)، التاريخ (حقل
نصي بصيغة ISO)، الوصف، وفي نمط الاستبدال فقط — سبب إلغاء *مطلوب*.
الإيصال: أزرار "اختيار" (منتقي ملفات مُصفَّى على
`*.png *.jpg *.jpeg *.bmp`) / "إزالة".

التحقق (`expenses_service.create_expense`, `expenses_service.py:50-87`):
- يجب أن تكون `amount_piasters` أكبر من `0` ← وإلا `InvalidAmountError`.
- `expense_date` لا يمكن أن يكون بعد تاريخ *العمل* الحالي
  (`today_business_date`، باستخدام نفس قاعدة `business_date()` +
  `business_close_time` المستخدمة في الطلبات/المخزون) ← وإلا
  `FutureDateError`.
- إيصال مختار غير قابل للقراءة كصورة ← `InvalidReceiptImageError`
  (تُرفَع من `receipts.save_receipt_image`).

عند النجاح: يُدرَج صف `expenses`، ثم قيد في `drawer_repo` من نوع
`TYPE_EXPENSE` بقيمة `-amount_piasters` — **إلا** المصروف المسجَّل
تلقائياً من مشترى مخزون مدفوع، والذي يتجاوز `create_expense` تماماً
ويسجّل قيد درجه الخاص في `stock_service._file_purchase_expense`، لذا
لا تُحسَب المشتريات مرتين عبر هذا المسار
(توضيح في `expenses_service.py:71-78`).

"التعديل" ليس أبداً عملية UPDATE: **إلغاء+استبدال**
(`expenses_service.replace_expense`, `expenses_service.py:113-159`)
يُلغي الصف القديم (السبب مطلوب) ويُدرِج صفاً جديداً مرتبطاً عبر
`replaced_by_id`، بشكل ذرّي — ينتج عنه قيدان في الدرج:
`-new_amount` للاستبدال و `+old_amount` (عكس) للصف الأصلي المُلغى.
**إلغاء فقط** (`void_expense`, `expenses_service.py:90-110`) فقط يعكس
قيد الدرج الأصلي بـ `+amount_piasters` ويضع علامة الإلغاء، بلا استبدال.

### المصروفات المتكررة — حساب "المستحق"

القوالب (جدول `recurring_expenses`, `recurring_expenses_repo.py`):
الفئة، الاسم، المبلغ، `day_of_month`، علامة التفعيل،
`last_generated_month` (نص بصيغة `"YYYY-MM"` يُسجِّل آخر شهر تم فيه
تأكيد هذا القالب أو تجاهله صريحاً).

`expenses_service.due_templates_for_month` (`expenses_service.py:172-183`):

```
for each ACTIVE template:
    if template.last_generated_month == this "YYYY-MM": skip (already handled this month)
    due_day = min(template.day_of_month, last_day_of_this_month)   # clamps e.g. 31 in Feb to 28/29
    if today.day >= due_day: it is due
```

`RecurringManagementPanel` (`recurring_management_panel.py:34`، تبويب
خاص بالمالك فقط): إضافة/تعديل اسم القالب، الفئة، المبلغ، يوم الشهر؛
تبديل التفعيل. **هذه اللوحة لا تُنشئ مصروفاً فعلياً أبداً** — فقط حوار
"المستحق هذا الشهر" يفعل ذلك
(توضيح في `recurring_management_panel.py:1-4`).

`RecurringDueDialog` (`recurring_due_dialog.py:22`): يظهر تلقائياً عند
فتح `ExpensesScreen` إذا كان هناك شيء مستحق
(`check_recurring_due`, `expenses_screen.py:212-217`، ويمكن إعادة فتحه
يدوياً أيضاً عبر زر "مستحقات" مع `force=True`). صف واحد لكل قالب
مستحق، المبلغ مُعبَّأ مسبقاً لكن قابل للتعديل (الفواتير تتفاوت):
- **"تأكيد" (confirm)** ← `expenses_service.confirm_recurring`
  (`expenses_service.py:186-197`): يُنشئ مصروفاً حقيقياً (بنفس التحقق
  المستخدم في `create_expense`) مرتبطاً عبر `recurring_id`، ثم يُحدِّث
  `last_generated_month` لهذا القالب إلى هذا الشهر.
- **"تجاهل" (skip)** ← `expenses_service.skip_recurring`
  (`expenses_service.py:200-203`): يُحدِّث `last_generated_month` إلى
  هذا الشهر بدون إنشاء مصروف، ويسجّل `recurring_skipped`.

التأكيد/التجاهل لا يطلبان مرة أخرى لنفس القالب في نفس الشهر.

### الإيصالات — التخزين والصيغة

`derby/features/expenses/receipts.py`، بنفس نهج صور منتجات القائمة
(`derby/features/menu/images.py`)، بمجلد/حجم مختلفين:

- المجلد: `app_data_dir()/receipts` (أي `%APPDATA%\Derby\receipts`، عبر
  `derby/core/utils/paths.py`)، بمجلد فرعي `thumbs/`
  (`receipts_dir`/`thumbs_dir`, `receipts.py:28-37`). هذا أحد المجلدين
  على القرص (مع `images`) التي يجب أن تشملهما النسخ الاحتياطية بحسب
  `CLAUDE.md` §Backups.
- `save_receipt_image(source_path)` (`receipts.py:49-67`): يُحمِّل
  الملف كـ `QImage`؛ يرفع `InvalidImageError` إذا لم يكن قابلاً
  للقراءة. يولّد **اسم ملف عشوائي جديد** (`uuid4().hex + ".jpg"`) — اسم
  الملف الأصلي لا يُوثَق/يُحفَظ أبداً. يحفظ نسختين JPG بجودة 85
  (`JPEG_QUALITY = 85`): نسخة كاملة مصغَّرة (بحسب أطول بعد فقط) إلى حد
  أقصى 1600 بكسل (`FULL_IMAGE_MAX_DIMENSION`)، وصورة مصغَّرة (thumbnail)
  إلى حد أقصى 160 بكسل (`THUMBNAIL_MAX_DIMENSION`).
- `load_thumbnail_pixmap`/`load_full_pixmap` يقرآن من تلك المجلدات؛
  الصور المصغَّرة تُخزَّن مؤقتاً في الذاكرة (`_thumbnail_cache`، بحد
  أقصى 64 عنصراً، `receipts.py:20-21,84-86`).
- `ReceiptViewerDialog` (`receipt_viewer_dialog.py:12`) يعرض الصورة
  بالحجم الكامل (وليس المصغَّرة) لصف المصروف المحدَّد حالياً، يُفتح عبر
  زر "عرض الإيصال" في `ExpensesScreen`.

### شاشة المصروفات — الإجماليات والفلاتر

`ExpensesScreen` (`expenses_screen.py:49`): فلتر الشهر (حقل نصي،
`YYYY-MM`) + قائمة فلتر الفئة؛ أعمدة الجدول التاريخ/الفئة/الوصف/المبلغ/
وجود إيصال/الحالة (نشط أو مُلغى). الأزرار: إضافة، إلغاء/استبدال (يعمل
على الصف المحدَّد، فقط إذا كان نشطاً)، عرض الإيصال، وزر "مستحقات" لإعادة
فتح حوار المستحقات المتكررة عند الطلب. يجمع ملصق الإجماليات
`amount_piasters` على المصروفات **النشطة فقط** في الشهر المُصفَّى
(`_update_totals`, `expenses_screen.py:180-183`) — الصفوف المُلغاة
تُستثنى من الإجمالي لكنها تظل مُدرَجة مع وسم للحالة. لوحة التصدير تُصدِّر
بالضبط الصفوف المعروضة حالياً (`self._rows_by_table_row`).

## المخططات

### تسجيل حركة نقدية / مصروف

```mermaid
flowchart TD
    subgraph Drawer movements
        A1[Open drawer] --> D1[drawer_service.open_drawer\nTYPE_OPENING, +amount]
        A2[Deposit] --> D2[drawer_service.record_deposit\nTYPE_DEPOSIT, +amount, note required]
        A3[Withdrawal] --> D3[drawer_service.record_withdrawal\nTYPE_WITHDRAWAL, -amount, note required]
        A4[Cash sale at checkout] --> D4[orders_service.pay\nTYPE_SALE_CASH, +total, cash only]
        A5[Cash refund] --> D5[drawer_service.record_cash_refund\nTYPE_REFUND, -amount, note required]
        A6[Drawer count] --> D6{difference != 0?}
        D6 -->|yes, adjustment opted in| D7[TYPE_COUNT_ADJUSTMENT, +/- difference]
        D6 -->|no| D8[drawer_counts row only, no ledger entry]
    end
    subgraph Expense flow
        B1[Add expense] --> E1[expenses_service.create_expense]
        E1 --> E2[expenses row inserted, status=active]
        E2 --> E3[drawer_repo TYPE_EXPENSE, -amount]
        B2[Void expense] --> E4[expenses_repo.void_expense\n+ drawer_repo TYPE_EXPENSE, +old_amount reversal]
        B3[Void + Replace] --> E5[create new expense row + TYPE_EXPENSE -new_amount\nvoid old row + TYPE_EXPENSE +old_amount]
    end
    D1 & D2 & D3 & D4 & D5 & D7 & E3 & E4 & E5 --> F[(drawer_entries ledger,\nappend-only)]
```

### دورة الاستحقاق/الدفع للمصروفات المتكررة

```mermaid
flowchart TD
    A[ExpensesScreen opened, or مستحقات button] --> B[expenses_service.due_templates_for_month]
    B --> C{Any template due?\nactive AND last_generated_month != this month\nAND today.day >= clamped day_of_month}
    C -->|none due and not forced| Z[No dialog]
    C -->|due, or forced| D[RecurringDueDialog: one row per due template]
    D --> E{Owner action per row}
    E -->|تأكيد confirm, amount editable| F[expenses_service.confirm_recurring]
    F --> F1[create_expense linked via recurring_id]
    F --> F2[set_last_generated_month = this month]
    E -->|تجاهل skip| G[expenses_service.skip_recurring]
    G --> G1[set_last_generated_month = this month, no expense created]
    F2 & G1 --> H[Template will not be offered again until next month's due day]
```

## غير مؤكد

- قائمة الأعمدة/قيود CHECK الدقيقة لـ `drawer_entries`،
  `drawer_counts`، و `extra_drawer_entries` استُنتجت من كود المستودعات
  (repositories)، وليس من قراءة مباشرة لـ
  `derby/core/db/migrations.py`.
- `derby/features/shifts/shift_service.py` يقرأ أيضاً
  `drawer_service.expected_cash_piasters` لتعبئة تقارير الشِفتات
  (`shift_service.py:74,110,138`) — آليات فتح/إغلاق رصيد الشِفت نفسها لم
  تُقرأ في هذا التمرير، فقط مواضع الاستدعاء.
- `derby/features/customers/` (رصيد العميل) يكتب إلى
  `extra_drawer_entries` عبر `TYPE_CUSTOMER_PAYMENT_CASH`، وُجد فقط
  بالبحث (grep)؛ منطق `customer_service.py` الخاص بموعد/كيفية حدوث ذلك
  لم يُقرأ.
- صيغة الإدخال المقبولة بالضبط لـ
  `derby/features/menu/price_parsing.parse_product_price` (المستخدمة في
  حقول تكلفة المصروفات/المتكررة/المستلزمات) لم تُفتح.
- **مؤكَّد كخلل (أرقام نقدية خاطئة)**: `drawer_service.record_cash_refund`
  له **صفر مُستدعين في أي مكان** ضمن `derby/` (فحص grep شامل للمستودع).
  وعلى وجه التحديد، `orders_service.void()` على طلب **نقدي** مدفوع
  يعكس المخزون و(عند الانطباق) دفتر الائتمان، لكنه لا يستدعي أبدًا
  `record_cash_refund` أو ما يعادلها — فيبقى قيد `TYPE_SALE_CASH`
  الأصلي في الدرج دون أي مقابل يعكسه، فيُضخِّم إجمالي "النقد المتوقَّع"
  للدرج/الشيفت بقيمة الطلب المُلغى. انظر `16-review-notes.md`.
