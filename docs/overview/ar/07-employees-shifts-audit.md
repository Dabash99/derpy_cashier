# الموظفون والورديات وسجل العمليات

تتناول هذه الوثيقة ثلاث ميزات مرتبطة ببعضها تحت `derby/features/employees/`
و`derby/features/shifts/` و`derby/features/audit/`: سجلات الموظفين
والرواتب، وفتح/إغلاق/تسليم الوردية (الكاشير)، وسجل العمليات الذي لا يُحذف
منه أو يُعدَّل فيه (append-only) والذي تكتب إليه ميزات أخرى كثيرة أيضًا (لا
هاتان الميزتان فقط).

## جدول المحتويات

1. [الموظفون](#1-الموظفون)
2. [الورديات](#2-الورديات)
3. [سجل العمليات](#3-سجل-العمليات)
4. [غير مؤكد](#4-غير-مؤكد)

## 1. الموظفون

### 1.1 نموذج البيانات

حقول جدول `employees` (انظر `derby/core/db/employees_repo.py`): `id`،
`name`، `phone`، `job_title`، `pay_type` (القيمة `"monthly"` أو
`"daily"`، والثابتان `PAY_TYPE_MONTHLY`/`PAY_TYPE_DAILY`)،
`base_amount_piasters`، `is_active`، `linked_user_id` (مفتاح خارجي اختياري
إلى `users`، بحيث يمكن ربط حساب تسجيل دخول بسجل موظف لتمكين تسجيل الحضور
الذاتي — انظر `derby/features/employees/attendance_panel.py:_linked_employee`)،
`created_at_utc`.

شاشة `employees_panel.py:EmployeesPanel` (شاشة خاصة بالمالك فقط، تبويب
"الموظفون") هي شاشة من نمط قائمة واحدة مع نموذج، على نفس نسق
`users_management.py`:

- **القائمة** (`QListWidget`): كل الموظفين (النشطون وغير النشطين)، ويظهر
  كل سطر بالشكل `name — job_title — status`.
- **الحقول**: الاسم، الهاتف، الوظيفة، نوع الأجر (قائمة منسدلة)، المبلغ
  الأساسي (مربع أرقام بالجنيه، يُحوَّل عبر
  `derby/core/utils/money.py:egp_to_piasters`)، المستخدم المرتبط (قائمة
  منسدلة بحسابات تسجيل الدخول النشطة، أو "بدون").
- **الأزرار**:
  - "إضافة" → `_on_add` → `employee_service.create_employee`.
  - "حفظ" → `_on_save` → `employee_service.update_employee`
    (يُفعَّل فقط عند تحديد سطر).
  - "تعطيل"/"تفعيل" (يتبدّل التسمية حسب الحالة) → `_on_toggle_active`
    → `employee_service.set_active`.

### 1.2 خدمة الموظفين (`derby/features/employees/employee_service.py`)

- `create_employee` — تتحقق أن الاسم غير فارغ (وإلا ترفع
  `NameRequiredError`، في `derby/features/employees/exceptions.py`)،
  وتُدرج الصف عبر `employees_repo.create_employee`، وتسجّل في السجل
  `employee_created`.
- `update_employee` — نفس التحقق من الاسم، تقرأ الصف أولًا (`before`)
  لأجل مقارنة السجل، ثم تحدّث، وتسجّل `employee_updated` مع قيم
  `before`/`after` للاسم و`base_amount_piasters`.
- `set_active` — تبدّل `is_active`، وتسجّل `employee_deactivated` (درجة
  الخطورة `WARNING`) عند التعطيل، أو `employee_updated` (درجة الخطورة
  `INFO`) عند إعادة التفعيل.

لا يوجد حذف — يتم تعطيل الموظفين فقط، بما يتوافق مع نهج "لا حذف فعلي،
فقط إضافة" (append-only / no-destructive-edit) المعمول به في بقية التطبيق.

### 1.3 الحضور والانصراف (`derby/features/employees/attendance_panel.py` /
`attendance_service.py`)

جدول `attendance` (`derby/core/db/attendance_repo.py`): `id`،
`employee_id`، `business_date`، `clock_in_utc`، `clock_out_utc`،
`corrected_by`، `correction_reason`، `created_at_utc`.

شاشة `AttendancePanel` (تبويب "الحضور والانصراف"، تظهر لكل الأدوار):

- إذا كان المستخدم الذي سجّل الدخول مرتبطًا بسجل موظف
  (`linked_user_id == user["id"]`)، يُستخدم ذلك الموظف تلقائيًا وتُعطَّل
  قائمة اختيار الموظف — "الكاشير يسجّل حضوره/انصرافه بنفسه (تم التحقق من
  الرقم السري أثناء تسجيل الدخول — بلا تأكيد إضافي)" (حسب توثيق الملف).
- إذا كان للمستخدم صلاحية `permissions.manage_attendance_corrections`
  (المالك)، تُفعَّل قائمة اختيار الموظف ليتمكن من عرض/تصحيح حضور **أي**
  موظف.
- **الأزرار**:
  - "حضور" → `_on_clock_in` → `attendance_service.clock_in`. تُرفع
    `AlreadyClockedInError` إن كان هناك صف مفتوح لذلك الموظف مسبقًا.
  - "انصراف" → `_on_clock_out` → `attendance_service.clock_out`. تُرفع
    `NotClockedInError` إن لم يوجد صف مفتوح.
  - النقر المزدوج على سطر في جدول حضور الشهر (للمالك فقط) →
    `_on_row_double_clicked` → يطلب سبب التصحيح عبر `QInputDialog`، ثم
    يستدعي `attendance_service.correct`. السبب إلزامي (وإلا تُرفع
    `CorrectionReasonRequiredError`).
- تعرض الشاشة سجلات هذا الشهر (`list_for_employee`) وإجمالي الساعات
  (`hours_for_period`، وهو مجموع `clock_out_utc - clock_in_utc`، أو
  "الآن" إذا كان لا يزال في وضع الحضور، بالساعات مقرّبة لرقمين عشريين).

تسجّل `attendance_service.correct` قيم `before`/`after` لوقتي الحضور
والانصراف بالإضافة إلى السبب في حقل `details` بسجل العمليات، وتستخدم
درجة الخطورة `WARNING` لأن التصحيح تعديل يدوي لسجل وقت
(`attendance_corrected`).

### 1.4 الرواتب (`derby/features/employees/payroll_panel.py` /
`payroll_service.py`)

الجداول (`derby/core/db/payroll_repo.py`): `payroll_lines` (قيود فردية
من نوع سلفة/استقطاع/حافز: `employee_id`، `kind`، `amount_piasters`،
`line_date`، `note`، `created_by`، `applied_in_payment_id`) و
`payroll_payments` (سطر واحد عند كل "تسجيل الدفع": `employee_id`،
`year_month`، `base_piasters`، `bonuses_piasters`، `advances_piasters`،
`deductions_piasters`، `net_piasters`، `payment_method`، `expense_id`،
`created_by`).

**كيف يُحسَب الراتب** — `payroll_service.build_sheet_line`
(`derby/features/employees/payroll_service.py:65`):

- الموظفون الشهريون (`pay_type == "monthly"`): `base_piasters =
  employee["base_amount_piasters"]` كما هي.
- الموظفون باليومية (`pay_type == "daily"`): تُقسَم ساعات العمل خلال
  الشهر (من `attendance_service.hours_for_period`) على **يوم عمل معياري
  ثابت مدته 8 ساعات** (`worked_days = worked_hours / 8.0` — يصف تعليق
  الكود هذا بأنه "الافتراض المنطقي الوحيد في غياب مدة وردية قابلة
  للتهيئة")، ثم `base_piasters = round(worked_days *
  base_amount_piasters)`.
- أي صفوف `payroll_lines` **غير مطبّقة** حتى آخر يوم في الشهر
  (`list_unapplied_lines`) تُجمَع في `bonuses_piasters`،
  `advances_piasters`، `deductions_piasters`.
- `net_piasters` (خاصية `@property` في `PayrollSheetLine`) =
  `base + bonuses - advances - deductions`.

تبني `build_month_sheet` سطر `PayrollSheetLine` واحدًا لكل موظف نشط عن
شهر/سنة معيّنة — وهذا ما يملأ جدول كشف الرواتب في `PayrollPanel`.

**أزرار شاشة `PayrollPanel`** (`derby/features/employees/payroll_panel.py`):

- "سلفة" / "استقطاع" / "حافز" → `_add_line` →
  `payroll_service.add_advance` / `add_deduction` / `add_bonus`، وكل
  منها غلاف رقيق حول `_add_line` يُدرج صفًا في `payroll_lines` ويسجّل
  `payroll_advance` / `payroll_deduction` / `payroll_bonus` على
  التوالي. يجب أن يكون المبلغ موجبًا (وإلا تُرفع `ValueError` عادية، لا
  من فئة فرعية من `EmployeeError` — وهذا الاستدعاء لا يُمسَك في أي مكان
  داخل الشاشة، فقد يظهر حاليًا كاستثناء غير معالج؛ انظر "غير مؤكد").
- "تسجيل الدفع" (على سطر الكشف المحدد حاليًا) → `_on_record_payment` →
  `payroll_service.record_payment`.
- أزرار التصدير (`ExportPanel`، CSV/XLSX) تُصدِّر الكشف المعروض حاليًا
  (`_sections`).

**`record_payment`** (`derby/features/employees/payroll_service.py:101`) —
تُعيد استخدام خط أنابيب المصروفات الموجود عمدًا بدل ابتكار محاسبة رواتب
منفصلة:
1. تحدّد فئة المصروف `"مرتبات"` (أُنشئت بالترحيل 0014؛ تُرفع
   `RuntimeError` إن لم تكن موجودة).
2. تقيّد تاريخ المصروف بـ `min(month_end, today_business_date)` بحيث لا
   يُرفض دفع راتب قبل يوم أو يومين باعتباره "مصروف مستقبلي".
3. تستدعي `expenses_service.create_expense` بقيمة `net_piasters` — وهذا
   ما يُظهر تكلفة الرواتب في التقارير/الربح، كما في أي مصروف آخر، وهو
   يُنشئ دائمًا قيدًا في درج النقدية.
4. إذا كانت `payment_method != "cash"` (أي إنستاباي)، يُضاف قيد درج
   إضافي من نوع `TYPE_EXPENSE` **لعكس** التدفق النقدي الوهمي الذي أنشأته
   الخطوة 3 بدون شرط — وهو تصحيح بالإضافة فقط، لا تعديل.
5. تُدرج صف `payroll_payments` وتعلّم كل سطر حافز/سلفة/استقطاع استُخدم
   في هذا الكشف كمُطبَّق (`mark_lines_applied`) حتى لا يُحسَب مرتين في
   كشف شهر لاحق.
6. تسجّل `payroll_paid` مع التفصيل الكامل بالإضافة إلى `expense_id`.

## 2. الورديات

### 2.1 ماذا تمثّل الوردية

تمثّل الوردية (جدول `shifts`، `derby/core/db/shifts_repo.py`) فترة عمل
**كاشير واحد** على **درج الكاشير الفعلي الوحيد** في المقهى — لا تكون أكثر
من وردية واحدة مفتوحة في أي وقت، عبر كلا الدورين (يُذكر هذا صراحة في
توثيق الملف لكل من `shift_service.py` و`shifts_repo.py`). الحقول: `id`،
`user_id`، `business_date`، `opened_at_utc`، `opening_cash_piasters`،
`closed_at_utc`، `counted_cash_piasters`، `expected_cash_piasters`،
`difference_piasters`، `notes`، `handed_over_to_user_id`، `status`
(`"open"`/`"closed"`).

يُحسَب تقرير الوردية من النافذة الزمنية الفعلية
`[opened_at_utc, closed_at_utc or now]` بإعادة استعلام الطلبات/قيود الدرج
ضمن ذلك المدى (`shift_service.build_shift_report`) — لا من عمود
`shift_id` مُثبَّت على كل صف، لأن "ليست كل مسارات الكتابة تُمرِّر
shift_id" (حسب توثيق الملف).

### 2.2 فتح وردية — `shift_service.open_shift`

- تُرفض العملية إذا كانت هناك وردية مفتوحة مسبقًا
  (`ShiftAlreadyOpenError`).
- تشارك درج النقدية: إذا كان الدرج مفتوحًا مسبقًا
  (`drawer_service.has_open_drawer`)، يُؤخذ رصيد افتتاح الوردية من
  الرصيد المتوقع للدرج نفسه، لا من الرقم الذي كتبه الكاشير؛ وإلا يُفتَح
  درج جديد بالمبلغ المُدخَل.
- تُدرج صف `shifts`، وتسجّل `shift_opened` مع `opening_cash_piasters`،
  وتستدعي `bus.notify()` (إشارة تحديث فوري للشاشات المفتوحة الأخرى).

### 2.3 إغلاق وردية — `shift_service.close_shift`

- تُرفض العملية إذا لم تكن الوردية `"open"` (`NoOpenShiftError`).
- تسجّل العدّ الفعلي للنقدية (`drawer_service.record_count`)، وتحسب
  `expected_cash_piasters` من الدرج، وتحدّث صف `shifts`
  (`difference = counted - expected`)، ثم تعيد بناء التقرير.
- تسجّل `shift_closed` مع القيم المتوقعة/المعدودة/الفرق وعدد
  الطلبات/الإلغاءات؛ درجة الخطورة `WARNING` إن كان هناك فرق نقدي غير صفري،
  وإلا `INFO`.

### 2.4 التسليم — `shift_service.handover_shift`

تُغلق الوردية الحالية وتفتح فورًا وردية جديدة لـ `next_user`، باستخدام
**العدّ النقدي نفسه** كعدّ إغلاق وكرصيد افتتاح للوردية الجديدة (لا تنتقل
نقدية فعليًا بين الاستدعاءين). تسجّل قيدًا إضافيًا `shift_handover` (إلى
جانب `shift_closed` الذي كتبه استدعاء `close_shift` الداخلي) يسجّل
`from_user_id` و`to_user_id` ورقم تعريف الوردية الجديدة.

### 2.5 شاشة `ShiftPanel` (`derby/features/shifts/shift_panel.py`) — تبويب "الوردية"

تظهر لكل الأدوار. الحقول: رصيد الافتتاح (يظهر فقط عند عدم وجود وردية
مفتوحة)، النقدية المعدودة + الملاحظات + قائمة "التسليم إلى" (تظهر بعد
فتح وردية). الأزرار:
- "فتح وردية" → `_on_open` → `shift_service.open_shift`.
- "إغلاق وردية" → `_on_close` → `shift_service.close_shift`؛ عند النجاح
  تعرض ملخص الوردية المغلقة النصي (`report_summary_text`) حتى بعد زوال
  الوردية.
- "تسليم وردية" → `_on_handover` → `shift_service.handover_shift`.

يسرد `report_summary_text`: مبيعات النقدي/إنستاباي/الآجل وعدد الفواتير،
إجمالي عدد الفواتير، عدد الفواتير الملغاة، إجمالي الخصومات، مصروفات
النقدي، النقدية المتوقعة، و(بعد الإغلاق) النقدية المعدودة والفرق.

### 2.6 سجل الورديات — `ShiftsHistoryPanel`
(`derby/features/shifts/shifts_history_panel.py`) — تبويب "سجل الورديات"،
للمالك فقط (مقيّد بصلاحية `permissions.manage_shifts_all` في
`shifts_employees_screen.py`). جدول للقراءة فقط لكل الورديات (المفتوحة
والمغلقة): المستخدم، أوقات الفتح/الإغلاق، الفرق، الحالة. بلا أي إجراءات.

### 2.7 شاشة `ShiftsEmployeesScreen`
(`derby/features/shifts/shifts_employees_screen.py`) تجمع كل ذلك في شاشة
واحدة بتبويبات ("الورديات والموظفون"): الوردية (كلا الدورين)، سجل
الورديات (المالك فقط)، الحضور والانصراف (كلا الدورين)، الموظفون + الرواتب
(المالك فقط، مقيّد بصلاحية `permissions.manage_employees`). التبديل بين
التبويبات يستدعي `reload()` على التبويب المعروض حديثًا فقط (تحديث كسول).

## 3. سجل العمليات

### 3.1 التخزين — جدول `audit_log` (`derby/core/db/audit_repo.py`)

الأعمدة: `at_utc`، `user_id`، `user_name` (نسخة ثابتة من الاسم، بحيث لا
تؤدي إعادة تسمية لاحقة إلى إعادة كتابة التاريخ)، `action`،
`business_date`، `entity_type`، `entity_id`، `summary_ar`، `details`
(حقل نصي قديم)، `details_json` (حمولة قبل/بعد مُهيكلة)، `severity`
(`"info"` / `"warning"` / `"critical"`، والثوابت `SEVERITY_INFO` /
`SEVERITY_WARNING` / `SEVERITY_CRITICAL`).

**إضافة فقط منذ الترحيل 0012** — تُرفع عمليتا `UPDATE`/`DELETE` على
`audit_log` عبر مُشغّلات (triggers) في قاعدة البيانات (حسب توثيق
الملف)؛ لا يقوم `audit_repo.py` بأي شيء سوى `INSERT`.

مساران للكتابة:
- `audit_repo.record(...)` — عملية `INSERT` الخام مباشرة؛ قد تُرفع
  استثناءً.
- `audit_repo.log(...)` — غلاف قديم من المراحل 1-10؛ يبتلع أي استثناء
  ويرسله إلى سجل الأخطاء المحلي (`error_log.py`) حتى لا يتسبب فشل كتابة
  إلى سجل العمليات في التراجع عن العملية التجارية التي سبق أن اكتملت.
- `derby/core/audit_service.py:log(...)` — نقطة الدخول المفضّلة لكل كود
  **طبقة الخدمة** (لا كود واجهة المستخدم، حسب توثيقه الخاص). يضيف: حلّ
  `user_name`/`user_id` من صف `sqlite3.Row` الذي يملكه المستدعي مسبقًا،
  ونفس ضمان "لا يرفع استثناءً أبدًا" (يمسك الاستثناء، ويُثبّت ما سبق
  تهيئته، ويرسل التقرير عبر `audit_repo._report_failure`).

### 3.2 ما يُسجَّل، ومتى (كل موضع استدعاء، مستخرج بالبحث النصي)

من نتيجة `grep -rn "audit_service\." derby/`، يتم تسجيل الإجراءات
التالية، مُجمَّعة حسب الميزة:

**تسجيل الدخول** (`derby/features/auth/login_screen.py`): `login_failed`
(رقم سري خاطئ، `WARNING`)، `login` (تسجيل دخول ناجح).

**نقاط البيع / الطلبات** (`derby/features/pos/orders_service.py`): قيود
مرتبطة بإلغاء الطلبات حول السطرين 286، 296 (`WARNING`)، 317، 396–398
(محاولة إلغاء مرفوضة، `WARNING`)، 424–428 (`WARNING`)، 430–434
(`CRITICAL`) — لم تُقرأ بالكامل لهذه الوثيقة، لكنها مؤكدة الوجود عبر
البحث النصي؛ ويسجّل `discount_presets_panel.py` أيضًا إنشاء/تعديل قوالب
الخصم (السطران 100، 113).

**قائمة الطعام** (`derby/features/menu/product_dialog.py`): تسجيل تغيير
سعر حول السطرين 257/267 (نسخة `WARNING` موجودة).

**الإعدادات** (`derby/features/settings/users_management.py`): إنشاء/
إعادة تسمية مستخدم/تغيير رقم سري (`WARNING`)/تعطيل(`WARNING`)/إعادة
تفعيل (السطور 167، 189، 213/216، 235/238، 242)؛ يسجّل
`general_settings_form.py` تغيير إعداد (السطر 125)؛ يسجّل
`dashboard/alerts_settings_panel.py` تغيير إعداد تنبيه (السطر 80).

**الإغلاق/النسخ الاحتياطي** (`derby/features/closing/backups_list_dialog.py`،
`backup_closing_panel.py`): نسخة احتياطية يدوية، نسخة احتياطية خارجية
(`INFO`/`WARNING` حسب النتيجة، السطور 254، 310–314، 349–353).

**المخزون** (`derby/features/inventory/reorder_service.py`): تغيير حد
إعادة الطلب (السطر 55).

**الموظفون / الورديات / الرواتب** — الإجراءات التي تنتجها ميزات هذه
الوثيقة، مؤكدة بالقراءة المباشرة أعلاه:
- `derby/features/employees/employee_service.py`: `employee_created`،
  `employee_updated`، `employee_deactivated` (أو `employee_updated` مرة
  أخرى عند إعادة التفعيل).
- `derby/features/employees/attendance_service.py`: `attendance_clock_in`،
  `attendance_clock_out`، `attendance_corrected` (`WARNING`).
- `derby/features/employees/payroll_service.py`: `payroll_advance`،
  `payroll_deduction`، `payroll_bonus`، `payroll_paid`.
- `derby/features/shifts/shift_service.py`: `shift_opened`،
  `shift_closed` (`WARNING` إذا كان هناك فرق نقدي، وإلا `INFO`)،
  `shift_handover`.

**العملاء / الآجل** (انظر `08-customers-credit.md` للتفصيل الكامل):
`customer_created`، `customer_updated`، `customer_deactivated`،
`credit_sale` (`WARNING` إذا تم تجاوز حد الآجل، وإلا `INFO`)،
`credit_limit_exceeded_approved` (`WARNING`، يُسجَّل بالإضافة إلى
`credit_sale` عند تجاوز الحد)، `customer_payment_recorded`.

كل رمز إجراء مما سبق (وعدة رموز أخرى لا تسجّلها هذه الميزة، مثل
`ps_session_started`، `drawer_opened`، `day_closed`، ...) له تسمية
عربية في `derby/features/audit/action_labels.py:ACTION_LABELS`؛ أي رمز
غير معروف يرجع إلى `action.replace("_", " ")` بدل تعطّل الشاشة — وهذا
تسامح متعمَّد مع صفوف سجل عمليات كُتبت بإصدار أقدم أو أحدث لا يعرفه
قاموس التسميات في هذا الإصدار.

### 3.3 العرض — `AuditLogScreen` / `AuditDetailDialog`

شاشة `AuditLogScreen` (`derby/features/audit/audit_log_screen.py`، للمالك
فقط، "سجل العمليات"):

- **الفلاتر**: تاريخ من/إلى (افتراضيًا: آخر 30 يومًا حتى اليوم، بتوقيت
  القاهرة المحلي)، المستخدم (قائمة منسدلة بكل المستخدمين، بما فيهم غير
  النشطين)، الإجراء (قائمة منسدلة من `audit_repo.distinct_actions`،
  موسومة عبر `label_for_action`)، درجة الخطورة (معلومة/تحذير/حرجة/الكل)،
  ومربع بحث نصي حر يُطابَق مقابل `summary_ar`، `details`، `action`،
  `user_name` (عبر `LIKE` على كل منها).
- **التصفيح (Pagination)**: `PAGE_SIZE = 50` صفًا في كل صفحة، مع أزرار
  السابق/التالي وتسمية "صفحة X من Y" — اختيار مقصود بدلًا من تحميل كل
  الصفوف لأن "سجل العمليات في مقهى ناضج قد يصل إلى مئات الآلاف من
  الصفوف... وتحميلها كلها في `QTableWidget` واحد سيجمّد جهاز ويندوز 7
  ضعيف" (حسب توثيق الملف).
- **أعمدة الجدول**: الوقت (بتوقيت القاهرة المحلي)، المستخدم، الإجراء
  (موسوم)، الكيان (`"{type} #{id}"`)، الملخص، درجة الخطورة. يُميَّز
  السطر ذو درجة الخطورة `critical` بصريًا كخطر (`mark_as_danger`).
- **النقر المزدوج على سطر** → يفتح `AuditDetailDialog` (للقراءة فقط:
  الوقت، التاريخ، المستخدم، الإجراء، الكيان، درجة الخطورة، الملخص،
  والمحتوى الكامل المنسَّق لـ `details_json`، أو عنصر نائب "بلا تفاصيل"
  إن لم يُسجَّل شيء).
- **التصدير** (CSV/XLSX عبر `ExportPanel`): يعيد تشغيل *نفس* الفلاتر لكن
  يجلب **كل** الصفوف المطابقة (لا الصفحة الحالية فقط)، عبر
  `_prepare_export_entries` التي تُنفَّذ بشكل تزامني على الخيط الرئيسي
  قبل بدء عامل التصدير في الخلفية — عمدًا، لأن "تصدير النسخ
  الاحتياطي/المراجعة يجب أن يكون كاملًا" (حسب توثيق الملف).

### 3.4 المخططات

**دورة حياة الوردية:**

```mermaid
stateDiagram-v2
    [*] --> NoShift
    NoShift --> Open: open_shift()\n(audit: shift_opened)
    Open --> NoShift: close_shift()\n(audit: shift_closed)
    Open --> Open: handover_shift()\n= close_shift() + open_shift()\n(audit: shift_closed, then shift_handover)
```

**مسار إجراء مُسجَّل (مثال: تصحيح حضور):**

```mermaid
flowchart LR
    UI["AttendancePanel._on_row_double_clicked()\n(QInputDialog يطلب سببًا)"] -->
    SVC["attendance_service.correct()"] -->
    REPO["attendance_repo.correct()\nUPDATE attendance SET ..."]
    SVC --> AUDIT["audit_service.log('attendance_corrected',\nseverity=WARNING, details={before, after, reason})"]
    AUDIT --> AREPO["audit_repo.record()\nINSERT INTO audit_log"]
    REPO --> DB[(sqlite3 derby.db)]
    AREPO --> DB
```

يتبع هذا الشكل نفسه UI ← service ← `audit_service.log` ← `audit_repo.record`
← قاعدة البيانات كل موضع استدعاء مذكور في §3.2.

## 4. غير مؤكد

- ترفع `payroll_service.add_advance/add_deduction/add_bonus` استثناء
  `ValueError` عادي عند مبلغ غير موجب، لا من فئة فرعية من
  `EmployeeError`؛ ولا تمسك `PayrollPanel._add_line` أي استثناء حول هذا
  الاستدعاء، فمن غير الواضح (بلا فحص فعلي وقت التشغيل) إن كان مبلغ غير
  موجب يمكن أن يصل إلى هذا المسار أصلًا عبر `QSpinBox` في الواجهة
  (المدى `range(1, 1_000_000)` يشير إلى أنه لا يمكن عمليًا)، أو ما إذا
  كان استثناء غير مُمسَك سيظهر كتعطّل لو حدث ذلك.
- يوم العمل المعياري ثابت المدة (8 ساعات) المستخدم في رواتب اليومية
  (`payroll_service.build_sheet_line`) مُثبَّت في الكود مباشرة؛ ولا يوجد
  مفتاح إعدادات ظاهر لتغييره، وهذا مؤكَّد فقط من قراءة موضع الاستدعاء
  الواحد هذا.
- قيود السجل في `orders_service.py` (مسار إلغاء/إبطال الطلبات، السطور
  286–434) حُدِّدت عبر البحث النصي لكن لم تُقرأ بالكامل لهذه الوثيقة —
  مذكورة فقط بأسماء رموز الإجراءات، من `action_labels.py` وسياق البحث
  النصي، لا من قراءة `orders_service.py` نفسه.
- تعامل `reports/report_service.py` مع ساعات البلايستيشن والربح وغيرها
  (المذكور في `CLAUDE.md`) لم يُعاد التحقق منه هنا؛ هذه الوثيقة تغطي فقط
  الموظفين/الورديات/سجل العمليات كما هو محدد نطاقها.
- لم يُتتبَّع ما إذا كانت
  `shifts_repo.list_open_shifts_opened_before` (المستخدمة في تنبيه لوحة
  المعلومات، حسب توثيقها الخاص) مطروحة في أي مكان داخل شاشات
  الموظفين/الورديات التي تغطيها هذه الوثيقة — يبدو أنها تُستخدم فقط من
  لوحة المعلومات، وهو خارج نطاق هذه الوثيقة.
