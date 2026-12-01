# المستخدمون والصلاحيات

## جدول المحتويات

1. [تدفق تسجيل الدخول بالرقم السري](#تدفق-تسجيل-الدخول-بالرقم-السري)
2. [سلوك القفل عند تكرار الفشل](#سلوك-القفل-عند-تكرار-الفشل)
3. [الأدوار](#الأدوار)
4. [جدول الصلاحيات](#جدول-الصلاحيات)
5. [شاشات/إجراءات بلا فحص صلاحية](#شاشاتإجراءات-بلا-فحص-صلاحية)
6. [تدفق أول تشغيل / الإعداد](#تدفق-أول-تشغيل--الإعداد)
7. [تغطية سجل التدقيق لإجراءات تسجيل الدخول](#تغطية-سجل-التدقيق-لإجراءات-تسجيل-الدخول)
8. [غير مؤكد](#غير-مؤكد)

## تدفق تسجيل الدخول بالرقم السري

لا يوجد في Derby **أسماء مستخدمين** على الإطلاق. الرقم السري وحده (4–6
أرقام) هو ما يحدد هوية المستخدم: تقوم
`users_repo.find_active_user_by_pin` بالمرور على كل مستخدم نشط ومطابقة
الرقم السري مع تجزئة PBKDF2 الخاصة بكل واحد منهم
(`derby/core/db/users_repo.py:48`).

```mermaid
sequenceDiagram
    participant UI as LoginScreen
    participant Lock as lockout.py
    participant Repo as users_repo.py
    participant Hash as pin_hash.py
    participant Audit as audit_service.py
    participant Sess as Session

    UI->>Lock: get_lock_remaining(conn)
    alt مقفل
        Lock-->>UI: remaining > 0
        UI->>UI: عرض العد التنازلي وتعطيل زر الدخول
    else غير مقفل
        UI->>Repo: has_any_users(conn)
        alt لا يوجد مستخدمون
            Repo-->>UI: False
            UI->>UI: عرض LOGIN_ERROR_NO_ACTIVE_USERS
        else يوجد مستخدمون
            UI->>Repo: find_active_user_by_pin(conn, pin)
            Repo->>Hash: verify_pin(pin, salt, hash) لكل مستخدم نشط
            alt لا تطابق
                Repo-->>UI: None
                UI->>Audit: log("login_failed", severity=WARNING)
                UI->>Lock: record_failed_attempt(conn)
                UI->>UI: مسح حقل الرقم السري وعرض رسالة الخطأ أو القفل
            else تطابق
                Repo-->>UI: صف المستخدم
                UI->>Lock: reset_failed_attempts(conn)
                UI->>Audit: log("login", user=user)
                UI->>Sess: emit login_succeeded(user)
            end
        end
    end
```

الخطوات، بترتيب الكود (`derby/features/auth/login_screen.py`):

1. **إدخال لوحة الأرقام / لوحة المفاتيح** — تقوم
   `LoginScreen._append_digit` ببناء ما يصل إلى
   `MAX_PIN_LENGTH = 6` أرقام في `QLineEdit` مُقنَّع بكلمة سر؛ كما يقيّد
   `QRegExpValidator` الحقل على الأرقام فقط
   (`login_screen.py:62`). الضغط على Return أو زر تسجيل الدخول كلاهما
   يستدعي `_on_login_clicked`.
2. **فحص القفل أولًا** — يستدعي `_on_login_clicked`
   `lockout.get_lock_remaining(conn)` قبل أي تعامل مع الرقم السري على
   الإطلاق (`login_screen.py:102`). إذا كان لا يزال مقفلًا، يعرض العد
   التنازلي ويعود دون فحص الرقم السري.
3. **حارس قاعدة البيانات الفارغة** — إذا كانت `users_repo.has_any_users(conn)`
   تساوي false، تُعرض `LOGIN_ERROR_NO_ACTIVE_USERS` (هذا المسار لا ينبغي
   أن يكون قابلًا للوصول عادة بعد تشغيل الإعداد — انظر
   [تدفق أول تشغيل](#تدفق-أول-تشغيل--الإعداد)).
4. **فحص الرقم السري** — تقوم `users_repo.find_active_user_by_pin(conn, pin)`
   بالمرور على `list_users(conn, active_only=True)` واستدعاء
   `pin_hash.verify_pin(pin, user["pin_salt"], user["pin_hash"])`
   (`users_repo.py:48-52`) لكل واحد، باستخدام `hmac.compare_digest` لمقارنة
   بزمن ثابت (`derby/core/utils/pin_hash.py:26-28`).
   التجزئة هي PBKDF2-HMAC-SHA256، بـ 150,000 تكرار، وملح عشوائي 16 بايت
   لكل مستخدم (`pin_hash.py:14-15`).
5. **عند الفشل**: يتم استدعاء `audit_service.log("login_failed", ...)`
   بدرجة `SEVERITY_WARNING`، ثم `lockout.record_failed_attempt(conn)`،
   ومسح حقل الرقم السري، ثم تُعرض رسالة القفل (إذا كانت هذه المحاولة هي
   التي تسببت في القفل) أو `LOGIN_ERROR_WRONG_PIN`.
6. **عند النجاح**: `lockout.reset_failed_attempts(conn)`، ثم
   `audit_service.log("login", user=user, entity_type="user",
   entity_id=user["id"])`، ومسح حقل الرقم السري، وانطلاق إشارة Qt
   `login_succeeded(user)` مع صف `sqlite3.Row` الكامل ليستخدمه الهيكل
   العام (`app.py`/`main_window.py`) لبناء `Session`
   (`derby/features/auth/session.py`) والتوجيه إلى الواجهة الرئيسية.

لا يُنقل الرقم السري نفسه إلى أي مكان أبدًا — يتم تجزئته ومقارنته داخل
نفس العملية؛ ولا يوجد حقل اسم مستخدم، فالتطبيق بالكامل عبارة عن لوحة
أرقام سرية مشتركة واحدة تحدد الهوية من الرقم السري فقط، دون الإفشاء عن
أي معلومة في حال خطأ الرقم السري (نفس رسالة الخطأ العامة بصرف النظر عن
الجزء الذي كان خاطئًا).

## سلوك القفل عند تكرار الفشل

تعيش كل الحالة في جدول `settings` (`login_failed_attempts`,
`login_locked_until_utc`)، لا في الذاكرة، فإعادة التشغيل لا تعيد تصفير
قفل جارٍ (`derby/features/auth/lockout.py:1-7`، والقيم الافتراضية في
`derby/core/db/settings_repo.py:38-39`).

| الثابت | القيمة | الكود |
|---|---|---|
| `MAX_FAILED_ATTEMPTS` | 5 | `lockout.py:17` |
| `LOCKOUT_MINUTES` | 5 | `lockout.py:18` |

- يزيد `record_failed_attempt` العداد `login_failed_attempts`؛ وعند
  وصوله إلى 5، يضبط `login_locked_until_utc = now + 5 minutes` ويسجّل
  `audit_repo.log(conn, "login_lockout", ...)` مباشرة عبر `audit_repo`
  (وليس `audit_service`) — لاحظ أن هذا يتجاوز لقطة اسم المستخدم التي
  توفرها `audit_service.log`، لأنه لا يوجد مستخدم تم تحديد هويته بنجاح
  في هذه اللحظة (`lockout.py:21-29`).
- تُرجع `get_lock_remaining` قيمة `None` بمجرد أن يصبح `locked_until`
  في الماضي (ينتهي ذاتيًا؛ لا حاجة لأي إجراء استباقي "لفك القفل")
  (`lockout.py:37-46`).
- تمسح `reset_failed_attempts` كلا المفتاحين ليصبحا `"0"` / `""` عند أي
  تسجيل دخول ناجح (`lockout.py:32-34`).
- تستعلم شاشة تسجيل الدخول كل ثانية عبر `QTimer` طوال فترة القفل
  (`login_screen.py:38-41`، `_refresh_lock_state`) لعرض العد التنازلي
  بصيغة `mm:ss` وإعادة تفعيل زر تسجيل الدخول فور انتهاء القفل
  (`_show_lock_message`، `login_screen.py:130-146`).
- القفل **عام**، وليس خاصًا بمستخدم أو رقم سري معيّن — أي 5 أرقام سرية
  خاطئة متتالية من أي شخص تقفل شاشة تسجيل الدخول للجميع لمدة 5 دقائق،
  لأن العدادات هي صفوف إعدادات على مستوى التطبيق، وليست أعمدة خاصة بكل
  مستخدم.
- يوجد قفل آخر، منفصل ومشابه هيكليًا لكنه **مستقل**، خاص بمحاولات
  *موافقة* المالك بالرقم السري داخل التطبيق (مثل الموافقة على الخصم،
  أو تصفية بيانات التجربة قبل الانطلاق) — انظر
  `derby/features/pos/owner_approval.py`
  (`ApprovalLockedOutError` / `WrongApprovalPinError`،
  `derby/features/pos/exceptions.py`). هذه آلية مختلفة عن قفل تسجيل
  الدخول؛ ويعيد مربع حوار تصفية بيانات التجربة استخدام
  `LOGIN_ERROR_LOCKED` فقط من أجل قالب نصّه
  (`go_live_cleanup_dialog.py:72-73`).

## الأدوار

يوجد دوران فقط، معرّفان كثوابت نصية في
`derby/core/db/users_repo.py:15-16`:

| ثابت الدور | القيمة | التسمية بالعربية |
|---|---|---|
| `ROLE_OWNER` | `"owner"` | `ar.USERS_ROLE_OWNER` |
| `ROLE_CASHIER` | `"cashier"` | `ar.USERS_ROLE_CASHIER` |

لا يوجد جدول للأدوار — `users.role` هو عمود نصي عادي يُفحص مقابل هذين
الثابتين في كل مكان. وتُعد `derby/features/auth/permissions.py` الوحدة
المسطّحة الوحيدة والمتعمدة من دوال `role -> bool` (بلا أي خدعة bitmask
أو enum، حسب توثيقها الخاص) التي يُفترض أن يستدعيها كل بوّابة تحقّق في
التطبيق.

## جدول الصلاحيات

مُجمَّع من كل استدعاء `permissions.<fn>` تم العثور عليه عبر
`grep -rn "permissions\." derby/` (انظر أيضًا
[قسم عدم الفحص](#شاشاتإجراءات-بلا-فحص-صلاحية) للدوال المعرّفة ولكن لم
يتم استدعاؤها أبدًا).

| القدرة (دالة في `permissions.py`) | المالك | الكاشير | تُستدعى من |
|---|---|---|---|
| `can_manage_menu` | ✅ | ❌ | `shell/sidebar.py:24` (عنصر تنقّل فقط) |
| `use_pos` | ✅ | ✅ | `shell/sidebar.py:25` |
| `view_tables` | ✅ | ✅ | `shell/sidebar.py:26` |
| `manage_tables` | ✅ | ❌ | `tables/tables_screen.py:69` |
| `apply_discount_direct` | ✅ | ❌ | **غير مستدعاة من أي مكان** (انظر أدناه) |
| `void_paid_order` | ✅ | ❌ | `pos/sales_log_screen.py:123` |
| `view_sales_today` | ✅ | ✅ | `shell/sidebar.py:27` |
| `view_sales_all_dates` | ✅ | ❌ | `pos/sales_log_screen.py:56` |
| `use_ps` | ✅ | ✅ | `shell/sidebar.py:28` |
| `manage_ps_devices` | ✅ | ❌ | `playstation/playstation_screen.py:283` |
| `can_access_expenses` | ✅ | ❌ | `shell/sidebar.py:35` (عنصر تنقّل فقط) |
| `manage_expenses` | ✅ | ❌ | **غير مستدعاة من أي مكان** (نفس بوّابة `can_access_expenses` بالتصميم، حسب توثيقها الخاص) |
| `can_access_reports` | ✅ | ❌ | `shell/sidebar.py:41` (عنصر تنقّل فقط) |
| `view_reports` | ✅ | ❌ | `dashboard/daily_stats_screen.py:147`، `shell/main_window.py:82` |
| `export_data` | ✅ | ❌ | **غير مستدعاة من أي مكان** |
| `can_access_settings` | ✅ | ❌ | `shell/sidebar.py:45` (عنصر تنقّل فقط) |
| `view_supplies` | ✅ | ✅ | `shell/sidebar.py:40` |
| `view_daily_stats` | ✅ | ✅ | **غير مستدعاة من أي مكان** (لشاشة الإحصائيات اليومية فحصها الداخلي الخاص `_is_owner` عبر `view_reports` بدلًا من ذلك) |
| `manage_supplies_costs` | ✅ | ❌ | `supplies/supplies_screen.py:196`، `supplies/supplies_service.py:106` |
| `manage_inventory` | ✅ | ❌ | `shell/sidebar.py:33` (عنصر تنقّل فقط) |
| `view_drawer` | ✅ | ✅ | `shell/sidebar.py:34`، `inventory/drawer_screen.py:58` (كـ `view_goods_review` — انظر الملاحظة) |
| `manage_drawer` | ✅ | ✅ | **غير مستدعاة من أي مكان** |
| `view_goods_review` | ✅ | ❌ | `inventory/drawer_screen.py:58` |
| `view_profit_report` | ✅ | ❌ | **غير مستدعاة من أي مكان** (مُشار إليها فقط في تعليق، `reports/report_service.py:113`) |
| `view_cost_data` | ✅ | ❌ | **غير مستدعاة من أي مكان** |
| `view_audit_log` | ✅ | ❌ | `shell/sidebar.py:44` (عنصر تنقّل فقط) |
| `manage_backups` | ✅ | ❌ | **غير مستدعاة من أي مكان** |
| `manage_employees` | ✅ | ❌ | `shifts/shifts_employees_screen.py:44` |
| `view_shift_report` | ✅ | ✅ | `shell/sidebar.py:43` |
| `manage_shifts_all` | ✅ | ❌ | `shifts/shifts_employees_screen.py:37` |
| `clock_in_out` | ✅ | ✅ | **غير مستدعاة من أي مكان** |
| `manage_attendance_corrections` | ✅ | ❌ | `employees/attendance_panel.py:36` |
| `manage_customers` | ✅ | ❌ | **غير مستدعاة من أي مكان** |
| `sell_on_credit(role, cashiers_may_sell_on_credit)` | ✅ دائمًا | مشروط | **غير مستدعاة من أي مكان** — تعيد `customers/customer_service.py:130` تطبيق نفس القاعدة مضمَّنة (`role == ROLE_CASHIER and settings_repo.get(..., "cashiers_may_sell_on_credit", "1") != "1"`) بدلًا من استدعاء هذه الدالة |
| `record_customer_payment` | ✅ | ✅ | **غير مستدعاة من أي مكان** |
| `view_customers` | ✅ | ✅ | `shell/sidebar.py:42` (عنصر تنقّل فقط) |
| `manage_discount_presets` | ✅ | ❌ | **غير مستدعاة من أي مكان** |
| `manage_alerts_settings` | ✅ | ❌ | **غير مستدعاة من أي مكان** |

تعكس علامتا ✅/❌ منطق `role ==`/`in (...)` الخاص بكل دالة في
`derby/features/auth/permissions.py`.

## شاشات/إجراءات بلا فحص صلاحية

تم العثور عليها بمقارنة كل دالة معرّفة في `permissions.py` مع نتيجة
`grep -rn "permissions\." derby/` الكاملة أعلاه. غالبية دوال
`permissions.py` البالغة 38 — **25 من 38، مؤكَّد بفحص grep لكل دالة
على حدة** — **معرّفة ولكن غير مستدعاة أبدًا**، منها (دون حصر):
`apply_discount_direct`، `export_data`، `manage_expenses`،
`view_daily_stats`، `manage_drawer`، `view_profit_report`،
`view_cost_data`، `manage_backups`، `clock_in_out`، `manage_customers`،
`sell_on_credit`، `record_customer_payment`، `manage_discount_presets`،
`manage_alerts_settings`. ومعظم هذه الدوال لا تزال شاشاتها محجوبة
فعليًا عن الكاشير لأن الشريط الجانبي لا يُظهر له أبدًا عنصر تنقّل
للوصول إليها (مثل شاشات الإعدادات، العملاء، المصروفات، والتقارير التي
**لا تحتوي على فحص صلاحية داخلي خاص بها** — وتعتمد بالكامل على قائمة
`SECTIONS` في `shell/sidebar.py` لإخفاء الزر). وهذا يعني:

- **شاشة الإعدادات** (`SettingsScreen`، وكل تبويباتها: عام، المستخدمون،
  التحديثات، الإقفال/النسخ الاحتياطي، إضافات — قوالب الخصم والتنبيهات،
  حول، الأدوات المتقدّمة) لا تحتوي على أي استدعاء `permissions.*` داخلها
  نهائيًا. ولا يمكن الوصول إليها إلا إذا قام شيء بالتوجيه إليها مباشرة،
  متجاوزًا الشريط الجانبي — يُوجّه `shell/main_window.py` حسب مفتاح
  الشريط الجانبي، فهذا غير قابل للاستغلال من داخل الواجهة نفسها في
  النسخة المشحونة، لكنه يعني أن شاشات الإعدادات غير محصّنة دفاعيًا
  بالطريقة التي تحصّن بها، مثلًا، `tables_screen.py` أو
  `supplies_service.py` (محجوبة مجددًا على مستوى الخدمة، لا على مستوى
  الواجهة فقط).
- **`customers/customer_service.py`** يتجاوز `permissions.sell_on_credit`
  كليًا ويكرّر منطقها — وهو خطر على الصيانة إذا تغيرت القاعدة في
  `permissions.py` دون تحديث النسخة المكررة، لأنه لا شيء يفرض بقاءهما
  متطابقتين.
- **شاشات `expenses`** لا تحتوي على أي استدعاء `permissions.*`؛ والميزة
  بأكملها محجوبة فقط عن طريق إخفاء الشريط الجانبي لعنصر التنقّل
  (`can_access_expenses`/`manage_expenses`).

## تدفق أول تشغيل / الإعداد

تُعرض `SetupScreen` (`derby/features/auth/setup_screen.py`) فقط عندما
يكون جدول `users` فارغًا (فحص قاعدة البيانات الفارغة موجود في الجهة
التي توجّه إليها في `app.py`، باستخدام نفس `users_repo.has_any_users`
التي تستخدمها شاشة تسجيل الدخول). وتجمع:

1. **اسم المقهى** — مطلوب، يُحذف منه الفراغ الزائد، ويُحفظ عبر
   `settings_repo.set_value(conn, "cafe_name", cafe_name)`
   (`setup_screen.py:101`).
2. **اسم المالك** — مطلوب.
3. **الرقم السري + تأكيد الرقم السري** — يتم التحقق منه بواسطة
   `pin_hash.is_valid_pin_format(pin)` (4–6 أرقام،
   `pin_hash.py:31-32`) ويجب أن يطابق حقل التأكيد.

عند الإرسال، تُنشئ `users_repo.create_user(conn, owner_name,
users_repo.ROLE_OWNER, pin)` **أول مستخدم، دائمًا بدور `ROLE_OWNER`**
(`setup_screen.py:102`) — لا توجد طريقة لإنشاء أول مستخدم كـ كاشير.
تُنشئ `create_user` ملحًا جديدًا، وتُجزّئ الرقم السري بـ PBKDF2، وتُدرج
السجل بقيمة `is_active = 1` (`users_repo.py:19-30`). لا يُكتب أي سجل
تدقيق لهذا المستخدم الأول (شاشة الإعداد لا تستدعي
`audit_service.log`/`audit_repo.log` نهائيًا) — انظر
[غير مؤكد](#غير-مؤكد).

## تغطية سجل التدقيق لإجراءات تسجيل الدخول

عبر `derby/core/audit_service.py` (على مستوى الخدمة فقط؛ لا يجوز
لعناصر الواجهة استدعاء هذا مباشرة حسب توثيقها الخاص) والطبقة الأدنى
`derby/core/db/audit_repo.py` التي تغلّفها:

| سلسلة الإجراء | مكان التسجيل | الخطورة | ملاحظات |
|---|---|---|---|
| `"login"` | `login_screen.py:125` | INFO (افتراضي) | تتضمن `entity_type="user"`، `entity_id=user["id"]` |
| `"login_failed"` | `login_screen.py:114` | WARNING | بلا معرّف كيان (الرقم السري لم يتطابق مع مستخدم) |
| `"login_lockout"` | `lockout.py:28`، عبر `audit_repo.log` مباشرة (وليس `audit_service`) | افتراضي (INFO، لأن الافتراضي الخاص بـ `audit_repo.log` هو المستخدم) | يُسجَّل فقط في المحاولة التي تُسبب القفل (`attempts >= MAX_FAILED_ATTEMPTS`)، مع `details="{n} failed attempts"` |
| `"user_created"` | `users_management.py:167` | INFO | `details={"name", "role"}` |
| `"user_renamed"` | `users_management.py:189` | INFO | `details={"before", "after"}` للاسم |
| `"user_pin_changed"` | `users_management.py:213` | WARNING | بلا `details` (الرقم السري نفسه لا يُسجَّل أبدًا) |
| `"user_deactivated"` | `users_management.py:235` | WARNING | محجوب (بلا تسجيل) إذا كان المستخدم نفسه أو آخر مالك نشط |
| `"user_reactivated"` | `users_management.py:242` | INFO | |
| `"settings_changed"` | `general_settings_form.py:125` | INFO | فقط للمفاتيح الخمسة في `_AUDITED_KEYS`؛ يسجّل قبل/بعد لكل مفتاح تغيّر |
| `"go_live_cleanup"` | `go_live_cleanup_service.py:83`، عبر `audit_repo.log` مباشرة | افتراضي | يتضمن مسار النسخة الاحتياطية وعدد الصفوف لكل جدول قبل الحذف؛ وهذا السجل نفسه ينجو من التصفية لأن `audit_log` قابل للإضافة فقط (مُشغّل قاعدة بيانات في المرحلة 11) |

لا تُثير `audit_service.log` أي استثناء أبدًا — أي فشل في
`audit_repo.record` يُبلَّع، وتبقى معاملة الأعمال التي تم تجهيزها
مسبقًا مُنفّذة (commit)، ويُبلَّغ عن الفشل عبر
`audit_repo._report_failure` (انظر `audit_service.py:42-61`)، بحيث لا
يمكن أبدًا لفشل كتابة سجل تدقيق أن يعيق تسجيل الدخول أو حفظ الإعدادات.

## غير مؤكد

- أول مستخدم مالك يُنشأ من `SetupScreen` لا يُنتج **أي سجل تدقيق** —
  غير مؤكد إن كان هذا مقصودًا (فلا يوجد مسار تدقيق سابق لإضافة إليه
  أصلًا) أم أنه سهو بالنسبة لتسجيل `"user_created"` لكل مستخدم لاحق.
- تُعرّف `permissions.py` 25 دالة من 38 لا تُستدعى أبدًا في أي مكان
  ضمن `derby/` (14 من أبرزها مذكورة أعلاه). غير مؤكد إن كانت هذه نقاطًا استشرافية
  لشاشات/إجراءات لم تُربط بعد (مثل `apply_discount_direct`،
  `export_data`، `manage_backups`) أو هي فعلًا كود ميت؛ والبعض منها
  يحمل توثيقًا يصف مواقع استدعاء مقصودة (مثل `apply_discount_direct`
  التي تشير إلى `orders_service.apply_discount`) ولم يعثر هذا الاستعراض
  على من يستدعيها.
- شاشة الإعدادات وتبويباتها، وشاشة العملاء، وشاشات المصروفات لا تحتوي
  على أي فحص `permissions.*` داخلي — فضبط الوصول إليها يعتمد فقط على
  إظهار/إخفاء الشريط الجانبي. غير مؤكد إن كان هذا مقبولًا كحل كافٍ
  (لا شيء في الواجهة المشحونة يوجّه إليها إلا عبر الشريط الجانبي) أو
  يُعتبر ثغرة ينبغي إغلاقها بفحوص دفاعية متعددة الطبقات مثل التي في
  `supplies_service.py`.
- تم الحل، بشكل غير متماثل: يُسجَّل كل من `login_lockout` و
  `go_live_cleanup` عبر `audit_repo.log` مباشرة بدلًا من
  `audit_service.log`. بالنسبة لـ `login_lockout` (`lockout.py:28`) هذا
  **مُبرَّر** — لا يوجد صف `user` مُصادق عليه عند هذه النقطة من مسار
  تسجيل الدخول. أما بالنسبة لـ `go_live_cleanup_service.py:83-86`
  **فليس مُبرَّرًا** — صف `requesting_user` **متوفِّر** فعلًا هناك، فتجاوز
  `audit_service.log` يعني فقط أن هذا السجل (أخطر إجراء منفرد في
  التطبيق) يفتقد `user_name`، و`severity` غير افتراضية، و`summary_ar`
  التي يحصل عليها كل إجراء آخر مُدقَّق. انظر `16-review-notes.md`.
