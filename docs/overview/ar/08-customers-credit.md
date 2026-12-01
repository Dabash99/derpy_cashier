# العملاء ومبيعات الآجل (Credit)

تتناول هذه الوثيقة `derby/features/customers/` — دليل العملاء، مبيعات
الآجل ("آجل")، دفعات العملاء، وكشوف الحساب — إضافة إلى مستودعَي
`customers_repo.py` و`customer_ledger_repo.py` الأساسيين.

## جدول المحتويات

1. [شاشة العملاء](#1-شاشة-العملاء-derbyfeaturescustomerscustomers_screenpy)
2. [خدمة العملاء](#2-خدمة-العملاء-derbyfeaturescustomerscustomer_servicepy)
3. [دفتر حساب العملاء](#3-دفتر-حساب-العملاء-derbycoredbcustomer_ledger_repopy)
4. [كشف حساب العميل](#4-كشف-حساب-العميل--customerstatementdialog)
5. [مخطط — دورة حياة بيع الآجل](#5-مخطط--دورة-حياة-بيع-الآجل)
6. [غير مؤكد](#6-غير-مؤكد)

## 1. شاشة العملاء (`derby/features/customers/customers_screen.py`)

تعرض شاشة `CustomersScreen` ("العملاء") سطرًا واحدًا لكل عميل يتضمن:
الاسم، الهاتف، الرصيد الجاري (`customer_service.balance_piasters`)،
تاريخ آخر نشاط (`customer_ledger_repo.last_activity_at`، بتوقيت القاهرة
المحلي)، وعلامة تأخر السداد (`!`، `customer_service.is_overdue`، تُميَّز
بصريًا كخطر عبر `mark_as_danger`).

يُنشأ سجل العميل بإدخال: الاسم (مطلوب)، الهاتف (اختياري)، وحد آجل (مربع
أرقام بالجنيه، يُحوَّل إلى قروش، ويُخزَّن `0` كـ `None`/بلا حد إذا تُرك
المربع عند 0 — `self._limit_input.value() * 100 or None`). لا يوجد نموذج
تعديل داخل هذه الشاشة نفسها (على خلاف `EmployeesPanel`) — فقط الإنشاء،
التعطيل/إعادة التفعيل، والنوافذ الفرعية الموصوفة أدناه. الحقل `notes`
وتعديل اسم/هاتف/حد عميل موجود مسبقًا لا يمكن الوصول إليهما إلا عبر
`customer_service.update_customer`، التي لا تستدعيها هذه الشاشة (انظر
"غير مؤكد").

**الأزرار / الإجراءات:**

- "إضافة" → `_on_add` → `customer_service.create_customer`.
- "كشف حساب" → `_on_statement` → تفتح `CustomerStatementDialog` للعميل
  المحدد.
- "تسجيل دفعة (نقدي)" / "تسجيل دفعة (إنستاباي)" → `_on_record_payment(method)`
  → تحلّل المبلغ المكتوب في `_payment_amount_input` (`parse_egp_input`)
  وتستدعي `customer_service.record_payment`.
- "تذكير واتساب" → `_on_reminder` → تبني رسالة تذكير بالرصيد وتُسلِّمها
  إلى `derby/core/integrations/whatsapp.py:open_report` باستخدام الطريقة
  المُهيَّأة (إعداد `whatsapp_method`، الافتراضي `METHOD_DESKTOP`) — وهذا
  تسليم واتساب الذي يُبادر به المستخدم والمسموح به بموجب قاعدة الشبكة في
  `CLAUDE.md`، وليس أبدًا طلب HTTP تصنعه هذه العملية.
- "تعطيل"/"تفعيل" → `_on_toggle_active` → `customer_service.set_active`.

كل أزرار الإجراءات الأربعة (باستثناء الإضافة/البحث) مُعطَّلة حتى يُحدَّد
سطر (`_set_selection_actions_enabled`).

## 2. خدمة العملاء (`derby/features/customers/customer_service.py`)

### 2.1 عمليات الإنشاء/التعديل/الحذف الأساسية

- `create_customer` — تتحقق من الاسم (وإلا ترفع `NameRequiredError` إن
  كان فارغًا)، تُدرج السجل، وتسجّل `customer_created` مع `name` و
  `credit_limit_piasters`.
- `update_customer` — نفس تحقق الاسم، وتسجّل `customer_updated`. (قابلة
  للاستدعاء في الكود لكن غير مرتبطة بأي زر في `customers_screen.py` حسب
  القراءة — انظر "غير مؤكد".)
- `set_active` — تسجّل `customer_deactivated` (عند التعطيل) أو
  `customer_updated` (عند إعادة التفعيل). بخلاف
  `employee_service.set_active`، لا تُغيِّر درجة الخطورة حسب الاتجاه
  (كلاهما `SEVERITY_INFO` الافتراضية).
- `balance_piasters` / `is_overdue` — أغلفة رقيقة:
  `balance_piasters` = `customer_ledger_repo.balance_for_customer`
  (`SUM(amount_piasters)` لذلك العميل — انظر اتفاقية الإشارة أدناه).
  `is_overdue(conn, customer_id, overdue_days, today)` — ترجع `False`
  إن كان الرصيد ≤ 0، وإلا تقارن `today` بتاريخ أحدث **شحنة/فاتورة آجل**
  لذلك العميل (`last_charge_business_date`)؛ يُعتبر متأخرًا إذا كانت تلك
  الشحنة أقدم من `overdue_days` (إعداد `customer_overdue_days`،
  الافتراضي `14`).

### 2.2 بيع الآجل (`customer_service.credit_sale`،
`derby/features/customers/customer_service.py:115`)

يُمثَّل بيع الآجل كطلب **مدفوع** عادي مع ترك `payment_method` فارغًا
(`NULL`) وتعيين `customer_id` (عبر
`orders_repo.mark_order_paid_on_credit`) — وحسب توثيق الملف، فهو "يُحسَب
كإيراد" (حلقة طرق الدفع في التقارير تعامل `customer_id IS NOT NULL` كفئة
`credit`) **و** مديونية مفتوحة في `customer_ledger` في الوقت نفسه، لكنه
لا يلمس درج النقدية الفعلي أبدًا.

الخطوات:
1. التحقق من أن الطلب لا يزال `"open"`، وأن جهاز البلايستيشن (إن وُجد)
   ليس له جلسة جارية، وأن وردية مفتوحة إن كان إعداد `require_open_shift`
   مُفعَّلًا.
2. إذا كان المستخدم الطالب كاشيرًا وإعداد `cashiers_may_sell_on_credit`
   مُعطَّلًا، تُرفع `CreditNotAllowedError`.
3. تحديد حد آجل العميل — حده الخاص `credit_limit_piasters`، أو إعداد
   `default_customer_credit_limit_piasters` العام إن لم يكن مُحددًا
   (`0` = بلا حد). حساب `projected_balance = current_balance +
   order["total_piasters"]`.
4. إذا كان `limit > 0 and projected_balance > limit`
   (`exceeded_limit`)، تتطلب العملية موافقة المالك —
   `owner_approval.resolve_approver` (وهذا ما يُشغِّل حلقة "طلب الرقم
   السري للمالك" وإعادة المحاولة في `CreditSaleDialog._attempt` أدناه).
5. في معاملة واحدة: تخصيص رقم الفاتورة التالي، تعليم الطلب مدفوعًا
   بالآجل، تطبيق خصومات المخزون (`stock_service.apply_sale_deductions`)،
   ثم إضافة قيد `TYPE_CHARGE` في الدفتر بقيمة إجمالي الطلب. تُنفَّذ
   العملية ذرّيًا؛ أي استثناء يتراجع عن كل ما سبق.
6. تسجّل `credit_sale` (درجة الخطورة `WARNING` إذا تم تجاوز الحد، وإلا
   `INFO`) مع `order_id`، `amount_piasters`،
   `projected_balance_piasters`، `limit_piasters`، `exceeded_limit`،
   `approved_by`. إذا تم تجاوز الحد، يُسجَّل أيضًا قيد **ثانٍ** منفصل
   `credit_limit_exceeded_approved` (دائمًا `WARNING`).

### 2.3 `CreditSaleDialog` (`derby/features/customers/credit_sale_dialog.py`)

تُفتَح من نافذة الدفع (غير مذكورة في الملفات المقروءة لهذه الوثيقة).
تتيح للكاشير اختيار عميل موجود، أو إضافة عميل جديد سريعًا (اسم + هاتف →
"عميل جديد" → `customer_service.create_customer`، ثم يُحدَّد تلقائيًا).
زر التأكيد → `_on_confirm` → `_attempt(None)`.

تستدعي `_attempt` دالة `customer_service.credit_sale`؛ إذا رفعت
`WrongApprovalPinError`/`ApprovalLockedOutError` **ولم يُدخَل رقم سري
بعد**، تفتح نافذة طلب رقم المالك المشتركة (`ask_for_owner_pin`، نفس
النافذة القابلة لإعادة الاستخدام التي يستخدمها مسار اعتماد الخصم) وتعيد
المحاولة مرة واحدة بالرقم المُدخَل. يُظهر `CreditNotAllowedError` رسالة
ثابتة "الكاشير غير مسموح له"؛ وتُظهر أي `CustomerError` أخرى رسالتها
مباشرة. عند النجاح، يُضبَط `self.paid_order` ويُقبَل مربع الحوار.

### 2.4 إلغاء بيع آجل — `reverse_credit_sale_on_void`

يُستدعى من `orders_service.void()` (لم تُقرأ بالكامل لهذه الوثيقة —
مؤكَّد عبر توثيقها الخاص وخريطة الاستيراد). لا تفعل شيئًا إلا إذا كان
الطلب المُلغى يحمل فعلًا `customer_id`. إن كان ذلك صحيحًا، تضيف قيد
`TYPE_REVERSAL` في الدفتر بقيمة `-order["total_piasters"]` — **لا** تعدّل
أو تحذف صف الشحنة الأصلي أبدًا، بنفس نهج الإضافة فقط المستخدم في
`drawer_entries`. يوجد إجراء سجل العمليات لهذه العملية بالاسم
`credit_sale_void_reversed` في `action_labels.py`؛ هذه الدالة نفسها لا
تستدعي `audit_service.log` مباشرة، لكن `orders_service.void()` تستدعيها
بعد استدعاء هذه الدالة مباشرة (السطر 424-429) — مؤكَّد، انظر §6.

### 2.5 دفعات العملاء — `customer_service.record_payment`

يجب أن يكون المبلغ موجبًا (وإلا تُرفع `InvalidAmountError`). في معاملة
واحدة:
1. إضافة قيد `TYPE_PAYMENT` في الدفتر بقيمة `-amount_piasters` (سالبة —
   الدفعات تُخفِّض الرصيد المستحق).
2. إذا كانت `payment_method == "cash"`، تُضاف أيضًا قيد درج من نوع
   `TYPE_CUSTOMER_PAYMENT_CASH` (`drawer_repo.create_extra_entry`) مُرتبط
   بالوردية المفتوحة حاليًا إن وُجدت — وهذا ما يجعل دفعة نقدية من عميل
   تضع نقدية فعلية في الدرج **بدون** التأثير على الإيراد (حسب توثيق
   الملف: "دفعة عميل نقدية... لا تغيّر الإيراد، لكنها تضع نقدية فعلية في
   الدرج").
3. تُنفَّذ ذرّيًا (تتراجع عن الكتابتين معًا عند أي فشل).
4. تسجّل `customer_payment_recorded` مع `amount_piasters`،
   `payment_method`، `note`.

## 3. دفتر حساب العملاء (`derby/core/db/customer_ledger_repo.py`)

جدول `customer_ledger`: `customer_id`، `business_date`، `entry_type`
(`charge` / `payment` / `adjustment` / `reversal`)، `amount_piasters`،
`order_id`، `payment_method`، `user_id`، `note`، `created_at_utc`.
**إضافة فقط بالاتفاق** (حسب توثيق الملف: "لا يوجد مسار كود يُنفِّذ
`UPDATE` أو `DELETE` على أي صف؛ التصحيح دائمًا سطر جديد من نوع
'reversal'/'adjustment'").

**اتفاقية الإشارة:**
- `charge` — تُخزَّن **موجبة** (تزيد ما يدين به العميل).
- `payment` و`reversal` — تُخزَّن **سالبة** (تُخفِّضه).
- `adjustment` — أي مبلغ بإشارة يُدخله المالك مباشرة (لم يُعثَر على أي
  مستدعٍ لهذا في الملفات المقروءة لهذه الوثيقة — انظر "غير مؤكد").

رصيد العميل هو دائمًا `SUM(amount_piasters)` فقط عبر صفوف دفتره
(`balance_for_customer`) — لا يوجد عمود رصيد جارٍ مُخزَّن بشكل مستقل
يحتاج إلى مزامنة.

تجمع `total_outstanding` (تُستخدم، على الأرجح، في لوحة معلومات/تقرير، لم
يُتتبَّع هنا) فقط العملاء الذين رصيدهم **الفردي** موجب — فالعميل الذي
دفع أكثر من المطلوب (رصيد سالب) لا يمكن أبدًا أن يعوّض مديونية عميل آخر
في ذلك الإجمالي.

## 4. كشف حساب العميل — `CustomerStatementDialog`
(`derby/features/customers/customer_statement_dialog.py`)

"كشف حساب" — مربع حوار للقراءة فقط يسرد كل صف من `customer_ledger` لعميل
واحد، من الأقدم إلى الأحدث (`list_for_customer`، `ORDER BY
created_at_utc, id`)، ويعرض كل صف: التاريخ (بتوقيت القاهرة المحلي)، نوع
القيد (موسوم عبر `_TYPE_LABELS`)، المبلغ، و**رصيدًا جاريًا** يُحسَب على
جهة العرض بتجميع `amount_piasters` صفًا تلو الآخر أثناء رسم الحوار
للجدول (`running_balance += entry["amount_piasters"]`) — لا يُقرأ من أي
عمود مُحسَب مسبقًا. وهذا هو الموضع الوحيد في الملفات المقروءة لهذه
الوثيقة الذي يُبنى فيه الرصيد الجاري المعروض فعليًا؛ ويعتمد كليًا على
اتفاقية الإشارة في §3.

## 5. مخطط — دورة حياة بيع الآجل

```mermaid
flowchart TD
    A["الكاشير يأخذ دفعة على طلب مفتوح\n→ CreditSaleDialog"] --> B{"اختيار عميل\nأو إنشاء جديد"}
    B --> C["تأكيد → customer_service.credit_sale()"]
    C --> D{"projected_balance > limit؟"}
    D -- "لا" --> E["mark_order_paid_on_credit()\n+ خصومات المخزون\n+ قيد دفتر TYPE_CHARGE (+amount)"]
    D -- "نعم" --> F["owner_approval.resolve_approver()\n(CreditSaleDialog تطلب رقم المالك السري)"]
    F --> E
    E --> G["سجل العمليات: credit_sale\n(WARNING إذا تم تجاوز الحد)"]
    D -- "نعم" --> H["سجل العمليات: credit_limit_exceeded_approved"]
    G --> I[("customer_ledger\nالرصيد الجاري = SUM(amount_piasters)")]

    I --> J["لاحقًا: customers_screen 'تسجيل دفعة'\n→ customer_service.record_payment()"]
    J --> K["قيد دفتر TYPE_PAYMENT (-amount)"]
    J --> L{"payment_method == cash؟"}
    L -- "نعم" --> M["درج TYPE_CUSTOMER_PAYMENT_CASH\n(+amount في الدرج، بلا تأثير على الإيراد)"]
    K --> N["سجل العمليات: customer_payment_recorded"]
    K --> I

    I --> O["CustomerStatementDialog / كشف حساب\nيسرد كل صف من الدفتر، من الأقدم،\nبرصيد جارٍ يُجمَّع على جهة العرض"]

    P["إلغاء طلب → orders_service.void()"] --> Q{"order.customer_id محدد؟"}
    Q -- "نعم" --> R["reverse_credit_sale_on_void()\nقيد دفتر TYPE_REVERSAL (-amount)"]
    R --> I
```

## 6. غير مؤكد

- **مؤكَّد كخلل (ميزة ناقصة)**: توجد `customer_service.update_customer`
  وهي مُفعَّلة بالكامل في طبقة الخدمة ويُسجَّل استدعاؤها
  (`customer_updated`) — لكن فحصًا (grep) شاملًا للمستودع لم يجد **أي
  مستدعٍ لها في أي مكان** ضمن `derby/`. الشاشة تدعم فقط الإنشاء،
  التعطيل/إعادة التفعيل، كشف الحساب، الدفعة، وتذكير واتساب؛ لا توجد
  واجهة تعديل لاسم/هاتف/حد ائتمان عميل موجود في أي مكان بالتطبيق. انظر
  `16-review-notes.md`.
- لم يُعثَر على أي مستدعٍ لـ `customer_ledger_repo.TYPE_ADJUSTMENT` بين
  الملفات المقروءة (`customer_service.py`، `customers_screen.py`،
  `credit_sale_dialog.py`، `customer_statement_dialog.py`). قد تُستخدم
  من شاشة إعدادات/إدارة خارج نطاق هذه الوثيقة.
- تم الحل: لا تستدعي `reverse_credit_sale_on_void` دالة
  `audit_service.log` بنفسها، لكن إجراء سجل العمليات
  `credit_sale_void_reversed` **يُكتَب فعليًا** — من المستدعي،
  `orders_service.void()` (السطر 424-429)، مباشرة بعد استدعائها لهذه
  الدالة.
- لا يوجد مستدعٍ مُتتبَّع لـ
  `derby/core/db/customer_ledger_repo.ledger_entries_between` في الملفات
  المقروءة هنا (يُحتمَل أنها مستخدمة من ميزة التقارير، خارج النطاق).
- نقطة الدخول الدقيقة في الواجهة التي تفتح `CreditSaleDialog` (يُفترض أنه
  زر "آجل" في نافذة الدفع، `derby/features/pos/...`) لم تُقرأ لهذه
  الوثيقة — مؤكَّدة فقط عبر توثيق مربع الحوار الخاص واستيراده لـ
  `derby.features.pos.owner_pin_prompt`.
