# الإعدادات

## جدول المحتويات

1. [تخطيط شاشة الإعدادات](#تخطيط-شاشة-الإعدادات)
2. [تبويب الإعدادات العامة](#تبويب-الإعدادات-العامة)
3. [لوحة إدارة المستخدمين](#لوحة-إدارة-المستخدمين)
4. [لوحة حول](#لوحة-حول)
5. [لوحة الأدوات المتقدّمة](#لوحة-الأدوات-المتقدّمة)
6. [لوحة فحص التحديثات](#لوحة-فحص-التحديثات)
7. [تصفية بيانات التجربة قبل الانطلاق](#تصفية-بيانات-التجربة-قبل-الانطلاق)
8. [جدول الإعدادات الكامل](#جدول-الإعدادات-الكامل)
9. [غير مؤكد](#غير-مؤكد)

## تخطيط شاشة الإعدادات

لا يمكن الوصول إلى `SettingsScreen` (`derby/features/settings/settings_screen.py`)
إلا عبر عنصر `"settings"` في الشريط الجانبي، المحجوب بواسطة
`permissions.can_access_settings` (خاص بالمالك فقط، انظر
`02-users-permissions.md`). وهي `QTabWidget` بسبع تبويبات، كل منها
عنصر واجهة مستقل يُنشأ مباشرة داخل `SettingsScreen.__init__`
(`settings_screen.py:58-75`):

| التبويب (التسمية بالعربية) | العنصر | ملف المصدر |
|---|---|---|
| `ar.SETTINGS_TAB_GENERAL` | `GeneralSettingsForm` | `general_settings_form.py` |
| `ar.SETTINGS_TAB_USERS` | `UsersManagementWidget` | `users_management.py` |
| `ar.SETTINGS_TAB_UPDATES` | `UpdateCheckPanel` | `update_check_panel.py` |
| `ar.CLOSING_SETTINGS_TAB` | `BackupClosingPanel` | `derby/features/closing/backup_closing_panel.py` (لم تُقرأ مجددًا لهذا المستند؛ تملك `whatsapp_number`، `backup_folder_primary/secondary`، `closing_enabled`، `backup_keep_count`) |
| `ar.SETTINGS_TAB_EXTRAS` | `_ExtrasPanel` (تجمع `DiscountPresetsPanel` + `AlertsSettingsPanel`) | معرّفة ضمن `settings_screen.py:24-46`، وتُفوّض إلى `derby/features/pos/discount_presets_panel.py` و `derby/features/dashboard/alerts_settings_panel.py` |
| `ar.SETTINGS_TAB_ABOUT` | `AboutPanel` | `about_panel.py` |
| `ar.SETTINGS_TAB_ADVANCED` | `AdvancedToolsPanel` | `advanced_tools_panel.py` |

إشارة `GeneralSettingsForm.saved` مربوطة بـ `UpdateCheckPanel.reload`
(`settings_screen.py:66`)، لذا فحفظ الإعدادات العامة يعيد أيضًا ضبط
زر/حالة لوحة فحص التحديثات إلى وضعها الأولي.

`_ExtrasPanel` هي تبويب واحد عمدًا، لا تبويبين، "حتى لا يكبر شريط
تبويبات الإعدادات عن الحد الذي يتسع له عرض النافذة الأدنى للتطبيق
(1024 بكسل)" حسب توثيقها الخاص — ولم تُقرأ لوحتا قوالب الخصم والتنبيهات
بالكامل لهذا المستند (خارج نطاق قائمة ملفات المهمة) ويتم وصفهما هنا
فقط بالاسم.

## تبويب الإعدادات العامة

`GeneralSettingsForm` (`derby/features/settings/general_settings_form.py`)
هو `QFormLayout` من عشرة حقول بالإضافة إلى مفتاح تبديل فوري واحد
(وزرّي "تجربة الصوت"/"إيقاف" اللذين يعملان فورًا ولا يحفظان أي إعداد —
انظر أدناه). وتشترك الحقول العشرة في زر "حفظ" واحد؛ أما مربع اختيار
وضع ملء الشاشة فيُحفظ فورًا عند التبديل، بشكل مستقل عن ذلك الزر.

| الحقل (التسمية) | مفتاح الإعداد | عنصر التحكّم | المدى/الصيغة | الافتراضي |
|---|---|---|---|---|
| `SETTINGS_CAFE_NAME_LABEL` | `cafe_name` | `QLineEdit` | نص حر | `""` |
| `SETTINGS_CLOSE_TIME_LABEL` | `business_close_time` | `QLineEdit`، النص الإيضاحي `23:59` | `HH:MM`، يتم التحقق منه بواسطة `_CLOSE_TIME_PATTERN = r"^([01]\d|2[0-3]):([0-5]\d)$"` (`general_settings_form.py:24`) | `"23:59"` |
| `SETTINGS_PS_MIN_MINUTES_LABEL` | `ps_min_minutes` | `QSpinBox` | 1–180 | `"30"` |
| `SETTINGS_ROUNDING_STEP_LABEL` | `rounding_step_egp` | `QSpinBox` | 1–100 | `"5"` |
| `SETTINGS_PS_ALARM_SOUND_LABEL` | `ps_alarm_sound_enabled` | `QCheckBox` (صوت منبّه الدفع المقدم لبلايستيشن، الجزء D) | `"1"`/`"0"` | `"1"` |
| `SETTINGS_PS_PREWARN_MINUTES_LABEL` | `ps_prewarn_minutes` | `QSpinBox` | 0–60 (القيمة `0` تُعطِّل التنبيه المسبق) | `"5"` |
| `SETTINGS_PS_ALARM_REPEAT_SECONDS_LABEL` | `ps_alarm_repeat_seconds` | `QSpinBox` | 3–120 | `"10"` |
| `SETTINGS_PS_ALARM_SOUND_FILE_LABEL` | `ps_alarm_sound` | `QComboBox` (انظر [ملف صوت منبّه الدفع المقدم](#ملف-صوت-منبه-الدفع-المقدم) أدناه) | أحد مفاتيح `ps_alarm_catalog.list_all_sounds()`، أو `""` | `""` (يُحلّ إلى `ps_alarm_catalog.default_sound_key()` عند الاستخدام) |
| `SETTINGS_PS_ALARM_VOLUME_LABEL` | `ps_alarm_volume` | `QSpinBox` | 0–100 | `"100"` |
| `SETTINGS_AUTO_LOCK_LABEL` | `auto_lock_minutes` | `QSpinBox` | 1–120 | `"10"` |
| `SETTINGS_FULLSCREEN_LABEL` | `window_fullscreen` | `QCheckBox`، يُحفظ ويُبث عند التبديل، **غير** محكوم بزر الحفظ | `"1"`/`"0"` | غير موجود في `DEFAULTS`؛ يُقرأ كـ `"0"` عبر احتياطي `.get(...) == "1"` |

كل الحقول العشرة غير الفورية — بما فيها الحقول الخمسة الخاصة بمنبّه
الدفع المقدم لبلايستيشن (`ps_alarm_sound_enabled`،
`ps_prewarn_minutes`، `ps_alarm_repeat_seconds`، `ps_alarm_sound`،
`ps_alarm_volume`) — **مخصّصة للمالك فقط**، كبقية حقول هذا التبويب:
فشاشة `SettingsScreen` كاملة (وبالتالي كل تبويب عليها) لا يُصَل إليها
إلا عبر `permissions.can_access_settings` (خاصة بالمالك فقط — انظر
[تخطيط شاشة الإعدادات](#تخطيط-شاشة-الإعدادات) أعلاه و
`02-users-permissions.md`)؛ لا يوجد فحص صلاحية أدق مستقل خاص بهذه
الحقول تحديدًا.

خطوات `_on_save` (`general_settings_form.py:202-236`):
1. يتحقّق من `business_close_time` مقابل `_CLOSE_TIME_PATTERN`؛ وعند
   الفشل يعرض `ar.SETTINGS_ERROR_INVALID_TIME` ولا يحفظ شيئًا.
2. يأخذ لقطة من `settings_repo.get_all` كـ `before`، ويكتب المفاتيح
   العشرة جميعها عبر `settings_repo.set_value`، ثم يعيد قراءتها كـ
   `after`.
3. يُقارن فقط المفاتيح العشرة في `_AUDITED_KEYS`
   (`general_settings_form.py:25-36` — `cafe_name`،
   `business_close_time`، `ps_min_minutes`، `rounding_step_egp`،
   `auto_lock_minutes`، `ps_alarm_sound_enabled`، `ps_prewarn_minutes`،
   `ps_alarm_repeat_seconds`، `ps_alarm_sound`، `ps_alarm_volume`؛
   **وليس** `window_fullscreen`، التي لا تُدقَّق في أي مكان) وإذا
   تغيّر أي منها، يستدعي `audit_service.log(conn, "settings_changed",
   user=user, entity_type="settings", details=changed)` مع أزواج
   القيم قبل/بعد.
4. إن تغيَّر أي مفتاح يبدأ بـ `ps_alarm_` أو يساوي
   `ps_prewarn_minutes`، يستدعي أيضًا `bus.notify()` مباشرة
   (`general_settings_form.py:228-233`) — مُجدوِل الدفع المقدم في
   `AppController` (ملف `app.py`) لا يعيد قراءة هذه المفاتيح الخمسة
   إلا عند `bus.changed`/الإقلاع، أبدًا في نبضته الخاصة كل ثانية (انظر
   `13-background-timers.md`)، فهذا يُنبّهه فورًا بدل انتظار أول كتابة
   تالية غير متعلقة في بلايستيشن.
5. يُبثّ إشارة `saved` (التي تُحرّك أيضًا `UpdateCheckPanel.reload`).

#### ملف صوت منبّه الدفع المقدم

`ps_alarm_sound` و `ps_alarm_volume` (الترحيل 0021) يستبدلان ما كان
مجرد `winsound.MessageBeep` بسيطًا لمنبّه انتهاء الدفع المقدم
لبلايستيشن بملف صوت حقيقي يختاره المالك ويُشغَّل عبر Windows MCI —
انظر `derby/features/playstation/ps_alarm_sound.py` وقسم مُجدوِل
منبّه الدفع المقدم في `13-background-timers.md` لآليات التشغيل. في
هذا التبويب:

- قائمة `QComboBox` (`_ps_alarm_sound_combo`) تسرد كل صوت يجده
  `ps_alarm_catalog.list_all_sounds()` — الملفات المرفقة تحت
  `assets/alarm/` بالإضافة إلى أي ملف استوردَه المالك من قبل — بالاسم
  المعروض، وبيانات كل عنصر هي مفتاحه الثابت `key`، متبوعة بعنصر إضافي
  واحد، `ar.SETTINGS_PS_ALARM_SOUND_BROWSE_OPTION` ("تصفّح...").
- اختيار "تصفّح..." يفتح `QFileDialog.getOpenFileName` أصليًا
  (`ps_alarm_catalog.FILE_DIALOG_FILTER`)؛ عند اختيار ملف،
  `ps_alarm_catalog.import_custom_sound(file_path)` **تنسخه إلى
  `%APPDATA%\Derby\alarms`** (بحيث يبقى حتى لو اختفى الملف الأصلي/فلاشة
  USB)، وتُعاد تعبئة القائمة مع تحديد الملف الجديد؛ وإذا فشلت عملية
  النسخ بخطأ `OSError`، تُعرض `ar.SETTINGS_PS_ALARM_SOUND_IMPORT_ERROR`
  ويُعاد الاختيار السابق بدل حفظ مرجع معطوب.
- `ps_alarm_volume` (0–100، `QSpinBox`) هو مقياس الصوت الخاص بـ MCI
  نفسه، يُطبَّق عبر أمرها `setaudio ... volume to ...` — ويخبر ملصق
  التلميح أسفله، `ar.SETTINGS_PS_ALARM_VOLUME_HINT`، المالك بأن
  **مستوى صوت ويندوز نفسه على الجهاز يؤثّر أيضًا على شدة صوت المنبّه
  الفعلية** (هذا الإعداد لا يتجاوزه أو يُلغيه).
- "تجربة الصوت" (`SETTINGS_PS_ALARM_TEST_SOUND_BUTTON`) تستدعي
  `ps_alarm_sound.play_alarm(...)` بالصوت والمستوى المُحدَّدين حاليًا
  (وليس بالضرورة المحفوظين بعد) — تتيح للمالك سماع اختياره قبل تثبيته
  بزر "حفظ".
- "إيقاف" (`SETTINGS_PS_ALARM_STOP_SOUND_BUTTON`) تستدعي
  `ps_alarm_sound.stop()` — توقف أي صوت قيد التشغيل حاليًا، بشكل مطابق
  للإيقاف الذي يُستدعى عند تأكيد/إيقاف/تمديد/تحويل منبّه دفع مقدم قيد
  التشغيل أو عند إغلاق التطبيق.
- لا يكتب أي من زرّي التجربة/الإيقاف إلى `settings_repo` ولا يتطلّب
  الضغط على "حفظ" — يتحكّمان مباشرة في وحدة التشغيل الحية فقط.

لم يتم عمدًا وضع `whatsapp_number` ومجلدي النسخ الاحتياطي على هذا
التبويب — يوضّح توثيق/تعليق الوحدة أنهما يعيشان على تبويب "النسخ
الاحتياطي والإقفال" (`CLOSING_SETTINGS_TAB`) بدلًا من ذلك، "الذي يحتوي
على تحقّق أغنى (تلميح رقم مصري، تحذير القرص نفسه، أزرار اختبار المجلد)
— وتحريرهما في مكانين سيكون مُربكًا"
(`general_settings_form.py:64-67`).

أين تُقرأ كل إعدادات التبويب العام فعليًا في باقي التطبيق (عبر بحث
مواقع استدعاء `settings_repo.get(...)`):

- **`cafe_name`** — تُقرأ على الفواتير (`pos/invoice_dialog.py:39`)،
  ورأس النافذة الرئيسية (`shell/main_window.py:65`)، ونصوص تقارير
  واتساب (`closing/closures_list_dialog.py:106`،
  `customers/customers_screen.py:195`،
  `inventory/reorder_list_dialog.py:71`،
  `reports/reports_screen.py:390`)، و `backup_closing_panel.py:272`.
- **`business_close_time`** — حد اليوم التجاري الذي تعتمد عليه خدمات
  `business_date.py`: `closing_service.py:40`،
  `customer_service.py:43`، `alerts_service.py:44`،
  `attendance_service.py:21`، `expenses_service.py:35`،
  `stock_service.py:44`، `orders_service.py:57`،
  `sales_log_screen.py:62`، `report_service.py:133`،
  `shift_service.py:47` — أي أن تقريبًا كل ميزة تحتاج إلى معرفة "لأي
  يوم تجاري ينتمي هذا الطابع الزمني" تقرأ هذا الإعداد بشكل مستقل.
- **`ps_min_minutes`** — الحد الأدنى للمدة القابلة للفوترة في جلسة
  البلايستيشن، تُقرأ في `playstation/ps_service.py:29`.
- **`rounding_step_egp`** — خطوة التقريب لكل سطر جلسة بلايستيشن (انظر
  قاعدة تسعير البلايستيشن في CLAUDE.md)، تُقرأ في
  `playstation/ps_service.py:33` (تُضرب في 100 لتحويلها إلى قروش).
- **`ps_alarm_sound_enabled`** / **`ps_prewarn_minutes`** /
  **`ps_alarm_repeat_seconds`** / **`ps_alarm_sound`** /
  **`ps_alarm_volume`** — تُقرأ الخمسة معًا فقط من دالة
  `app.py`'s `AppController._refresh_prepaid_cache`
  (`app.py:209-227`)، التي تُخزِّنها لمُجدوِلها الخاص بمنبّه الدفع
  المقدم كل ثانية بحيث لا تعيد نبضة ذلك المُجدوِل قراءة
  `settings_repo` أبدًا (انظر قسم الدفع المقدم في
  `04-playstation.md` و `13-background-timers.md`). يُحلّ
  `ps_alarm_sound` هناك أيضًا إلى مسار ملف فعلي
  (`ps_alarm_catalog.resolve_sound_path`، مع احتياطي
  `default_sound_key()` إن كان فاضيًا)، فلا تتعامل النبضة نفسها إلا مع
  `Path`/`int` عادية، أبدًا مع مفتاح الإعداد. لا تتحدَّث هذه الذاكرة
  المؤقتة (وبالتالي القيم الخمس كما يراها المُجدوِل العامل) إلا عند
  `bus.changed`/إقلاع التطبيق — واستدعاء `bus.notify()` الصريح من
  `_on_save` لأي مفتاح يبدأ بـ `ps_alarm_` أو `ps_prewarn_minutes`
  (انظر أعلاه) هو ما يجعل تغييرًا محفوظًا يسري فورًا بدل انتظار أول
  كتابة تالية غير متعلقة في بلايستيشن.
- **`auto_lock_minutes`** — مهلة القفل بسبب الخمول، تُقرأ مرة واحدة عند
  بدء تشغيل الهيكل العام إلى
  `self._idle_timer.set_timeout_minutes(...)`
  (`shell/main_window.py:107`) — تغييرها من شاشة الإعدادات لا يبدو أنه
  يعيد دفع القيمة الجديدة إلى نسخة `_idle_timer` التي تعمل فعلًا من هذا
  الموقع وحده؛ انظر [غير مؤكد](#غير-مؤكد).
- **`window_fullscreen`** — تُقرأ عند قرارات وضع النافذة في
  `shell/main_window.py:233` و `:240` (دوال من نوع
  `apply_window_mode`)، وتُطبَّق فورًا عبر إشارة `fullscreen_toggled`
  كما تُقرأ من جديد عند كل إقلاع تالٍ.

## لوحة إدارة المستخدمين

`UsersManagementWidget` (`derby/features/settings/users_management.py`)
هي قائمة واحدة لجميع المستخدمين (النشطين وغير النشطين) بالإضافة إلى
صفَّي إجراءات ظاهرين دائمًا؛ ولا توجد نوافذ حوار منبثقة ("خالية من
النوافذ المنبثقة عمدًا... للحفاظ على بساطة العنصر وتجنّب حالات الحافة
الإضافية للنوافذ المنبثقة على أنظمة ويندوز الأقدم"،
`users_management.py:3-5`).

| الزر | المعالِج | ما يفعله | الضوابط | إجراء التدقيق |
|---|---|---|---|---|
| إضافة (`USERS_ADD_BUTTON`) | `_on_add_user` | ينشئ مستخدمًا بالاسم، والدور (`QComboBox`: كاشير أو مالك)، والرقم السري، وتأكيد الرقم السري | الاسم مطلوب؛ يجب أن يحقّق الرقم السري `is_valid_pin_format` (4–6 أرقام)؛ يجب أن يطابق الرقم السري حقل التأكيد؛ يجب ألا يكون الرقم السري مستخدمًا بالفعل من قِبل مستخدم **نشط** آخر (`users_repo.is_pin_in_use`) | `"user_created"`، INFO، `details={"name","role"}` |
| تعديل الاسم (`USERS_RENAME_BUTTON`) | `_on_rename` | يُعيد تسمية المستخدم المحدد | الاسم مطلوب | `"user_renamed"`، INFO، `details={"before","after"}` |
| تغيير الرقم السري (`USERS_CHANGE_PIN_BUTTON`) | `_on_change_pin` | يعيد تجزئة الرقم السري للمستخدم المحدد بملح جديد (`users_repo.change_pin`) | فحص الصيغة، تطابق التأكيد، عدم الاستخدام بالفعل من قِبل مستخدم نشط آخر (باستثناء نفسه) | `"user_pin_changed"`، WARNING، بلا `details` (الرقم السري لا يُسجَّل أبدًا) |
| تعطيل/تفعيل (`USERS_DEACTIVATE_BUTTON`/`USERS_REACTIVATE_BUTTON`، يتبدّل حسب الحالة) | `_on_toggle_active` | التعطيل: يضبط `is_active=0`. التفعيل: يضبط `is_active=1` | **لا يمكن تعطيل نفسك** (`USERS_ERROR_CANNOT_DEACTIVATE_SELF`) ولا **آخر مالك نشط** (فحص `users_repo.count_active_owners(conn) <= 1`، `USERS_ERROR_CANNOT_DEACTIVATE_LAST_OWNER`) | `"user_deactivated"` (WARNING) أو `"user_reactivated"` (INFO) |

لا يوجد إجراء "حذف مستخدم" في أي مكان — فقط تعطيل/تفعيل، بما يتوافق مع
نمط "لا حذف تلقائي، أبدًا" الأوسع في CLAUDE.md والمُشاهَد في مواضع أخرى
(مثل معاملة `go_live_cleanup_service.py` لـ `audit_log`). ومحدِّد الدور
يعرض فقط الدورين من `users_repo.ROLE_CASHIER`/`ROLE_OWNER`؛ ولا يوجد
إجراء "تغيير الدور" لمستخدم موجود (لا يمكن تحرير دور مستخدم موجود من
هذه الشاشة — فقط الاسم والرقم السري).

## لوحة حول

`AboutPanel` (`derby/features/settings/about_panel.py`) هي عرض للقراءة
فقط: الشعار، اسم التطبيق، `derby.__version__`، مسار مجلد البيانات
المحلول (`paths.app_data_dir()`)، ونص ترخيص ثابت
(`ar.ABOUT_LICENSES_TEXT`). وإجراؤها الوحيد، "فتح مجلد السجلات"، يستدعي
`error_log.log_dir()`، ويُنشئه إذا كان غائبًا، ويفتحه بواسطة
`os.startfile` — المسموح به صراحة بموجب سياسة الشبكة في CLAUDE.md بصفته
فتحًا لمجلد محلي، لا طلب شبكة (`about_panel.py:1-7, 64-68`).

## لوحة الأدوات المتقدّمة

تحتوي `AdvancedToolsPanel` (`derby/features/settings/advanced_tools_panel.py`)
حاليًا على إجراء واحد فقط: زر بتصميم "خطر" يفتح `GoLiveCleanupDialog`
بشكل منبثق؛ وعند `QDialog.Accepted` يعرض `result_message` الخاص
بالحوار (مسار النسخة الاحتياطية) في تسمية حالة. انظر
[تصفية بيانات التجربة قبل الانطلاق](#تصفية-بيانات-التجربة-قبل-الانطلاق)
أدناه.

## لوحة فحص التحديثات

`UpdateCheckPanel` (`derby/features/settings/update_check_panel.py`) هي
واجهة طلب الشبكة الوحيد المسموح به في Derby. يتعمّد هذا المستند أن
يكون مختصرًا بشأنها — فآليات الشبكة (صيغة البيان، معالجة فشل
SSL/الاتصال، التحقق من التجزئة) تخص مستند ميزة التحديثات، لا هذا
المستند. باختصار: زر "فحص التحديثات" يبدأ عملية غير متزامنة
`UpdateCheckWorker` ضد `DEFAULT_UPDATE_MANIFEST_URL`؛ ويُفيد النجاح إما
بأن التطبيق محدَّث أو بعرض الإصدار الجديد/الملاحظات/قيمة SHA-256 وزر
"فتح صفحة التنزيل" (فقط إذا وافقت `is_allowed_download_url` على الخادم
المستضيف)؛ ويُصنَّف الفشل في واحدة من ثلاث فئات (غير متصل/خطأ
SSL/استجابة غير صالحة). ويُسجَّل كل ناتج عبر `audit_repo.log(conn,
"update_check", details=...)` مباشرة (لا عبر `audit_service`).

## تصفية بيانات التجربة قبل الانطلاق

يُنفّذ `GoLiveCleanupDialog` (`derby/features/settings/go_live_cleanup_dialog.py`)
+ `go_live_cleanup_service.run_cleanup`
(`derby/features/settings/go_live_cleanup_service.py`) ميزة "تصفية
بيانات التجربة" — محو لمرة واحدة، بموافقة المالك، لبيانات التشغيل
التجريبية/الاختبارية قبل انطلاق المقهى فعليًا.

**ما يتم محوه** (`_TABLES_IN_DELETE_ORDER`، من الأبناء إلى الآباء بسبب
`PRAGMA foreign_keys=ON` بالإضافة إلى `PRAGMA defer_foreign_keys=ON`
للعمود ذاتي الإشارة `expenses.replaced_by_id`): `order_item_addons`،
`ps_sessions`، `order_items`، `orders`، `supplies`، `expenses`،
`day_closures`، `backup_log`. ويُعاد ضبط `settings.next_invoice_no`
إلى `"1"`.

**ما يبقى**: المستخدمون، الإعدادات، المنيو (الفئات/المنتجات/الإضافات/
الصور)، أجهزة البلايستيشن وأسعارها، الطاولات، فئات المصروفات والقوالب
المتكررة، و — عمدًا، منذ المرحلة 11 — **سجل التدقيق**، الذي هو قابل
للإضافة فقط (يرفض مُشغّل في قاعدة البيانات أي UPDATE/DELETE، الترحيل
0012) ولا يُمحى أبدًا حتى وإن كانت كل إصدارة سابقة للمرحلة 11 تمحوه؛
ويصف توثيق الوحدة ذلك بأنه تطبيق لمبدأ "لا حذف تلقائي، أبدًا" هنا
أيضًا، لا على عمليات الأعمال العادية فقط
(`go_live_cleanup_service.py:9-16`).

**الضوابط الاحترازية، تُفحص بترتيب صارم، ولا يُحذف أي شيء إلا بعد نجاح
الثلاثة** (`go_live_cleanup_service.py:17-21, 54-71`):
1. الرقم السري للمالك، عبر `owner_approval.verify_owner_pin` — يُثير
   `WrongApprovalPinError` أو `ApprovalLockedOutError` (يشترك في قفل
   الموافقة بالرقم السري من `derby/features/pos/owner_approval.py`،
   وهي آلية مختلفة عن قفل تسجيل الدخول).
2. كلمة تأكيد مكتوبة، يجب أن تطابق تمامًا `CONFIRMATION_WORD =
   "تصفية"` — تُثير `ConfirmationWordMismatchError` إذا لم تتطابق.
3. نسخة احتياطية **مُتحقَّق منها** قبل التصفية عبر
   `backup_service.verified_pre_cleanup_backup(conn, db_path,
   backup_dir, now)` — تُثير `BackupError` إذا تعذّر أخذ النسخة
   الاحتياطية أو فشل التحقق منها. ولا تعمل حلقة الحذف إلا بعد نجاح هذه
   الخطوة.

عند النجاح: يُكتب سجل تدقيق `"go_live_cleanup"` (عبر `audit_repo.log`
مباشرة) مع مسار النسخة الاحتياطية وعدد صفوف كل جدول قبل الحذف (بما في
ذلك `audit_log_before_cleanup`، عدد صفوف سجل التدقيق غير المُمسوس، من
أجل سجلّ المالك) — `go_live_cleanup_service.py:83-86`. وعند أي استثناء
خلال حلقة الحذف، يُستدعى `conn.rollback()` ويُعاد إثارة الاستثناء
(`:87-89`).

ويُحوِّل مربع الحوار (`GoLiveCleanupDialog._on_confirm`) كل استثناء إلى
تسمية خطأ بالعربية ولا يستدعي الخدمة مرة ثانية ضمن نفس النقرة؛ ومجلد
النسخ الاحتياطي الممرَّر هو
`settings_repo.get(conn, "backup_folder_primary") or default_backup_dir()`
(`go_live_cleanup_dialog.py:60-61`).

## جدول الإعدادات الكامل

كل مفتاح في `settings_repo.DEFAULTS`
(`derby/core/db/settings_repo.py:16-56`)، وقيمته الافتراضية، وأين
يُضبط/يُقرأ. خلوّ خانة "يُضبط عبر الواجهة" يعني أنه لا يوجد له محرِّر
مُعرَض على التبويب العام (إما يُحرَّر على تبويب آخر، لم يُقرأ مجددًا
لهذا المستند، أو غير مُعرَض في الواجهة على الإطلاق).

| المفتاح | الافتراضي | يُضبط عبر الواجهة | القرّاء الأساسيون (نتائج البحث) |
|---|---|---|---|
| `cafe_name` | `""` | التبويب العام | الفواتير، الرأس، عناوين تقارير واتساب — انظر [تبويب الإعدادات العامة](#تبويب-الإعدادات-العامة) |
| `business_close_time` | `"23:59"` | التبويب العام | حد اليوم التجاري عبر معظم الميزات — انظر أعلاه |
| `ps_min_minutes` | `"30"` | التبويب العام | `playstation/ps_service.py:29` |
| `rounding_step_egp` | `"5"` | التبويب العام | `playstation/ps_service.py:33` |
| `ps_long_session_hours` | `"6"` | ليس على التبويب العام؛ لم يُعثر على محرِّر في الملفات المقروءة لهذا المستند | `playstation/ps_service.py:37` (يُحوَّل إلى ثوانٍ: `* 3600`) |
| `ps_alarm_sound_enabled` | `"1"` | التبويب العام | `app.py:220` (`AppController._refresh_prepaid_cache`) — انظر [تبويب الإعدادات العامة](#تبويب-الإعدادات-العامة) |
| `ps_prewarn_minutes` | `"5"` | التبويب العام | `app.py:221`، وأيضًا `ps_prepaid_dialog.py` (`ps_service.min_minutes`/المعاينة، قراءة غير متعلقة) |
| `ps_alarm_repeat_seconds` | `"10"` | التبويب العام | `app.py:222` |
| `ps_alarm_sound` | `""` (يُحلّ إلى `ps_alarm_catalog.default_sound_key()` عند الاستخدام، الترحيل 0021) | التبويب العام (`QComboBox` + مُنتقي ملف "تصفّح...") | `app.py` (`AppController._refresh_prepaid_cache`، يُحلّ إلى مسار ملف عبر `ps_alarm_catalog.resolve_sound_path`)؛ `general_settings_form.py` (زر تجربة الصوت) |
| `ps_alarm_volume` | `"100"` (الترحيل 0021) | التبويب العام (`QSpinBox`، 0–100) | `app.py` (`AppController._refresh_prepaid_cache`)؛ `general_settings_form.py` (زر تجربة الصوت) |
| `ps_prepaid_last_mode` | `"single"` | ليس على التبويب العام — يُضبط برمجيًا من `ps_prepaid_dialog.py` نفسه (يتذكّر آخر وضع مُستخدَم، لا يُعرَض أبدًا كحقل قابل للتحرير) | `ps_prepaid_dialog.py` (يُقرأ عند فتح الحوار، ويُكتب عند التأكيد) |
| `whatsapp_number` | `""` | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `closing/closing_banner.py:95`، `customers/customers_screen.py` (عبر تسليم واتساب)، `supplies/supplies_screen.py:258` |
| `backup_folder_primary` | يُحلّ بتكاسل إلى `default_backup_dir()` عند `ensure_defaults()`، وليس نصًا ثابتًا | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `app.py:222`، `closing/closures_list_dialog.py:107`، `go_live_cleanup_dialog.py:61` |
| `backup_folder_secondary` | `""` | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `closing/closures_list_dialog.py:108`، `dashboard/alerts_service.py:94` |
| `auto_lock_minutes` | `"10"` | التبويب العام | `shell/main_window.py:107` (مهلة القفل بسبب الخمول) |
| `update_manifest_url` | `DEFAULT_UPDATE_MANIFEST_URL` (من `derby.core.updates.version_logic`) | غير مُعرَض في واجهة الإعدادات (نقطة تجاوز داخلية/للتطوير) | تستخدم `update_check_panel.py` الثابت الخاص بالوحدة مباشرة بدلًا من إعادة قراءة هذا المفتاح في المسارات التي شوهدت |
| `login_failed_attempts` | `"0"` | غير قابل للتحرير من المستخدم | `lockout.py` (عداد قفل تسجيل الدخول) |
| `login_locked_until_utc` | `""` | غير قابل للتحرير من المستخدم | `lockout.py` |
| `closing_enabled` | `"1"` | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `closing_service.py` (لم تُقرأ بالكامل لهذا المستند) |
| `backup_keep_count` | `"30"` | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `closing/closures_list_dialog.py:109` |
| `whatsapp_method` | يُحلّ بتكاسل عبر `default_whatsapp_method()` (يعتمد على إصدار ويندوز: لا يوجد WhatsApp Desktop على ويندوز 7)، ويُعاد حلّه فقط عند أول تشغيل حقيقي بحيث لا يُلغى أي تغيير لاحق من المالك | تبويب الإقفال/النسخ الاحتياطي (لم يُقرأ مجددًا) | `closing/closing_banner.py:92`، `customers/customers_screen.py:197`، `supplies/supplies_screen.py:257` |
| `last_exit_backup_utc` | `""` | غير قابل للتحرير من المستخدم | لم يُعثر على قراءته خارج `settings_repo`/داخليات الإقفال في هذا البحث |
| `app_first_run_date` | `""` | غير قابل للتحرير من المستخدم؛ يُضبط بواسطة `closing_service.ensure_first_run_date` (حسب تعليق `settings_repo.py`) | `closing_service.py:62,77`؛ ويتحكّم أيضًا في إعادة حلّ `whatsapp_method` لمرة واحدة ضمن `ensure_defaults` |
| `window_fullscreen` | ليس في `DEFAULTS` (يُقرأ باحتياطي `"0"`) | مربع اختيار على التبويب العام، يُحفظ فورًا عند التبديل | `shell/main_window.py:233,240` |
| `cashiers_may_sell_on_credit` | `"1"` (يُدرَج بواسطة ترحيل، `derby/core/db/migrations.py:987`، وليس في `settings_repo.DEFAULTS`) | لم يُعثر على تعريضه في أي تبويب إعدادات مقروء لهذا المستند | `customers/customer_service.py:130` (فحص دور مضمَّن، متجاوزًا `permissions.sell_on_credit` — انظر `02-users-permissions.md`) |
| `next_invoice_no` | ليس في `DEFAULTS` (تُدار في مكان آخر، مثل ترقيم الفواتير) | غير قابل للتحرير من المستخدم | يُعاد ضبطه إلى `"1"` بواسطة `go_live_cleanup_service.py:82` |

## غير مؤكد

- يُقرأ `window_fullscreen` باحتياطي `settings_repo.get(...,
  "window_fullscreen", "0")` بدلًا من أن يظهر في `DEFAULTS`؛ غير مؤكد
  إن كان ذلك مقصودًا (تفضيل عرض، لا بيانات أعمال "حقيقية") أم سهو
  بالنسبة لبقية الإعدادات المُهيّأة مسبقًا جميعها.
- تُقرأ `auto_lock_minutes` في مؤقّت الخمول مرة واحدة فقط عند
  `MainWindow.__init__` (`shell/main_window.py:107`)؛ لم يتتبّع هذا
  المستند ما إذا كانت `GeneralSettingsForm.saved` (أو أي إشارة أخرى)
  تتسبب في إعادة تطبيق `main_window.py` لقيمة مُغيَّرة على نسخة
  `_idle_timer` التي تعمل فعلًا دون إعادة تشغيل التطبيق — غير مؤكد.
- لا يوجد محرِّر لـ `ps_long_session_hours` في ملفات الإعدادات المقروءة
  لهذا المستند؛ غير مؤكد إن كان قابلًا للتحرير من قِبل المالك عبر شاشة
  أخرى (مثل لوحة إعدادات خاصة بالبلايستيشن) خارج نطاق هذا المستند، أو
  أنه مخصّص للتهيئة فقط (يُحرَّر فقط بوصول مباشر لقاعدة البيانات/الدعم
  الفني).
- **`cashiers_may_sell_on_credit` لا يوجد له محرِّر في أي مكان بالتطبيق**
  (مؤكَّد بفحص (grep) شامل لـ `derby/features/settings/` و
  `derby/features/customers/` — صفر إشارات في الواجهة) — مخصّص للتهيئة
  فقط حاليًا، يُغيَّر فقط بوصول مباشر لقاعدة البيانات.
- يوجد `update_manifest_url` كمفتاح إعداد له قيمة افتراضية، لكنه
  **مؤكَّد أنه لا يُقرَأ أبدًا** من `update_check_panel.py` (ولا من
  `update_check.py` نفسها) — تستخدم اللوحة دائمًا الثابت
  `DEFAULT_UPDATE_MANIFEST_URL` الخاص بالوحدة مباشرة؛ انظر
  `11-network-updates.md` §1.
- تبويب الإقفال/النسخ الاحتياطي (`backup_closing_panel.py`) ولوحتا
  تبويب الإضافات (`discount_presets_panel.py`،
  `alerts_settings_panel.py`) كانا خارج قائمة القراءة المطلوبة لهذه
  المهمة، ويُوصفان هنا فقط بالاسم/التوقيع من سياق البحث — إعدادات
  مفاتيحها الخاصة (`whatsapp_number`،
  `backup_folder_primary/secondary`، `closing_enabled`،
  `backup_keep_count`، `whatsapp_method`، وأي إعدادات خاصة بقوالب
  الخصم/التنبيهات) مذكورة في الجدول أعلاه من أدلة البحث فقط، لا من
  قراءة تلك الملفات مباشرة.
