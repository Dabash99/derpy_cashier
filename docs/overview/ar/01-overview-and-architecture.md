# ديربي — نظرة عامة والبنية المعمارية

## جدول المحتويات

1. [ما هو ديربي](#ما-هو-ديربي)
2. [حزمة التقنيات والإصدار الحالي](#حزمة-التقنيات-والإصدار-الحالي)
3. [البنية العامة للمستوى الأعلى](#البنية-العامة-للمستوى-الأعلى)
4. [نقطة الدخول](#نقطة-الدخول)
5. [تسلسل الإقلاع، خطوة بخطوة](#تسلسل-الإقلاع-خطوة-بخطوة)
6. [مخطط تسلسل الإقلاع](#مخطط-تسلسل-الإقلاع)
7. [غير مؤكد](#غير-مؤكد)

## ما هو ديربي

ديربي هو تطبيق نقطة بيع (POS) لسطح مكتب ويندوز، مبني من الصفر بلغة
Python، لمقهى واحد ("ديربي") في المنوفية، مصر، يحتوي أيضًا على ركن
بلايستيشن. الواجهة بالكامل عربية ومن اليمين لليسار، والتطبيق يعمل بلا
اتصال بالإنترنت بشكل كامل باستثناء زر واحد يدوي اسمه "فحص التحديثات"
وعملية تسليم يدوية لواتساب يبدأها المستخدم، ويجب أن يعمل دون أي تعديل
على كل من Windows 7 SP1 64-bit و Windows 10 64-bit من نفس قاعدة الكود
(راجع `d:\derpy_cashier\CLAUDE.md`).

## حزمة التقنيات والإصدار الحالي

| العنصر | القيمة | المصدر |
|---|---|---|
| الإصدار الحالي | `1.2.0` | `derby/__init__.py:__version__` |
| آخر بيان إصدار منشور | `1.2.0` | `release/version.json` |
| اللغة | Python 3.8.x، 64-bit فقط على مستوى اللغة؛ الملف التنفيذي المُوزَّع هو 32-bit (راجع `docs/overview/en/15-build-distribution.md`) | قيد CLAUDE.md رقم 3 |
| مجموعة أدوات الواجهة الرسومية | PySide2 5.15.2.1 — فقط `QtCore`/`QtGui`/`QtWidgets` داخل `derby/` | قيد CLAUDE.md رقم 4 |
| قاعدة البيانات | `sqlite3` (من المكتبة القياسية)، الملف في `%APPDATA%\Derby\derby.db`، وضع WAL، والمفاتيح الخارجية مفعّلة | قسم "Database" في CLAUDE.md |
| التحزيم | PyInstaller one-dir (`derby.spec`) + Inno Setup 6 (`installer/derby.iss`) | راجع `docs/overview/en/15-build-distribution.md` |

## البنية العامة للمستوى الأعلى

| المسار | الغرض |
|---|---|
| `derby/__init__.py` | المصدر الوحيد للحقيقة بخصوص `__version__` (`derby/__init__.py:1`). |
| `derby/__main__.py` | نقطة دخول العملية (`python -m derby` / الملف المُجمَّد `Derby.exe`)؛ يوجّه إلى `--selftest` أو واجهة المستخدم الرسومية العادية. |
| `derby/app.py` | إعداد `QApplication`، تحميل الخطوط، الاتجاه من اليمين لليسار، حارس المثيل الواحد، فتح/ترحيل قاعدة البيانات، `AppController` (التوجيه من المصادقة إلى النافذة الرئيسية)، المُجدوِل كل 30 ثانية، وشبكة الأمان الخاصة بالنسخ الاحتياطي عند الخروج. |
| `derby/core/db/` | `connection.py`، `migrations.py`، وملف `*_repo.py` واحد لكل جدول/ميزة — `sqlite3` عادي، بلا ORM. |
| `derby/core/theme/` | `tokens.py` (مقياس التباعد/الانحناء/الخط/ارتفاع عناصر التحكم)، `stylesheet.py`، `fonts.py`، `icons.py`. |
| `derby/core/i18n/ar.py` | كل نصوص الواجهة العربية. |
| `derby/core/utils/` | `money.py`، `time_utils.py`، `business_date.py`، `pin_hash.py`، `single_instance.py`، `paths.py`، `resource_path.py`، `platform_info.py`، `error_log.py`، `startup_cache.py`، `win_dll_search.py`. |
| `derby/core/updates/` | `update_check.py` (منطقة الاتصال بالشبكة المسموحة الوحيدة بجانب واتساب)، `version_logic.py` (منطق تحليل/مقارنة خالص). |
| `derby/core/integrations/whatsapp.py` | الملف الآخر المسموح له بما يتعلق بالشبكة — يبني روابط `whatsapp://send?`/`https://wa.me/` ويسلّمها عبر `os.startfile`/`webbrowser.open`؛ وليس طلب HTTP مباشر بنفسه أبدًا. |
| `derby/core/selftest.py` | `python -m derby --selftest` — دليل كامل من طرف إلى طرف أن البناء يعمل، في بيئة مؤقتة معزولة. |
| `derby/core/events.py` | ناقل الإشارة المركزي "تغيّرت البيانات" ذو التأجيل (debounce) (`bus.notify()` / `bus.changed`). |
| `derby/features/` | مجلد واحد لكل ميزة: `auth/`، `settings/`، `shell/`، `menu/`، `pos/`، `tables/`، `playstation/`، `expenses/`، `reports/`، `closing/`، `supplies/`، `dashboard/`، `inventory/`، `customers/`، `shifts/`، `audit/`. |
| `assets/` | خطوط مجمّعة (Cairo + Montserrat)، مصدر الشعار، صور PNG للعلامة التجارية المولَّدة، `derby.ico`. |
| `tools/` | سكربتات مخصصة لوقت التطوير فقط: البناء، المُثبِّت، الإصدار، توليد الأيقونات/الأصول، المعاينات — لا تُشحن أو تُجمَّد أبدًا. |
| `installer/` | `derby.iss` (سكربت Inno Setup) + `version.iss` المولَّد + `redist/`. |
| `derby.spec` | ملف مواصفات PyInstaller من نوع one-dir، يُشغَّل من `tools/build.py`. |
| `release/` | `version.json` + دليل PDF (مُلتزَم بهما في المستودع)؛ `Derby-Setup-*.exe`/`SHA256SUMS.txt` (مولَّدة، ومُستثناة من git). |
| `tests/` | حزمة الاختبارات، بما فيها `tests/test_policy.py` التي تُفرض آليًّا عددًا من القيود الصارمة في CLAUDE.md. |

## نقطة الدخول

`derby/__main__.py` هو نقطة دخول العملية لكل من `python -m derby`
وملف `Derby.exe` المُجمَّد (يوجّه PyInstaller إلى هذا الملف — راجع
`derby.spec:84`). على ويندوز، وقبل استيراد أي شيء آخر، يستدعي
`ensure_win_dll_search_paths()` من `derby/core/utils/win_dll_search.py`،
لأن كلا المسارين `--selftest` والواجهة الرسومية العادية يستوردان في
النهاية PySide2، وملف `__init__.py` الخاص بـ PySide2 نفسه يستدعي
`os.add_dll_directory()` بلا شرط — وهو ما يتسبب في استثناء على جهاز
ويندوز 7 ينقصه تحديث KB2533623 إلا إذا تمت معالجته أولًا
(`derby/core/utils/win_dll_search.py:_patch_add_dll_directory`).

ثم يتفرّع بناءً على `sys.argv`:
- `--selftest` ← `derby.core.selftest.main()` (لا يتطلب `QApplication`؛
  يضبط `QT_QPA_PLATFORM=offscreen` ويعزل جميع المسارات في بيئة معزولة).
- خلاف ذلك ← `derby.app.main()`، مسار الواجهة الرسومية العادي.

## تسلسل الإقلاع، خطوة بخطوة

هذا هو الترتيب الدقيق للعمليات داخل `derby/app.py:main()` وداخل
`AppController` الذي يبنيه (`derby/app.py:49-283`):

1. **تصحيح مسار بحث DLL** (`derby/__main__.py`، قبل أي استيراد لـ
   PySide2) — حل بديل متوافق مع ويندوز 7 لـ `os.add_dll_directory`.
2. **تثبيت مُعالِج الاستثناءات العام** —
   `error_log.install_exception_hook()` (`derby/app.py:232`)، لضمان أن
   أي انهيار لاحق يُسجَّل في `%APPDATA%\Derby\logs\derby.log` ويُعرَض
   كمربّع حوار عربي ودّي بدلًا من موت صامت.
3. **تنظيف مؤقتٌ لمرّة واحدة بعد الإصدار 1.0.0** —
   `clear_cache_once_after_1_0_0_upgrade()`
   (`derby/core/utils/startup_cache.py`)؛ لا يفعل شيئًا في كل الإصدارات
   إلا في الانتقال المحدد من 1.0.0 إلى 1.1.0.
4. **هوية شريط مهام ويندوز** —
   `platform_info.set_windows_app_user_model_id("Derby.Cafe.POS")`،
   ويجب تشغيله قبل وجود أي نافذة بحيث لا يُجمِّع ويندوز هذا التطبيق
   تحت هوية `python.exe` نفسها (`derby/app.py:241`).
5. **ضبط خصائص دقة الشاشة العالية (HiDPI) قبل وجود `QApplication`** —
   `Qt.AA_EnableHighDpiScaling` / `Qt.AA_UseHighDpiPixmaps`
   (`derby/app.py:243-244`).
6. **بناء `QApplication`**، ثم ضبط اتجاه التخطيط `Qt.RightToLeft`،
   واسم التطبيق/اسم العرض/اسم المؤسسة (`derby/app.py:245-249`).
7. **تحميل الخطوط المجمَّعة** — `load_bundled_fonts()`
   (`derby/core/theme/fonts.py`) يسجّل خط Cairo (دائمًا) وخط Montserrat
   (إذا كانت ملفات الأوزان الثابتة موجودة) من `assets/fonts/` عبر
   `QFontDatabase`، وليس من الشبكة أبدًا؛ ثم يُضبَط الخط الافتراضي
   للتطبيق على Cairo بحجم 10pt.
8. **تطبيق ورقة الأنماط** — `app.setStyleSheet(build_stylesheet())`.
9. **ضبط أيقونة النافذة** من صورة PNG مُعدّة مسبقًا عبر
   `icons.icon_mark_pixmap`.
10. **فحص المثيل الواحد** — `SingleInstanceGuard().try_acquire()`
    (`derby/core/utils/single_instance.py`، مدعوم بـ `QLockFile`)؛ عند
    الفشل، يُعرَض مربع حوار تحذير ويخرج التطبيق بالرمز 1 — لا يُنفَّذ
    أي شيء بعد هذه النقطة لمثيل ثانٍ من التطبيق.
11. **تطبيق أي استعادة مُجدوَلة** —
    `restore_service.apply_pending_restore(app_data_dir())` — يحدث هذا
    *قبل* فتح قاعدة البيانات أصلًا، لأن الاستعادة المُجدوَلة تعني أن
    ملف `derby.db` الحالي على وشك أن يُستبدل.
12. **فتح قاعدة البيانات وتشغيل الترحيلات** — `connect(db_path)` ثم
    `migrate_with_pre_backup(conn, db_path)` (`derby/app.py:210-228`):
    إذا كان إصدار المخطط الحالي أقل من الإصدار الحالي، تُؤخَذ نسخة
    احتياطية موثَّقة أولًا؛ إذا فشلت هذه النسخة الاحتياطية، يُلغى
    الترحيل بالكامل ويُعرَض مربع حوار خطأ عربي حرج (ويخرج التطبيق
    بالرمز 1). وإلا، يُشغَّل `run_pending_migrations(conn)`.
13. **ضمان وجود صفوف الإعدادات الافتراضية** —
    `settings_repo.ensure_defaults(conn)`.
14. **إصلاح اتساق بدء التشغيل لبلايستيشن** —
    `run_startup_consistency_check(conn)` يُصلِح أي جلسة تُركت تعمل
    نتيجة انهيار في منتصف الجلسة.
15. **إلغاء الطلبات المفتوحة الفارغة المتبقية** —
    `auto_cancel_empty_open_orders(conn)`، يُنظِّف أي طلب تُرك مفتوحًا
    بلا عناصر من تشغيل سابق.
16. **ضمان تسجيل تاريخ العمل "أول تشغيل"** —
    `closing_service.ensure_first_run_date(conn, utc_now())`.
17. **تسجيل نتيجة الاستعادة في سجل التدقيق**، إذا طُبِّقت واحدة في
    الخطوة 11.
18. **بناء `AppController(app, conn, db_path)`**، والذي:
    - يُنشئ ويُثبِّت مرشِّح أحداث `IdleTimer` على مستوى التطبيق كله
      (`derby/features/shell/idle_filter.py`)،
    - يبني `QStackedWidget` الخاص بالمصادقة ويُظهر إما شاشة تسجيل
      الدخول (إذا كان هناك أي مستخدم موجود — `users_repo.has_any_users`)
      أو شاشة إعداد أول تشغيل متبوعة بتسجيل الدخول،
    - يبدأ المُجدوِل `QTimer` الذي يعمل كل 30 ثانية
      (`SCHEDULER_INTERVAL_MS = 30_000`) والذي يُشغِّل فحوصات
      الإغلاق/النسخ الاحتياطي،
    - يربط `app.aboutToQuit` بشبكة الأمان الخاصة بالنسخ الاحتياطي عند
      الخروج، و
    - يُشغِّل فورًا فحص إغلاق واحد من نوع "تعويضي" (catchup)
      (`_run_closing(trigger="catchup")`).
19. **يسجّل المستخدم الدخول** (برقم PIN فقط) ← يبني
    `AppController._on_login_succeeded` نافذة `MainWindow`، ويُخفي
    حزمة المصادقة، ويستدعي `main_window.apply_window_mode()` (مكبّرة
    أو ملء الشاشة، حسب إعداد `window_fullscreen`). إذا كان المستخدم هو
    المالك، تُعرَض أي تنبيهات مصروفات متكرّرة مستحقة.
20. **`app.exec_()`** يبدأ حلقة أحداث Qt؛ تعيد `main()` رمز الخروج
    الخاص بها.

يعكس القفل/تسجيل الخروج الخطوة 19: تُخفى `MainWindow` وتُحذف، وتُعرض
حزمة المصادقة من جديد (`AppController._on_lock_requested`).

## مخطط تسلسل الإقلاع

```mermaid
flowchart TD
    A["python -m derby / Derby.exe"] --> B["__main__.py: patch DLL search paths (Windows)"]
    B --> C{"--selftest ?"}
    C -- yes --> C1["core/selftest.main() — sandboxed, offscreen"]
    C -- no --> D["app.main()"]
    D --> E["install exception hook"]
    E --> F["one-time 1.0.0→1.1.0 cache clear (no-op normally)"]
    F --> G["set Windows AppUserModelID"]
    G --> H["set HiDPI attributes"]
    H --> I["construct QApplication, RTL, app names"]
    I --> J["load bundled Cairo/Montserrat fonts"]
    J --> K["apply stylesheet + window icon"]
    K --> L{"SingleInstanceGuard.try_acquire()"}
    L -- fails --> L1["warning dialog, exit 1"]
    L -- ok --> M["apply_pending_restore(app_data_dir)"]
    M --> N["connect(db_path)"]
    N --> O{"migration needed?"}
    O -- yes --> O1["verified pre-migration backup"]
    O1 -- fails --> O2["critical dialog, exit 1"]
    O1 -- ok --> O3["run_pending_migrations"]
    O -- no --> O3
    O3 --> P["ensure_defaults / PS consistency check / cancel stale empty orders / ensure_first_run_date"]
    P --> Q["AppController: idle timer, auth stack shown, 30s scheduler started, catchup closing run"]
    Q --> R{"users_repo.has_any_users?"}
    R -- no --> R1["SetupScreen → LoginScreen"]
    R -- yes --> R2["LoginScreen"]
    R1 --> S["login_succeeded"]
    R2 --> S
    S --> T["MainWindow built, apply_window_mode()"]
    T --> U["app.exec_() — Qt event loop"]
```

## غير مؤكد

- لم يتم التحقق بشكل مستقل من إصدار Qt الدقيق المُجمَّع داخل حزم
  `PySide2 5.15.2.1` مقابل ملف `requirements`/`pyproject.toml` (لم تُقرأ
  في هذه الجولة)؛ يذكر CLAUDE.md هذا التثبيت، ولا شيء مما قُرئ هنا
  يناقضه.
- لم تُقرأ تفاصيل `derby/core/db/connection.py` و
  `derby/core/db/migrations.py` بشكل كامل في هذا المستند (تسلسل
  `PRAGMA` الدقيق، عدد الترحيلات)؛ وصف تسلسل الإقلاع يعتمد على استدعاءات
  `derby/app.py` نفسها لهما.
