# الإقفال، النسخ الاحتياطي، والتقارير

يتناول هذا المستند سير عمل الإقفال اليومي، النسخ الاحتياطي والاستعادة،
شاشة التقارير وصيغ تصديرها، وتسليم تقرير الإقفال عبر واتساب. جميع
الأرقام المالية هي قروش صحيحة (integer piasters) حسب `CLAUDE.md`.

## جدول المحتويات

1. [حد اليوم التجاري (وقت إقفال قابل للتهيئة)](#1-حد-اليوم-التجاري-وقت-إقفال-قابل-للتهيئة)
2. [الإقفال اليومي](#2-الإقفال-اليومي)
3. [النسخ الاحتياطي (`derby/features/closing/backup_service.py`)](#3-النسخ-الاحتياطي-derbyfeaturesclosingbackup_servicepy)
4. [الاستعادة (`restore_service.py` / `restore_dialog.py`)](#4-الاستعادة-restore_servicepy--restore_dialogpy)
5. [التقارير (`derby/features/reports/`)](#5-التقارير-derbyfeaturesreports)
6. [تسليم تقرير واتساب (`derby/core/integrations/whatsapp.py`)](#6-تسليم-تقرير-واتساب-derbycoreintegrationswhatsapppy)
7. [المخططات](#7-المخططات)
8. [غير مؤكد](#8-غير-مؤكد)

## 1. حد اليوم التجاري (وقت إقفال قابل للتهيئة)

تحوّل الدالة `derby/core/utils/business_date.py:business_date()` لحظة
بتوقيت UTC إلى "تاريخ تجاري" باستخدام وقت إقفال محلي قابل للتهيئة
(بتوقيت القاهرة/أفريقيا)، وهو `settings.business_close_time` (القيمة
الافتراضية `"23:59"`، وتُقرأ عبر
`derby/features/closing/closing_service.py:_close_time_setting()` و
`derby/features/reports/report_service.py:_close_time()`):

- إذا كان `close_time >= 12:00` (الظهر) — أي كافيه يقفل مساءً — فإن
  التاريخ التجاري هو ببساطة تاريخ التقويم بتوقيت القاهرة، بلا أي إزاحة.
- إذا كان `close_time < 12:00` (مثلًا `03:00`) — أي إقفال في الصباح
  الباكر — تُزاح الساعة للخلف بمقدار `close_time + 1 minute` قبل قراءة
  تاريخ التقويم. فمع إقفال عند 03:00، تظل عملية بيع في 02:59 تابعة
  لتاريخ *اليوم السابق* التجاري، بينما عملية في 03:01 تبدأ اليوم
  الجديد.

تستخرج `closing_service.py:closure_due_at()`، لتاريخ تجاري معيّن، لحظة
UTC التي يصبح فيها إقفاله "مُستحقًا": نفس تاريخ التقويم إذا كان وقت
الإقفال مسائيًا (`>= noon`)، أو تاريخ التقويم *التالي* إذا كان إقفالًا
في الصباح الباكر (لأن اليوم التجاري نفسه لم ينتهِ بعد عند منتصف الليل
المحلي).

## 2. الإقفال اليومي

### مسارات التشغيل (Trigger paths)

- **نبضة المُجدوِل / استدراك عند بدء التشغيل**: تحسب
  `closing_service.py:run_due_closures()` القيمة `due_business_dates()`
  — أي تاريخ تجاري تجاوز وقت `closure_due_at()` الخاص به ولا يملك صفًا
  في `day_closures` بعد، بحد أقصى `CATCHUP_CAP_DAYS = 60`ـ وتُقفل كل
  تاريخ منها عبر `close_or_rebuild_day()`.
- **زر "إقفال اليوم الآن" اليدوي**: يستدعي
  `BackupClosingPanel._on_close_today()`
  (`derby/features/closing/backup_closing_panel.py`) الدالة
  `closing_service.close_today_manually()`، التي تُقفل التاريخ التجاري
  لـ*اليوم* (بإنشائه أو إعادة بنائه) مع `trigger="manual"`.
- **إعادة البناء من قائمة الإقفالات**: يستدعي
  `ClosuresListDialog._on_rebuild()`
  (`derby/features/closing/closures_list_dialog.py`) الدالة
  `close_or_rebuild_day()` مباشرة للصف/التاريخ المحدد.

تعمل كل هذه المسارات خارج خيط واجهة المستخدم عبر `ClosingWorker`
(`derby/features/closing/closing_worker.py`)، الذي يفتح اتصال sqlite3
خاصًا به، ينفّذ دالة العمل، ويبعث `finished_ok`/`finished_error` — بحيث
لا يُجمّد نسخ احتياطي بطيء واجهة المستخدم أبدًا.

### ما تفعله `close_or_rebuild_day()` (`closing_service.py`)

1. تبني `ReportResult` لليوم (`report_service.build_report()` لذلك
   التاريخ الواحد) و `ReportResult` لمجمّع الشهر حتى تاريخه (من بداية
   الشهر وحتى ذلك التاريخ).
2. تجمع أسماء أي مواقع (طاولات/أجهزة بلايستيشن/تيك أواي) لا تزال تحمل
   طلبًا **مفتوحًا**، عبر `_open_order_location_names()` — وتُعلَّم هذه
   كـ"من يوم سابق" في نص الإقفال.
3. تشغّل زوج النسخ الاحتياطي (`backup_service.run_backup_pair()`، انظر
   §3) باسم `derby-<business_date>.db`، وتستخرج سطر حالة نسخ احتياطي
   مقروء للبشر `backup_status_line` (`_backup_status_line()`) — ناجح /
   فشل أساسي / فشل ثانوي.
4. قد تُنشئ لقطة شهرية (`backup_service.maybe_create_monthly_snapshot()`)،
   مرة واحدة في كل شهر تقويمي.
5. تحسب `low_stock_count`، وإن وُجد عدّ درج نقدية لذلك التاريخ التجاري،
   تحسب `drawer_count_difference_piasters`.
6. تبني نص الإقفال بالعربية (`closing_text.py:build_closing_text()`،
   انظر أدناه).
7. تُدرِج (`day_closures_repo.create_closure()`) صفًا جديدًا، أو إن كان
   يوجد إقفال لذلك التاريخ مسبقًا، تستبدله في مكانه
   (`day_closures_repo.rebuild_closure()` — ترفع `revision`، تُعيد
   `sent_at_utc`/`sent_by` إلى `NULL`، وتُلغي علم `stale`). لا يُحذف صف
   الإقفال **أبدًا**؛ إعادة البناء هي الوسيلة الوحيدة لتغيير أرقامه.
8. تسجّل اسم/حالة ملف النسخة الاحتياطية على الصف
   (`day_closures_repo.set_backup_status()`).
9. تكتب إدخالًا في سجل التدقيق (`audit_repo.log(conn, "day_closed", ...)`).

قيمة `profit` المخزَّنة في الصف هي
`net_sales_piasters - expenses_piasters`
(وهي الرقم البسيط على أساس نقدي، وليس الربح الإجمالي/الصافي الواعي
بتكلفة البضاعة المباعة من المرحلة التاسعة — انظر §5).

### رصد التقادم (Staleness detection)

تعيد `closing_service.py:recompute_staleness()` المرور على كل إقفال من
آخر `STALENESS_CHECK_WINDOW_DAYS = 14` يومًا؛ إن لم تعد القيم
المخزَّنة في الصف
`invoice_count`/`net_sales_piasters`/`expenses_piasters`/profit تطابق
ما تحسبه `report_service.build_report()` فعليًا لذلك التاريخ (مثلًا
بسبب إلغاء طلب لاحقًا)، يُعلَّم الصف `stale = 1`
(`day_closures_repo.mark_stale()`). يُعرض الإقفال المتقادم بشعار داخل
`ClosuresListDialog` لكنه **لا** يُعاد بناؤه تلقائيًا — يجب على صاحب
المحل الضغط على "إعادة بناء التقرير".

### نص تقرير الإقفال (`closing_text.py`)

دالة خالصة (pure function)، `build_closing_text()`، بلا أي اعتماد على
قاعدة البيانات أو Qt (ما يجعلها سهلة لاختبار golden-test). الطول
المستهدف ~1800 حرف (`TARGET_LENGTH`)؛ إن كان النص المُجمَّع أطول من ذلك
يُعاد بناؤه بتفاصيل أقل تدريجيًا — أولًا بإسقاط العناصر بعد أعلى 3
عناصر، ثم بإسقاط تفاصيل البلايستيشن حسب كل جهاز — لكن سطر الإجماليات
لا يُحذف أبدًا. الأقسام، بالترتيب: الترويسة (اسم الكافيه + تاريخ اليوم
بالأسبوع)، ملخّص اليوم (عدد الفواتير، صافي المبيعات، تقسيم طرق الدفع،
الخصومات، أعلى العناصر، إيراد/ساعات البلايستيشن — مع سطر "ماتشات: فردي
N (الإيراد) — مشترك M (الإيراد) — إجمالي" تحت كل جهاز له نشاط ماتشات
طالما `show_ps_detail` مفعَّلة، بالإضافة إلى سطر مماثل لإجمالي اليوم
عبر كل الأجهزة — المصروفات، الربح
الإجمالي/الصافي، تكلفة الهدر، "صافي اليوم")، ملخّص مجمّع الشهر حتى
تاريخه، وقسم تحذيرات (طلبات مفتوحة/جلسات جارية، سطر **مستقل**
"⏱ فيه N عداد دفع مقدم شغال" (`ar.CLOSING_PREPAID_RUNNING_WARNING`)
لأي عدّاد دفع مقدم لبلايستيشن لا يزال قيد التشغيل، مواقع متبقية من يوم
سابق، عدد المخزون المنخفض، فرق عدّ الدرج، سطر حالة النسخة الاحتياطية).
تحذير عدّادات الدفع المقدم **لا** يُدمَج عمدًا في سطر "طلبات
مفتوحة/جلسات جارية" الذي يسبقه: فبحسب تعليق الكود
(`closing_text.py:120-125`)، عدّاد الدفع المقدم الجاري هو أمر طبيعي
متوقَّع (قد يكون العميل لا يزال يلعب) وليس شيئًا نسيه الكاشير أن
يوقفه.

### العرض / السجل التاريخي

- يعرض `ClosingReportViewerDialog` (`closing_report_viewer_dialog.py`)
  نص `report_text` لإقفال واحد، للقراءة فقط وقابل للتحديد والنسخ.
- يسرد `ClosuresListDialog` (`closures_list_dialog.py`) كل صف من
  `day_closures` (التاريخ، رقم المراجعة، صافي المبيعات، حالة النسخة
  الاحتياطية الأساسية/الثانوية، مُرسل/معلّق + شعار التقادم)، مع أزرار
  لإعادة البناء، العرض، أو تعليم الإقفال المحدد كمُرسَل.
- يعرض `ClosingBannerWidget` (`closing_banner.py`) — ويظهر في أعلى
  النافذة الرئيسية لصاحب المحل — كل إقفال **غير مُرسَل**
  (`day_closures_repo.list_unsent_closures()`) إضافة إلى صف تحذير "نسخة
  احتياطية قديمة" إن كانت
  `closing_service.is_backup_stale_for_banner()` صحيحة (لا توجد نسخة
  احتياطية أساسية موثَّقة، أو كانت آخر نسخة أقدم من
  `STARTUP_BACKUP_WARNING_DAYS = 2` أيام). يوفّر كل صف إقفال أزرار
  واتساب-سطح المكتب / المتصفح / نسخ / عرض / "تم الإرسال" (تعليم كمُرسَل)
  — انظر §4.

## 3. النسخ الاحتياطي (`derby/features/closing/backup_service.py`)

عمليات إدخال/إخراج بسيطة على نظام الملفات + `sqlite3`، بلا Qt — تعمل
بنفس الطريقة على خيط `ClosingWorker`. تستخدم واجهة النسخ الاحتياطي
الخاصة بـ SQLite نفسها (`Connection.backup`، داخل `backup_to_file()`)
بدلًا من نسخ ملف خام، بحيث لا تفسد نسخة احتياطية تؤخذ في وسط عملية كتابة
أبدًا؛ تُنسخ أولًا إلى ملف `.tmp` ثم يتم استبدالها بعملية `os.replace()`
الذرّية (atomic).

**ما يُشمَل**: ملف `.db` نفسه (عبر واجهة النسخ الاحتياطي الخاصة
بـ SQLite). حسب قسم Backups في `CLAUDE.md`، يجب أن تشمل النسخة
الاحتياطية الكاملة أيضًا مجلد الصور ومجلد الإيصالات — وهذا في الشيفرة
هو `mirror_folder()`، والذي يُستدعى من جانب الاستعادة كـ
`offer_mirror_restore()` (`restore_service.py`) مقابل تخطيط
`<backup folder>\files\images` / `\files\receipts`؛ *لم يُعثر على أي
استدعاء لـ`mirror_folder()` في اتجاه إنشاء النسخة الاحتياطية في
`backup_service.py`، أو `closing_service.py`، أو
`backup_closing_panel.py` — انظر "غير مؤكد"*.

**تسمية الملفات** (`backup_service.py`):
- يومية: `daily_file_name()` ← `derby-<business_date ISO>.db`
- يدوية: `manual_file_name()` ← `derby-manual-<YYYYMMDD-HHMMSS>.db`
- شهرية: `monthly_file_name()` ← `derby-monthly-<YYYY-MM>.db`
- احتياط ما قبل الترحيل (migration): `derby-pre-migration-v<from>-to-v<to>-<timestamp>.db`
  (`verified_pre_migration_backup()`)
- احتياط ما قبل التنظيف (cleanup): `derby-pre-cleanup-<timestamp>.db`
  (`verified_pre_cleanup_backup()`)
- نسخة احتياط ما قبل الاستعادة: `derby-before-restore-<timestamp>.db`
  (`restore_service.py:stage_restore()`)

**الموقع**: مجلدا الاحتياط الأساسي/الثانوي هما مساران يحدّدهما صاحب
المحل (`settings.backup_folder_primary` / `backup_folder_secondary`)،
ويُختبر إمكان الكتابة فيهما عبر `test_folder_writable()`؛
`derby/core/utils/paths.py:default_backup_dir()` هو الافتراضي عندما لا
يكون المسار الأساسي مُعيَّنًا.

**التحقق (Verification)** (`verify_backup()`): يفتح الملف المكتوب
للقراءة فقط (رابط `mode=ro` URI)، يشغّل `PRAGMA integrity_check`،
ويقارن `PRAGMA user_version` وعدد الصفوف لكل جدول (`SNAPSHOT_TABLES =
("users", "orders", "order_items", "expenses", "ps_sessions")`) مقابل
لقطة مأخوذة من الاتصال الحي (`take_snapshot()`، داخل `BEGIN`/`COMMIT`
لتكون لحظة متّسقة واحدة حتى مع كتّاب WAL متزامنين) تمامًا قبل أخذ
النسخة الاحتياطية.

**ازدواج الأساسي/الثانوي** (`run_backup_pair()`): تُؤخذ النسخة الاحتياطية
إلى المجلد الأساسي أولًا؛ وإذا نجحت، يحصل المجلد الثانوي على *نسخة*
ملف مباشرة من الملف الأساسي الذي تم التحقق منه بالفعل (بمقارنة
SHA-256، `run_backup_to_target(..., source_file_to_copy=...)`)، لتجنّب
تمريرة نسخ احتياطي ثانية عبر SQLite؛ إن كان الأساسي غير متاح، يحاول
الثانوي أخذ نسخة احتياطية مستقلة بحيث لا يؤدي غياب محرك واحد إلى تعطيل
الآخر أيضًا. تُسجَّل كل محاولة (بما فيها محاولة متجاوَزة، عندما لا يكون
مجلد مُهيَّأ) في `backup_log`
(`derby/core/db/backup_log_repo.py:log_backup()`).

**التدوير (Rotation)**: تحذف `rotate_backups()` أقدم الملفات المطابقة
لنمط اسم ملف نوع معيّن بعد تجاوز `keep_count` (يومي:
`backup_keep_count`، الافتراضي 30؛ شهري: `backup_monthly_keep_count`،
الافتراضي 12؛ يدوي: `MANUAL_KEEP_COUNT = 10`، ثابت، غير قابل لتهيئة
صاحب المحل). تعيد `apply_retention_policy()` تطبيق السياسة الحالية على
مجلد عند الطلب ("حذف النسخ القديمة حسب السياسة" في `BackupsListDialog`).

**شبكات أمان النسخ الاحتياطي** (`closing_service.py`)، مستقلة عن
إقفالات الأيام:
- **نسخة احتياطية عند الخروج**: `exit_backup_is_due()` — صحيحة إن لم
  توجد نسخة احتياطية أساسية موثَّقة بعد، أو كانت آخرها أقدم من
  `EXIT_BACKUP_MAX_AGE_HOURS = 6`؛ وتشغّلها `run_exit_backup()`.
- **نسخة احتياطية يدوية**: `run_manual_backup()` (زر "نسخة احتياطية
  الآن")، تُحفظ دائمًا تحت حد `MANUAL_KEEP_COUNT`.
- **إعادة محاولة الثانوي**: تعيد `retry_secondary_backup()` نسخ آخر
  ملف *أساسي* تم التحقق منه إلى الهدف الثانوي (دون الحاجة لنسخة
  احتياطية SQLite جديدة) وتُلغي حالة الثانوي للإقفال المطابق إن وُجد.

### واجهة السجل التاريخي

يسرد `BackupsListDialog` (`backups_list_dialog.py`) كل صف من
`backup_log` — الوقت، الهدف (أساسي/ثانوي)، النوع، الحجم، إصدار
التطبيق/المخطط، موثَّق نعم/لا — مع "فتح المجلد" (يفتح المجلد الحاوي عبر
`os.startfile`، محلي فقط، انظر §6) و"حذف النسخ القديمة حسب السياسة"
(إعادة تطبيق الاحتفاظ الآن).

## 4. الاستعادة (`restore_service.py` / `restore_dialog.py`)

تتم الاستعادة **على مراحل** (staged)، وتُطبَّق في بدء تشغيل التطبيق
التالي، قبل فتح اتصال قاعدة البيانات — ولا تُستبدَل أبدًا أثناء الجلسة
الحيّة.

1. **`RestoreDialog`** (لصاحب المحل فقط): اختيار ملف `.db` (من مجلد
   النسخ الاحتياطي الأساسي افتراضيًا)، واختياريًا تحديد مربّع "نسخ
   الصور والإيصالات أيضًا"، وإدخال رمز PIN صاحب المحل (نفس آلية الإقفال
   بعد المحاولات الفاشلة المستخدَمة في إجراءات موافقة المالك الأخرى،
   `owner_approval.verify_owner_pin()`).
2. عند التأكيد: تُنفَّذ `restore_service.validate_backup_file()` أولًا
   (وتُعاد مرة أخرى من جانب الخادم (server-side) في
   `stage_restore()`/`apply_pending_restore()`) — تتحقق من وجود
   الملف، تفتحه للقراءة فقط، `PRAGMA integrity_check == "ok"`،
   `PRAGMA user_version` لا يكون أحدث من `len(MIGRATIONS)` لهذا
   التطبيق (أي ترفض نسخة احتياطية من إصدار تطبيق *أحدث*)، وأن جميع
   `EXPECTED_TABLES` (`users`, `settings`, `audit_log`, `categories`,
   `products`, `orders`, `order_items`, `expenses`, `day_closures`,
   `backup_log`) موجودة. أي فشل يرفع استثناء `RestoreValidationError`
   برسالة عربية.
3. إذا كان مربّع الصور/الإيصالات محدَّدًا، تنسخ `offer_mirror_restore()`
   مرة أخرى أي شيء مفقود من مرآة
   `<مجلد الملف المختار>\files\images` / `\files\receipts`، إن وُجدت
   بجانب الملف.
4. `stage_restore()`: تنشئ **نسخة أمان** من قاعدة البيانات *الحالية*
   الحيّة في مجلد النسخ الاحتياطي الأساسي
   (`derby-before-restore-<timestamp>.db`) قبل لمس أي شيء، ثم تكتب ملف
   علامة (`restore_pending.marker`، يحمل المسار المحلول لملف النسخة
   الاحتياطية المختار) في `app_data_dir()`.
5. يقبل مربّع الحوار؛ ويعرض
   `BackupClosingPanel._on_restore()` رسالة "إعادة تشغيل مطلوبة"
   ويستدعي `QApplication.quit()`.
6. عند **بدء التشغيل التالي**، تعيد `apply_pending_restore()` (تُستدعى
   قبل فتح اتصال قاعدة البيانات) التحقق من الملف المختار، تحذف أي ملفات
   `-wal`/`-shm` متقادمة بجانب قاعدة البيانات الحيّة، تنسخ الملف المختار
   فوق `derby.db`، وتحذف ملف العلامة. إن فشل التحقق في هذه المرحلة،
   تُحذف العلامة ويُعاد قاموس حالة `"failed"` (دون استعادة أي شيء) بدلًا
   من ترك التطبيق في حالة استعادة منتصفة. وإن لم تُقرأ العلامة أبدًا
   (انهيار قبل إعادة تشغيل التطبيق)، فلا شيء قد تغيَّر بعد — تبقى قاعدة
   البيانات القديمة سليمة إلى أن تنفَّذ هذه الدالة فعليًا.

## 5. التقارير (`derby/features/reports/`)

### تبويبات الشاشة (`reports_screen.py`)

ثلاثة تبويبات تتشارك مسار عرض واحد: **يومي** (حقل تاريخ واحد، إدخال
نصي)، **شهري** (إدخال `YYYY-MM`، يُحلَّل إلى أول/آخر يوم في الشهر عبر
`_month_bounds()`)، و**مدى مخصَّص** (حقلا إدخال من/إلى). تستدعي
`reload()` لكل تبويب `report_service.build_report()` للمدى المحدَّد
وتُعيد الرسم: خمس بطاقات إحصائية أساسية (صافي المبيعات، الخصومات، عدد
الفواتير، متوسط الفاتورة، المتوسط اليومي)، بطاقتان ثانويتان (المصروفات،
الربح)، جدول طرق الدفع، جدول أعلى العناصر (تبديل كمية/إيراد، ومُعلَّم
"إجمالي (gross)" عبر `ar.REPORTS_TOP_ITEMS_GROSS_NOTE`)، المبيعات حسب
الفئة، جدول البلايستيشن لكل جهاز (الجهاز، الإيراد، الساعات، وعمود رابع
جديد "الماتشات" — `ar.REPORTS_COLUMN_MATCHES` — يعرض خلية
`ar.REPORTS_PS_MATCH_CELL` لذلك الجهاز: عدد ماتشات الفردي/المشترك +
إيرادها) بالإضافة إلى تسمية توضح نسبة إيراد الكافيه مقابل البلايستيشن،
وتسمية إجمالي إيراد الماتشات (`ar.REPORTS_PS_MATCH_TOTAL_LABEL`)
وتسمية عدد جلسات الدفع المقدم (`ar.REPORTS_PS_PREPAID_COUNT_LABEL`،
تعدّ فقط حدث *البدء* لكل عدّاد دفع مقدم — فالتمديد لا يُحسَب "جلسة"
ثانية)، المصروفات حسب الفئة، جدول لكل يوم، وقسم "ربح" من المرحلة
التاسعة (COGS، الربح الإجمالي، المصروفات التشغيلية، الربح الصافي، إيراد
الطعام/المشروبات، إيراد البلايستيشن، تكلفة الهدر، الأعلى من حيث الربح،
العناصر منخفضة الهامش).

### الأرقام والصيغ — `report_service.py:build_report()`

تمّ التحقق منها مقابل اتفاقية Reports في `CLAUDE.md` بقراءة كلٍّ من
docstring الوحدة وفعلي SQL/التجميع:

| الرقم | الصيغة | الشيفرة |
|---|---|---|
| المبيعات (invoice_count، net_sales) | فقط الطلبات التي `status = 'paid'` (باستثناء الملغى/المُبطَل)؛ صافي المبيعات = `SUM(total_piasters)` (بعد خصم كل طلب الخاص به) | `reports_repo.list_paid_orders_in_range()` (`WHERE status = 'paid'`)، وفي `build_report()` السطر الذي يحسب `net_sales = sum(order["total_piasters"] ...)` |
| أعلى العناصر / المبيعات حسب الفئة | مباشرة من `order_items` (`list_product_item_rows`)، أي **إجمالي (gross)**، قبل خصم مستوى الطلب | `reports_repo.py:list_product_item_rows()`، `report_service.py:_aggregate_product_items()`؛ تُعلِّم الواجهة هذا بـ `ar.REPORTS_TOP_ITEMS_GROSS_NOTE` بجانب العنوان |
| ساعات البلايستيشن | `SUM(actual_minutes) / 60` لأسطر `ps_time` في order_items ما زالت مرتبطة بطلب مدفوع؛ أي سطر مُبطَل/مُزال لا يترك صفًا في `order_items`، فيسقط دون أي تصفية إضافية. لسطر `ps_time` **من نوع الدفع المقدم** هذا يعني بالضبط "الساعات = الدقائق المباعة": كل حدث مالي (بدء أو تمديد) هو سطر `ps_sessions` نهائي مستقل بذاته بقيمة `actual_minutes` مضبوطة على الدقائق التي اشتراها هذا الحدث بالضبط (الترحيل 0019)، فالجمع لكل سطر يكون صحيحًا تلقائيًا — لا يوجد مسار كود يعامل دقائق الدفع المقدم بشكل مختلف عن دقائق الساعة هنا | `reports_repo.py:list_ps_item_rows()` (يربط `order_items` من نوع `'ps_time'` بـ `ps_sessions`)، وتجمع `_aggregate_ps_items()` قيمة `actual_minutes` |
| ماتشات البلايستيشن | إيراد أسطر الماتش (`ps_match`) **إجمالي لكل سطر، ويُضمّ إلى إيراد البلايستيشن لكل جهاز** (`DeviceStats.revenue_piasters`)، بينما تبقى `minutes` دون تغيير — الماتش يضيف دائمًا صفر ساعة بلايستيشن. تُتابَع أيضًا بشكل مستقل كأعداد وإيرادات فردي/مشترك لكل جهاز وعلى مستوى اليوم (تفصيل "ماتشات: فردي N — مشترك M") | `reports_repo.py:list_ps_match_rows()`، `report_service.py:_aggregate_ps_matches()`/`_merge_ps_device_stats()` |
| جلسات الدفع المقدم لبلايستيشن | يعدّ `prepaid_sessions_count` فقط حدث **البدء** لكل عدّاد دفع مقدم (`ps_sessions.prepaid_event_kind == 'start'`) — تمديد "تمديد بمبلغ" لاحق هو سطر `ps_sessions` مستقل بذاته لكنه *لا* يُحسَب كجلسة ثانية، لأنه يمدّد عدّاد نفس الزيارة بدل بدء زيارة جديدة | `reports_repo.py:list_ps_item_rows()` (تختار الآن أيضًا `prepaid_event_kind`)، `report_service.py:_aggregate_ps_items()` |
| الربح | `صافي المبيعات − المصروفات النشطة` في نفس المدى (على أساس نقدي، يمكن أن يكون سالبًا) | `build_report()`: `profit = net_sales - expenses_total`، حيث `expenses_total = sum(expense["amount_piasters"] for e in expenses_repo.list_expenses(..., status="active"))` |
| المتوسط اليومي | `net_sales / days_elapsed`، حيث `days_elapsed` هو كامل المدى إذا انتهى فعلًا، أو فقط حتى (وشاملًا) `today` إذا كان المدى جاريًا | `days_elapsed_in_period()` + `average_per_day = net_sales // days_elapsed if days_elapsed else 0` |

**النتيجة: كل صيغة في قسم Reports من `CLAUDE.md` تطابق الشيفرة تمامًا**
(بما في ذلك تفصيل "تسقط دون أي تصفية إضافية" لأسطر البلايستيشن
المُبطَلة، وتفرُّع days_elapsed بين الجاري والمنتهي).

**إضافة واحدة تتجاوز ما يوثّقه `CLAUDE.md`** (ليست تناقضًا، بل امتداد):
أضافت المرحلة التاسعة زوج ربح موازٍ واعٍ بتكلفة البضاعة المباعة (COGS)
يقف جانب الرقم البسيط:
- `cogs_piasters` = تكلفة البضاعة المباعة للمنتجات
  (`cost_at_sale_piasters` في أسطر المنتجات) + تكلفة البضاعة المباعة
  للبلايستيشن.
- `gross_profit_piasters` = `صافي المبيعات − COGS`.
- `operating_expenses_piasters` = `expenses_total` ناقصًا فئة المصروفات
  `"مشتريات"`، والتي تُستثنى لأن تكلفتها محسوبة بالفعل عبر COGS.
- `net_profit_piasters` = `gross_profit − operating_expenses`.
- `waste_cost_piasters` = `stock_movements_repo.sum_waste_cost_in_range()`.

تظل عبارة `CLAUDE.md` نفسها "الربح = صافي المبيعات − المصروفات النشطة"
تصف `profit_piasters` تمامًا كما هو مخزَّن/معروض؛ وزوج
الإجمالي/الصافي هو مجموعة أرقام إضافية مستقلة (يعرض كلٌّ من
`closing_text.py` و `reports_screen.py` كلا الرقمين البسيط والواعي
بـ COGS جنبًا إلى جنب، بشكل صريح كـ"أسئلة مختلفة").

### التصدير (`export_service.py`، `export_worker.py`، `export_panel.py`)

تم تنفيذ ثلاث صيغ، مؤكَّدة بالشيفرة (وليست مجرَّد ادّعاء):
- **CSV** — `write_csv_sections()`: كاتب `csv` من المكتبة القياسية،
  مقطع عنوان+ترويسة+صفوف لكل قسم، سطر فارغ بين الأقسام، يُكتب بترميز
  `utf-8-sig` (مع BOM، لعرض العربية بشكل صحيح في Excel).
- **إكسل (.xlsx)** — `write_xlsx_sections()`: `openpyxl`، يُستورَد
  بشكل متأخِّر داخل الدالة (لإبقاء بدء تشغيل التطبيق خاليًا من هذه
  التكلفة)؛ ورقة واحدة لكل قسم (العنوان مُنقَّى إلى اسم شرعي/فريد في
  الملف، `_safe_sheet_name()`)، `sheet_view.rightToLeft = True`، تعبئة
  رأس كهرمانية/خط أسود عريض من `derby/core/theme/tokens.py`، وأعمدة
  الأموال منسَّقة بصيغة `"0.00"`.
- **PDF** — `render_html_to_pdf()`: يبني وثيقة HTML باتجاه RTL
  (`build_report_html()`، خط Cairo، ترويسة شعار DERBY، خط كهرماني
  مُميِّز)، ويعرضها باستخدام Qt فقط عبر `QPdfWriter` + `QTextDocument`
  (بلا أي مكتبة PDF خارجية)، مع ترقيم صفحات يدوي وتذييل "صفحة X من Y"
  على كل صفحة.

تُشغِّل `ExportPanel` (مشتركة بين شاشات Reports/Expenses/Inventory/
Drawer/سجل العمليات/الرواتب) تصدير CSV/XLSX عبر `ExportWorker` (مجرَّد
`QThread`)، وتضبط موقع الحفظ الافتراضي على `default_export_dir()`
(`Documents\Derby\Exports`)، وتُظهر زر "افتح المجلد" بعد تصدير ناجح.

**أمان الخيوط (thread safety) (أُصلح بالـ commit `cabb911`، "Fix
cross-thread SQLite crash on report/expense/inventory/drawer export").**
لا يزال CSV و XLSX يعملان على خيط `ExportWorker` الخلفي (`QThread`)،
لكن إغلاقات (closures) `csv_fn`/`xlsx_fn` الخاصة بهما يجب الآن ألا تلمس
إلا بيانات بايثون عادية في الذاكرة، أبدًا اتصال `sqlite3` الخاص
بالشاشة مباشرة — فاتصالات `sqlite3` لا يمكن استخدامها إلا من الخيط
الذي أنشأها، وكانت إغلاقات عدة شاشات (المصروفات، مخزون/مشتريات
المخزون، الدرج) تخرق هذه القاعدة سابقًا باستعلام `self._conn` مباشرة
من خيط العامل، فتُثير "SQLite objects created in a thread can only be
used in that thread" لحظة ضغط المالك على تصدير CSV/Excel. الإصلاح:
أصبح معامل `before_export_fn` في `ExportPanel.set_exporters` يقوم
بالجلب المسبق (prefetch) **على الخيط الرئيسي** مباشرة قبل بدء العامل —
نفس النمط الذي تستخدمه `audit_log_screen.py` بالفعل — ولا يزال
`reports_screen.py: self._report` يُجلَب عند `reload()` وليس داخل
`_export_csv`، كما كان دائمًا.

**تصدير PDF يعمل على خيط الواجهة بدلًا من ذلك، بشكل متزامن** — لا على
`ExportWorker` مطلقًا. تستدعي `ExportPanel._export_pdf_on_gui_thread`
(`export_panel.py`) الدالة `export_fn(path)` مباشرة من معالِج النقر،
بعد تعطيل أزرار التصدير واستدعاء `QApplication.processEvents()` مرة
واحدة بحيث يُرسَم ملصق الحالة "جارٍ التصدير..." فعليًا قبل تشغيل
العرض (المحجوب لكنه أقل من ثانية عادةً). السبب هو سياسة أمان الخيوط
الخاصة بـ PySide2 5.15.2 نفسها، لا تعارض على `self._conn`:
`QTextDocument`/`QPdfWriter`/`QFont` هي أصناف Qt الخاصة بالواجهة التي
لا يوثّق PySide2 أمان استدعائها خارج خيط الواجهة (يذكر توثيق الوحدة
البرمجية في `export_panel.py` محرّك تخطيط `QTextDocument` وقاعدة بيانات
الخطوط بالتحديد)، فعلى عكس CSV/XLSX، كان تصدير PDF يمثّل دائمًا خطرًا
كامنًا خارج الخيط الرئيسي حتى لو لم يكن يلمس `self._conn` بشكل متزامن
مع خيط الواجهة عمليًا من قبل.

**تقرير أخطاء أكثر وضوحًا**. يعرض كلا المساران الآن `ar.EXPORT_FAILED`
— نصًا عربيًا بسيطًا ونهائيًا، أبدًا نص الاستثناء الخام (غالبًا
بالإنجليزية) الذي كان ملصق الحالة يُدرجه سابقًا — بينما يُسجَّل
الاستثناء/التتبّع (traceback) الفعلي عبر
`derby.core.utils.error_log.log_exception` للتشخيص اللاحق، لا لعرضه
على الكاشير/المالك.

**فتح المجلد محلي فقط**: تستدعي `export_panel.py:_on_open_folder()`
فقط `os.startfile(str(self._last_folder))` على مسار محلي في نظام
الملفات كتبت إليه هي نفسها للتو — بلا أي طلب شبكي، بما يطابق القيد
الصارم في `CLAUDE.md` القائل بأن استخدام `os.startfile` في
`export_panel.py` هو "مجلد تصدير محلي — وليس طلبًا شبكيًا." مؤكَّد عبر
قائمة السماح `ALLOWED_STARTFILE_OR_BROWSER_FILES` في
`tests/test_policy.py`، والتي تضمّ `export_panel.py` صراحة لهذا
السبب (انظر `docs/overview/en/11-network-updates.md` لتدقيق الحصر
الكامل المدعوم بـ grep، والذي وجد أيضًا ملفَّين إضافيَّين في تلك قائمة
السماح أكثر مما تُسمِّيه نثر `CLAUDE.md`).

## 6. تسليم تقرير واتساب (`derby/core/integrations/whatsapp.py`)

الدالة `open_report(method, number, text, clipboard_setter=None)` هي
نقطة الدخول الوحيدة، وتُستدعى من `ClosingBannerWidget._on_send()`. لا
تُجري أبدًا طلب HTTP بنفسها — كل فرع فيها يُسلِّم العملية إلى نظام
التشغيل/المتصفح أو ينسخ إلى الحافظة. ترتيب الفحوصات بدقّة:

1. **لا يوجد رقم محفوظ** ← نسخ إلى الحافظة فورًا (`STATUS_COPIED`،
   رسالة `WHATSAPP_NO_NUMBER_COPIED`). دون أي محاولة لبناء رابط.
2. **الرقم يفشل `validate_number()`** (ليس بين 8 و15 رقمًا) ← نسخ إلى
   الحافظة (`STATUS_COPIED`، رسالة خطأ التحقق). دون محاولة رابط.
3. **`method == METHOD_COPY`** (اختار صاحب المحل زر النسخ صريحًا) ←
   نسخ إلى الحافظة (`STATUS_COPIED`، `WHATSAPP_COPIED`). لا يبني رابطًا
   على الإطلاق.
4. وإلا، يُبنى رابط: `build_desktop_url()` ←
   `whatsapp://send?phone=<number>&text=<url-encoded text>` لـ
   `METHOD_DESKTOP`، أو `build_web_url()` ←
   `https://wa.me/<number>?text=<url-encoded text>` لـ
   `METHOD_BROWSER`.
5. **الرابط طويل جدًا** (`len(url) > MAX_URL_LENGTH = 7000`) ← نسخ إلى
   الحافظة (`STATUS_COPIED`، `WHATSAPP_TOO_LONG_COPIED`). لا تُحاوَل أي
   عملية تسليم.
6. **محاولة التسليم**:
   - `METHOD_DESKTOP`: `os.startfile(url)` (يفتح رابط `whatsapp://`
     عبر المعالِج المسجَّل لدى نظام التشغيل — واتساب لسطح المكتب، إن
     كان مثبَّتًا). النجاح ← `STATUS_OPENED_DESKTOP`.
   - غير ذلك (`METHOD_BROWSER`):
     `webbrowser.open(build_web_url(...))` باستخدام متصفح صاحب المحل
     الافتراضي الخاص. النجاح ← `STATUS_OPENED_BROWSER`. وإن أعادت
     `webbrowser.open` قيمة زائفة، يُرفَع استثناء `OSError` لتسقط في
     نفس فرع except أدناه.
7. **رفعت عملية التسليم أي استثناء** (مثلًا لا يوجد معالِج
   `whatsapp://` مسجَّل، أو أعادت `webbrowser.open` القيمة `False`) ←
   نسخ إلى الحافظة (`STATUS_ERROR_COPIED`،
   `WHATSAPP_FAILED_COPIED` مع نص الخطأ). هذا هو المسار *الوحيد* إلى
   جانب #1–#3/#5 الذي ينسخ، وهو دائمًا احتياط بديل عن تسليم فاشل، لا
   اختيارًا مباشرًا أبدًا.

تُستخدَم حافظة Qt الافتراضية `QApplication.clipboard()`
(`_default_clipboard_setter()`) كضابط للحافظة، وهي قابلة للحقن
(injectable) لأغراض الاختبار.

يوفِّر `ClosingBannerWidget` أيضًا زر متصفح مباشر
(`whatsapp.METHOD_BROWSER`) وزر نسخ مباشر (`whatsapp.METHOD_COPY`)
لكل إقفال غير مُرسَل، متجاوِزًا طريقة التسليم الافتراضية التي يحدِّدها
صاحب المحل (`settings.whatsapp_method`) المستخدَمة لزر واتساب الرئيسي.

## 7. المخططات

### عملية الإقفال اليومي

```mermaid
flowchart TD
    A[التشغيل: نبضة المُجدوِل / استدراك بدء التشغيل /\nزر "إقفال اليوم الآن" اليدوي / إعادة بناء من القائمة] --> B[due_business_dates / التاريخ الهدف]
    B --> C[build_report لليوم]
    C --> D[build_report لمجمّع الشهر حتى تاريخه]
    D --> E[جمع أسماء مواقع الطلبات المفتوحة]
    E --> F[run_backup_pair: الأساسي ثم الثانوي]
    F --> G[maybe_create_monthly_snapshot]
    G --> H[حساب عدد المخزون المنخفض،\nفرق عدّ الدرج]
    H --> I[build_closing_text]
    I --> J{يوجد صف إقفال\nلهذا التاريخ؟}
    J -- لا --> K[create_closure، المراجعة 1]
    J -- نعم --> L[rebuild_closure: المراجعة+1،\nإلغاء مُرسَل/متقادم]
    K --> M[set_backup_status]
    L --> M
    M --> N[audit_repo.log day_closed]
```

### إنشاء النسخة الاحتياطية (`run_backup_pair`)

```mermaid
flowchart TD
    A[take_snapshot: عدد الصفوف + user_version\nداخل معاملة قراءة واحدة] --> B{primary_dir مُعيَّن؟}
    B -- لا --> C[الأساسي = تجاوز]
    B -- نعم --> D[backup_to_file: واجهة النسخ الاحتياطي لـSQLite\n-> .tmp -> إعادة تسمية ذرّية]
    D --> E[verify_backup: فحص السلامة،\nuser_version، عدد الصفوف]
    E -- نجاح --> F[الأساسي = ناجح؛ rotate_backups]
    E -- فشل --> G[الأساسي = فاشل]
    C --> H[تسجيل الأساسي في backup_log]
    F --> H
    G --> H
    H --> I{secondary_dir مُعيَّن؟}
    I -- لا --> J[الثانوي = تجاوز]
    I -- نعم --> K{الأساسي == ناجح؟}
    K -- نعم --> L[نسخ ملف الأساسي الموثَّق\n+ مقارنة SHA-256]
    K -- لا --> M[نسخة احتياطية مستقلة backup_to_file\n+ verify_backup إلى الثانوي]
    L --> N[الثانوي = ناجح/فاشل؛ rotate_backups]
    M --> N
    J --> O[تسجيل الثانوي في backup_log]
    N --> O
```

### عملية الاستعادة

```mermaid
flowchart TD
    A[RestoreDialog: اختيار ملف .db] --> B[validate_backup_file]
    B -- فشل --> Z[عرض رسالة خطأ عربية، توقف]
    B -- نجاح --> C[تأكيد PIN صاحب المحل]
    C -- خاطئ/مقفل --> Z
    C -- نجاح --> D{مربّع نسخ\nالصور/الإيصالات محدَّد؟}
    D -- نعم --> E[offer_mirror_restore:\nنسخ الملفات المفقودة فقط]
    D -- لا --> F
    E --> F[stage_restore]
    F --> G[نسخة أمان من قاعدة البيانات الحالية\n-> مجلد النسخ الاحتياطي الأساسي]
    G --> H[كتابة restore_pending.marker]
    H --> I[يقبل مربّع الحوار؛ التطبيق يُغلَق]
    I --> J[--- إعادة تشغيل التطبيق ---]
    J --> K[apply_pending_restore\nقبل فتح اتصال قاعدة البيانات]
    K --> L[إعادة التحقق من الملف المختار]
    L -- فشل --> M[حذف العلامة؛ إعادة حالة فاشلة،\nلا شيء مُستعاد]
    L -- نجاح --> N[حذف ملفات -wal/-shm المتقادمة]
    N --> O[نسخ الملف المختار فوق derby.db]
    O --> P[حذف العلامة]
```

### إرسال واتساب مع الاحتياط البديل

```mermaid
flowchart TD
    A[open_report method, number, text] --> B{الرقم فارغ؟}
    B -- نعم --> Z1[نسخ إلى الحافظة\nNO_NUMBER_COPIED]
    B -- لا --> C{validate_number ناجح؟}
    C -- لا --> Z2[نسخ إلى الحافظة\nخطأ التحقق]
    C -- نعم --> D{method == COPY؟}
    D -- نعم --> Z3[نسخ إلى الحافظة\nWHATSAPP_COPIED]
    D -- لا --> E[بناء رابط سطح مكتب أو ويب]
    E --> F{len url > 7000؟}
    F -- نعم --> Z4[نسخ إلى الحافظة\nTOO_LONG_COPIED]
    F -- لا --> G{method == DESKTOP؟}
    G -- نعم --> H[os.startfile whatsapp://...]
    G -- لا --> I[webbrowser.open https://wa.me/...]
    H -- نجاح --> Z5[OPENED_DESKTOP]
    I -- نجاح --> Z6[OPENED_BROWSER]
    H -- استثناء --> Z7[نسخ إلى الحافظة\nERROR_COPIED]
    I -- إعادة False / استثناء --> Z7
```

## 8. غير مؤكد

- **مؤكَّد كخلل (خطر فقدان بيانات)** — مسار إنشاء النسخة الاحتياطية
  بالنسبة للصور/الإيصالات: ينص `CLAUDE.md` على أن النسخ الاحتياطي "يجب
  أن يشمل مجلد الصور ... ومجلد الإيصالات ... إلى جانب ملف قاعدة
  البيانات." فحص (grep) شامل لشجرة المستودع لـ `mirror_folder(` يُظهر
  أن `backup_service.mirror_folder()` له **مستدعٍ واحد فقط في الشجرة
  كاملة**: `restore_service.py` (جهة الاستعادة فقط). لا يوجد أي مسار
  لإنشاء نسخة احتياطية (`run_backup_pair`، `run_due_closures`،
  اليومية/اليدوية/الخروج/كل عدة ساعات/الشهرية،
  `maybe_create_monthly_snapshot`) يَنسخ `images/`/`receipts/` إلى
  `<backup>\files\...` على الإطلاق — يُحفَظ فقط ملف `.db` احتياطيًا.
  انظر `16-review-notes.md`.
- يطابق `MANUAL_FILENAME_PATTERN` النمط `derby-manual-\d{8}-\d{6}\.db`،
  لكن `retry_secondary_backup()` تستخرج `business_date_text` فقط من
  الملفات المطابقة لـ `derby-<date>.db` (بإزالة غلاف
  `derby-`/`.db`) — لم يُتتبَّع بعمق ما إذا كان البحث عن التاريخ
  التجاري لنسخة يدوية أُعيدت محاولتها له معنى داخل `day_closures`؛
  يبدو أنه لن يجد إقفالًا مطابقًا لملف باسم يدوي، وهو ما يبدو متعمَّدًا
  (النسخ الاحتياطية اليدوية غير مرتبطة بإقفال) لكنه لم يُؤكَّد صريحًا
  مقابل اختبار.
- تم الحل: يعيش ربط المُجدوِل في `app.py` — مؤقِّت `QTimer` كل 30
  ثانية (`app.py:80-82`) يُشغِّل `_on_scheduler_tick`، الذي يفحص في كل
  نبضة كلًا من تاريخ الإقفال اليومي المستحق وإعداد `backup_auto_hours`،
  مستدعيًا `_run_closing()`/`_maybe_run_auto_hours_backup()` على
  التوالي؛ وكلٌ منهما يحرس من إعادة الدخول بينما لا يزال
  `ClosingWorker` الخاص به يعمل (انظر `14-error-handling.md` §14.11).
