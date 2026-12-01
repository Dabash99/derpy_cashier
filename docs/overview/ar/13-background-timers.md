# ديربي — المؤقتات الخلفية، المُجدوِلات، والإشارات بين الشاشات

## جدول المحتويات

1. [جدول ملخّص](#جدول-ملخص)
2. [تفاصيل المؤقتات](#تفاصيل-المؤقتات)
3. [ناقل الأحداث المركزي "تغيّرت البيانات"](#ناقل-الأحداث-المركزي-تغيرت-البيانات)
4. [إشارات أخرى بين الشاشات تستحق المعرفة](#إشارات-أخرى-بين-الشاشات-تستحق-المعرفة)
5. [غير مؤكد](#غير-مؤكد)

## جدول ملخّص

| المالك (الملف:الصنف/الدالة) | الفترة الزمنية | المُحرِّك | ما الذي يفعله |
|---|---|---|---|
| `derby/app.py:AppController.__init__` (`_scheduler_timer`) | 30,000 ms (`SCHEDULER_INTERVAL_MS`) | على مستوى التطبيق كله، يعمل طوال عمر التطبيق | يستدعي `_on_scheduler_tick` ← يُشغِّل عمليات الإغلاق المستحقة (`_run_closing(trigger="auto")`) والنسخة الاحتياطية الإضافية الاختيارية كل N ساعة (`_maybe_run_auto_hours_backup`). |
| `derby/app.py:AppController._on_about_to_quit` (`timeout_timer`) | 15,000 ms، تشغيل لمرة واحدة (`EXIT_BACKUP_TIMEOUT_MS`) | `app.aboutToQuit` | يحدّ من المدة التي سينتظرها التطبيق لنسخة احتياطية عند الخروج قبل أن يُغلق في كل الأحوال. |
| `derby/core/events.py:_DataEventBus` (`_timer`) | 200 ms، تشغيل لمرة واحدة (`_DEBOUNCE_MS`) | أي استدعاء لـ `bus.notify()` | يُؤجِّل مجموعات من إشعارات تغيّر البيانات في إصدار واحد لإشارة `changed`. |
| `derby/features/shell/idle_filter.py:IdleTimer` (`_check_timer`) | 1,000 ms | مرشِّح أحداث على مستوى التطبيق لا يرى أي نشاط فأرة/لوحة مفاتيح/لمس | يَعُدّ ثواني الخمول المنقضية؛ وحالما يصبح `elapsed >= timeout_minutes * 60`، يتوقّف عن نفسه ويبعث `idle_timeout` (قفل تلقائي). |
| `derby/features/auth/login_screen.py:LoginScreen` (`_lock_timer`) | 1,000 ms، يبدأ فقط عند تفعيل الحظر | محاولة PIN فاشلة تُفعِّل الحظر | يستدعي `_refresh_lock_state` كل ثانية لعدّ تنازلي لرسالة حظر PIN وإعادة تفعيل زر تسجيل الدخول عند انتهاء الحظر. |
| `derby/features/dashboard/daily_stats_screen.py:DailyStatsScreen` (`_timer`) | 30,000 ms (`_REFRESH_INTERVAL_MS`) | يعمل دائمًا طالما الشاشة موجودة | يستدعي `self.reload()` — يحافظ على حداثة أرقام لوحة "إحصائيات اليوم" حتى بلا حدث تغيّر بيانات. |
| `derby/features/dashboard/open_orders_panel.py:OpenOrdersPanel` (`_refresh_timer`) | 5,000 ms (`_REFRESH_INTERVAL_MS`) | يعمل دائمًا طالما اللوحة موجودة | يستدعي `self.reload()` — يعيد الاستعلام عن الطلبات المفتوحة/جلسات بلايستيشن. |
| `derby/features/dashboard/open_orders_panel.py:OpenOrdersPanel` (`_tick_timer`) | 1,000 ms (`_TICK_INTERVAL_MS`) | يعمل دائمًا طالما اللوحة موجودة | يستدعي `self._tick()` — يحدّث تسمية الزمن المنقضي المباشر لكل بطاقة طلب مفتوح دون إعادة تحميل كاملة. |
| `derby/features/playstation/playstation_screen.py:PlaystationScreen` (`_timer`) | 1,000 ms | يبدأ/يتوقف حسب وجود جلسة بلايستيشن جارية | مؤقت واحد مشترك يُشغِّل تسمية الزمن المنقضي المباشر لكل بطاقة جهاز؛ وبحسب تعليق الوحدة البرمجية يُترك متوقّفًا عمدًا عند عدم وجود أي جلسة جارية، "تخفيفًا للحمل على جهاز كمبيوتر ضعيف". |
| `derby/features/pos/cart_panel.py:CartPanel` (`_provisional_timer`) | 1,000 ms | يبدأ عندما يكون لطلب السلة جلسة بلايستيشن جارية، ويتوقف خلاف ذلك (`cart_panel.py:145-154`) | يستدعي `_update_provisional_label` — يحدّث مباشرة سعر جلسة بلايستيشن المؤقت (غير المفوتَر بعد) المعروض في السلة. |
| `derby/features/menu/products_table.py` | `QTimer.singleShot(0, ...)` | بعد تعبئة الجدول | يؤجّل `_load_visible_thumbnails` إلى التكرار التالي لحلقة الأحداث (يتيح للجدول أن يُرتَّب قبل تحميل الصور). |
| `derby/features/pos/product_grid.py` | `QTimer.singleShot(0, ...)` | بعد تعبئة الشبكة | يؤجّل `_reveal_visible_cards` بنفس الطريقة، لشبكة المنتجات. |

## تفاصيل المؤقتات

### المُجدوِل على مستوى التطبيق كله — `derby/app.py:AppController`

- يُنشأ `_scheduler_timer` (`QTimer(app)`، 30 ثانية) مرة واحدة في
  `AppController.__init__` ويكون تابعًا لـ `app`، ليعيش طوال عمر
  العملية. كل نبضة تستدعي `_on_scheduler_tick`، والتي:
  1. تستدعي `_run_closing(trigger="auto")` — تفحص `settings_repo` بشأن
     `closing_enabled` والإغلاقات المستحقة؛ إذا كانت عملية إغلاق
     (`ClosingWorker`، وهي `QThread` — `derby/features/closing/closing_worker.py`)
     تعمل أصلًا، تُتجاوَز النبضة بدلًا من أن تُدرَج في قائمة انتظار.
  2. تستدعي `_maybe_run_auto_hours_backup` — نسخة احتياطية إضافية
     قابلة للتهيئة من المالك بعنوان "نسخة إضافية كل N ساعات" بين
     الإغلاقات اليومية (`settings.backup_auto_hours`، القيمة `0` تعني
     معطّلة)؛ صامتة في كل الأحوال (بلا مربع حوار)، ويُعاد المحاولة في
     النبضة التالية إذا فشلت.
- عند البناء، يُشغِّل `AppController` أيضًا فحص إغلاق فوري واحد
  بـ `trigger="catchup"` (`derby/app.py:85`)، بحيث يحدث أي إغلاق كان
  مستحقًا بينما كان التطبيق مغلقًا فورًا بعد الإقلاع.
- يعمل `_on_about_to_quit` (`derby/app.py:178-207`) عند
  `app.aboutToQuit`: إذا لم تكن هناك استعادة مُجدوَلة وكانت نسخة
  احتياطية عند الخروج مستحقة (`closing_service.exit_backup_is_due`)
  ومفعَّلة (إعداد `backup_on_exit_enabled`)، يُعرَض مربع حوار تقدّم،
  ويبدأ `ClosingWorker`، وينتظر داخل `QEventLoop` محلي حتى ينتهي العامل
  أو حتى يُفعَّل مؤقت `timeout_timer` ذو التشغيل الواحد (15 ثانية) —
  أيّهما يحدث أولًا — بحيث لا يمكن لنسخة احتياطية عالقة أن تُعلّق
  إغلاق التطبيق إلى ما لا نهاية.

### الخمول/القفل التلقائي — `derby/features/shell/idle_filter.py:IdleTimer`

يُثبَّت مرة واحدة كمرشِّح أحداث `QObject` على مستوى التطبيق كله
(`app.installEventFilter(self._idle_timer)` في `derby/app.py:60`)،
بحيث يرصد `QEvent.MouseMove`، و`MouseButtonPress`، و`KeyPress`،
و`Wheel`، و`TouchBegin` في أي مكان بالتطبيق، لا في عنصر واجهة واحد
فقط. مؤقت `_check_timer` كل ثانية يزيد `_elapsed_seconds`؛ وأي حدث
نشاط مطابق يعيده إلى 0. وحالما تصل الثواني المنقضية إلى
`timeout_minutes * 60`، يتوقّف المؤقت عن نفسه ويبعث `idle_timeout`،
والتي تربطها `MainWindow` بـ `_on_lock_requested`
(`derby/features/shell/main_window.py:106`) — وهو المسار نفسه الذي
يسلكه زر القفل اليدوي في الشريط العلوي. وقت الانتهاء نفسه يُقرأ من
`settings_repo.get(conn, "auto_lock_minutes", "10")` عند بناء
`MainWindow`، ويُعاد تشغيل المؤقت (أو بدؤه) هناك.

### العدّ التنازلي لحظر تسجيل الدخول — `derby/features/auth/login_screen.py:LoginScreen`

يعمل `_lock_timer` فقط طالما حظر PIN نشط. تبدأه `_show_lock_message`
إذا لم يكن نشطًا أصلًا؛ وتطلب `_refresh_lock_state` (تُستدعى كل ثانية،
وأيضًا عند `showEvent`) من `lockout.get_lock_remaining(conn)` وتتوقف
عن نفسها حالما ينتهي الحظر، مُعيدةً تفعيل زر تسجيل الدخول.

### استقصاء لوحة المعلومات — `derby/features/dashboard/`

- يوجد `DailyStatsScreen._timer` (30 ثانية) فقط كشبكة أمان/ضمان
  حداثة دورية تستدعي `self.reload()`، بشكل مستقل عن إشارة
  `events.bus` المذكورة أدناه.
- تُشغِّل `OpenOrdersPanel` مؤقتين منفصلين: `_refresh_timer` كل 5
  ثوانٍ يعيد تحميل قائمة الطلبات المفتوحة بالكامل، و`_tick_timer` كل
  ثانية يحدّث فقط تسميات الزمن المنقضي المباشر للبطاقات المبنية أصلًا
  (`_OpenOrderCardWidget`)، بحيث لا يحتاج إعادة التحميل المكلفة إلى
  التشغيل كل ثانية فقط للحفاظ على عدّاد الزمن متحركًا.

### الساعات المباشرة لبلايستيشن — `derby/features/playstation/playstation_screen.py:PlaystationScreen`

مؤقت واحد مشترك كل ثانية (`_timer`) يُشغِّل تسمية الزمن المنقضي لكل
بطاقة جهاز. وبحسب تعليق الوحدة البرمجية نفسها، يبدأ فقط طالما جلسة
واحدة على الأقل تعمل فعليًا، ويتوقف خلاف ذلك — وهو اختيار أداء متعمَّد
من أجل "الكمبيوتر الضعيف" الذي يعمل عليه المقهى فعليًا.

### سعر بلايستيشن المؤقت في السلة — `derby/features/pos/cart_panel.py:CartPanel`

يبدأ `_provisional_timer` (ثانية واحدة) في `reload()`/تحديث حالة
الطلب كلما كان للطلب الحالي جلسة بلايستيشن جارية (بحيث يرى الكاشير
السعر المباشر غير المفوتَر بعد يرتفع)، ويتوقف فور عدم وجود جلسة جارية
(`cart_panel.py:144-154`).

### عمل الرسم الأول المؤجَّل — `singleShot(0, ...)`

يستخدم كل من `derby/features/menu/products_table.py` و
`derby/features/pos/product_grid.py` الدالة
`QTimer.singleShot(0, fn)` مباشرة بعد تعبئة جدول/شبكة، لدفع عمل
تحميل الصور المصغَّرة / إظهار العناصر إلى التكرار التالي لحلقة أحداث
Qt بدلًا من تنفيذه بشكل متزامن أثناء البناء.

## ناقل الأحداث المركزي "تغيّرت البيانات"

يُعرِّف `derby/core/events.py` كائنًا وحيدًا على مستوى الوحدة
البرمجية، اسمه `bus` (`_DataEventBus`)، بإشارة واحدة، `changed`،
ودالة واحدة، `notify()`.

- **من يبعثها بشكل غير مباشر**: تستدعي خدمات الميزات `bus.notify()`
  بعد أن تُنفَّذ عملية كتابة فعليًا — مثل دفع ثمن طلب أو إلغائه، أو
  بدء/إنهاء جلسة بلايستيشن، أو حركة مخزون، أو إدخال في الدرج، أو
  تسجيل مصروف (بحسب تعليق الوحدة البرمجية).
- **التأجيل (Debouncing)**: تُعيد `notify()` فقط تشغيل مؤقت
  `_timer` (تشغيل لمرة واحدة، 200 ms)؛ وإشارة `changed` نفسها لا
  تنبعث إلا عندما ينتهي هذا المؤقت فعليًا. وهذا يعني أن إجراء مستخدم
  واحد يستدعي `notify()` عدة مرات متتالية (مثال التعليق البرمجي:
  استدعاء `pay()` الذي يلمس الطلبات والمخزون والدرج) يتجمّع في إصدار
  واحد لإشارة `changed`، بحيث تعمل دالة `reload()` لشاشة تستمع لها
  مرة واحدة بدلًا من ثلاث مرات.
- **من يستمع**: تربط الشاشات نفسها بـ `bus.changed` وإما تُحدِّث
  نفسها فورًا إذا كانت ظاهرة حاليًا، أو تضع علامة على نفسها بأنها
  "قذرة" (dirty) وتُحدِّث عند `showEvent` التالي لها — ويُنفَّذ هذا
  النمط بواسطة `RefreshOnChangeMixin` في
  `derby/core/utils/screen_refresh.py` (تستخدمه، من بين آخرين،
  `PlaystationScreen`).
- **سبب وجوده**: يسمح، على سبيل المثال، لعملية دفع تمت على شاشة
  POS بأن تحدّث فورًا شاشة Tables، وشاشة PlayStation، وبلاطات
  "الطلبات المفتوحة" في لوحة المعلومات، دون أن تحتاج كل ميزة إلى
  معرفة كل ميزة أخرى مباشرة.
- **إعادة تحميل احتياطية مزدوجة**: تستدعي `MainWindow._on_navigate`
  (`derby/features/shell/main_window.py:189-215`) أيضًا
  `widget.reload()` على كل شاشة عند التبديل إليها إذا كان عنصر
  الواجهة يُعرِّف دالة `reload()`، كشبكة أمان رخيصة فوق الناقل لأي
  شيء قد يفوته.

## إشارات أخرى بين الشاشات تستحق المعرفة

| الإشارة | المُصدِر | المستمع(ون) | السبب |
|---|---|---|---|
| `MainWindow.lock_requested` | زر القفل في الشريط العلوي، أو `IdleTimer.idle_timeout` | `AppController._on_lock_requested` | يفكّك النافذة الرئيسية ويُظهر حزمة المصادقة من جديد. |
| `TablesScreen.order_opened` / `table_selected` / `takeaway_requested`؛ `PlaystationScreen.order_opened`؛ `DailyStatsScreen.order_opened` / `takeaway_requested` / `navigate_requested` | شاشات Tables/PlayStation/Dashboard | `MainWindow._on_order_opened_from_tables` وما شابه | يسمح لأي من نقاط الدخول الثلاث هذه بتسليم طلب إلى شاشة POS وتبديل الشريط الجانبي إليها، بسلوك متطابق بصرف النظر عن المصدر. |
| `CartPanel.changed` / `pay_allowed_changed` | `CartPanel`، بعد أي تعديل على السلة | الشريط العلوي لشاشة POS (حالة زر "دفع") | يحافظ على تزامن حالة تفعيل زر الدفع مع محتوى السلة دون استقصاء متكرر. |
| `ClosingWorker.finished_ok` / `finished_error` | `ClosingWorker` (وهي `QThread`) | `AppController._on_closing_done`، وحلقة `QEventLoop` الخاصة بنسخة الخروج الاحتياطية | يحمل نتيجة عملية إغلاق/نسخ احتياطي إلى خيط واجهة المستخدم؛ يعمل العامل على اتصال `sqlite3` خاص به بعيدًا عن خيط واجهة المستخدم. |

## غير مؤكد

- لم يُحصَر بشكل فردي القائمة الكاملة لمواضع الاستدعاء التي تستدعي
  `events.bus.notify()` (يتطلب ذلك قراءة كل ملف `*_service.py`)؛
  تعليق الوحدة البرمجية نفسها يذكر الطلبات/المخزون/الدرج/بلايستيشن/
  المصروفات كأمثلة.
- أُشير إلى `derby/core/utils/screen_refresh.py`
  (`RefreshOnChangeMixin`) ولكن لم تُقرأ بالكامل في هذه الجولة؛
  آليتها الدقيقة للتحديث/التعليم بالقِذارة (dirty) مأخوذة من تعليق
  `derby/features/shell/main_window.py` بشأنها.
