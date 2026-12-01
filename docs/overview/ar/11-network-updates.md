# الشبكة وفحص التحديثات

Derby مصمَّم للعمل دون اتصال بالإنترنت بالكامل (القيد الصارم رقم 1 في
`CLAUDE.md`). يتتبّع هذا المستند الطلب الصادر الوحيد الذي يمكن للتطبيق
إجراءه على الإطلاق، ويقدِّم دليل grep بأن لا توجد أي اتصالات شبكية أخرى
في `derby/`.

## جدول المحتويات

1. [الطلب الصادر الوحيد (`derby/core/updates/update_check.py`)](#1-الطلب-الصادر-الوحيد-derbycoreupdatesupdate_checkpy)
2. [مؤكَّد: الاتصال الشبكي محصور](#2-مؤكَّد-الاتصال-الشبكي-محصور)
3. [مخطط تسلسلي — مسار فحص التحديثات](#3-مخطط-تسلسلي--مسار-فحص-التحديثات)
4. [غير مؤكد](#4-غير-مؤكد)

## 1. الطلب الصادر الوحيد (`derby/core/updates/update_check.py`)

### المُحرِّك (Trigger)

لا يُبدَأ أبدًا إلا بضغط صاحب المحل على "فحص التحديثات" في الإعدادات.
`UpdateCheckPanel._on_check_clicked()`
(`derby/features/settings/update_check_panel.py`) هو المستدعي الوحيد
الذي يُنشئ `UpdateCheckWorker` ويستدعي `.start()`. لا يوجد أي مُجدوِل،
ولا مؤقِّت، ولا استدعاء عند بدء تشغيل التطبيق في أي مكان داخل
`update_check.py` أو `update_check_panel.py` — ويذكر docstring الوحدة
نفسها هذا صراحة ("لا يُشغَّل إطلاقًا إلا بضغط صاحب المحل ... أبدًا
تلقائيًا").

### نقطة النهاية / الطريقة

- **الرابط**: `derby.core.updates.version_logic.DEFAULT_UPDATE_MANIFEST_URL`
  = `https://raw.githubusercontent.com/Dabash99/derpy_cashier/releases/version.json`
  — وهو بيان (manifest) `version.json` منشور على فرع يتيم (orphan)
  باسم `releases` من نفس مستودع GitHub (وليس شيفرة المصدر أبدًا)، حسب
  وصف `tools/publish_release.py` في `CLAUDE.md`. يحتوي `settings_repo`
  على مفتاح `update_manifest_url` مزروع بنفس هذه القيمة الافتراضية
  (انظر `10-settings.md`)، لكنه **غير قابل للتعديل فعليًا من الإعدادات
  حاليًا**: تُنشئ `update_check_panel.py` دائمًا `UpdateCheckWorker`
  بالثابت المُدرَج `DEFAULT_UPDATE_MANIFEST_URL` مباشرة، لا بقراءة قيمة
  `settings_repo` — مؤكَّد بقراءة اللوحة كاملة، لا فقط التعليق في
  `version_logic.py` الذي يُلمِّح لعكس ذلك.
- **الطريقة**: `GET` بسيط عبر `urllib.request.Request` +
  `urllib.request.urlopen()`
  (`update_check.py:_fetch_manifest_text()`)، مع ترويسة
  `User-Agent: Derby-Update-Check` مخصَّصة.
- **تطبيق المخطط (Scheme)**: ترفع `_fetch_manifest_text()` استثناء
  `ValueError` مُسبقًا إن كان `urlparse(url).scheme != "https"` — أي
  رابط بيان من نوع `http://` يُرفَض قبل أي محاولة طلب.
- **المهلة الزمنية**: `TIMEOUT_SECONDS = 5`، تُمرَّر إلى
  `urlopen(..., timeout=5)`. بلا إعادة محاولة.
- **الخيوط (Threading)**: كل عملية الجلب والتحليل تعمل على
  `UpdateCheckWorker` (`QThread.run()`)، خارج خيط واجهة المستخدم، بحيث
  لا يُجمِّد اتصال بطيء أو ميّت التطبيق أبدًا.

### ما تُحلِّله (`derby/core/updates/version_logic.py`)

الدالة `parse_manifest(raw_json)` — خالصة (pure)، بلا إدخال/إخراج،
قابلة للاختبار بشكل مستقل:
1. تنفِّذ `json.loads()` على نص الاستجابة؛ أي `JSONDecodeError`/
   `TypeError` ← `ManifestError("invalid JSON")`.
2. يجب أن تكون النتيجة كائن JSON (قاموس/dict)، وإلا ← `ManifestError`.
3. يجب أن تحتوي على جميع الحقول النصّية الأربعة `version`، `notes`،
   `download_url`، `sha256`؛ أي حقل مفقود أو غير نصّي ←
   `ManifestError("missing or invalid field: ...")`.
4. يجب أن يُحلَّل `version` عبر `parse_version()` (أعداد صحيحة مفصولة
   بنقاط، مثل `"1.10.0"` ← `(1, 10, 0)`)؛ أي جزء غير رقمي ←
   `ManifestError`.
5. يجب أن يمرّ `download_url` بفحص `is_allowed_download_url()` —
   المخطط `https` ومع اسم المضيف داخل
   `ALLOWED_DOWNLOAD_HOSTS = ("github.com",
   "objects.githubusercontent.com", "raw.githubusercontent.com")`؛
   أي مضيف آخر (حتى لو كان رابط HTTPS صحيحًا) ← `ManifestError`.
6. يجب أن يطابق `sha256` النمط `^[0-9a-f]{64}$` (بالضبط 64 حرفًا سداسيًا
   عشريًا صغيرًا) ← وإلا `ManifestError`.

مقارنة الإصدارات: `is_newer(current, candidate)` = مقارنة الصفّين
(tuples) `parse_version(candidate) > parse_version(current)` — بحيث
يظل إصدار مرشَّح بعدد أجزاء مختلف عن الإصدار الحالي يُقارَن بشكل صحيح
كمقارنة صفّ بايثون (مثل `(1, 2) < (1, 2, 1)`)، إلا أن سلسلة نص مُشوَّهة
(جزء غير رقمي) ترفع `ValueError` بدلًا من المقارنة.

### كل الفروع متتبَّعة (`UpdateCheckWorker.run()`)

```
try: جلب نص البيان (manifest)
  except ssl.SSLError                     -> failed("ssl")
  except (URLError, socket.timeout,
          OSError, ValueError)            -> failed("offline")
try: parse_manifest(raw_text)
  except ManifestError                    -> failed("invalid")
else:
  up_to_date = not is_newer(derby.__version__, manifest["version"])
  succeeded(UpdateCheckResult(up_to_date, version, notes,
                               download_url, sha256))
```

- يُضبَط **`ValueError`** ضمن الفرع *غير متصل (offline)*، لا فرعًا
  منفصلًا — وهذا يشمل `raise ValueError(...)` الخاصة بـ
  `_fetch_manifest_text()` نفسها لرابط بيان غير https، مدمجة مع فشل
  الاتصال الحقيقي.
- **بيان JSON مُشوَّه** (JSON سيء، حقل مفقود، نص إصدار سيء، مضيف تنزيل
  غير مسموح، شكل sha256 سيء) تقع كلها تحت الفئة الواحدة `"invalid"` عبر
  `ManifestError` — لا تُميِّز اللوحة *سبب* عدم صلاحية البيان، فقط أنه
  غير صالح.

### نتائج الواجهة (`UpdateCheckPanel`)

- **نجاح، مُحدَّث (up to date)** (`result.up_to_date`): تعرض
  `ar.UPDATE_CHECK_UP_TO_DATE`؛ وتسجِّل في سجل التدقيق
  `audit_repo.log(conn, "update_check", details="up_to_date")`.
- **نجاح، يتوفَّر إصدار أحدث**: تعرض "يتوفَّر إصدار جديد X" + ملاحظات
  الإصدار + قيمة SHA-256 (كنصّ، ليتحقَّق صاحب المحل منها يدويًا بعد
  التنزيل)؛ وإذا كانت `is_allowed_download_url(download_url)` صحيحة
  (يُعاد فحصها هنا، لا يُعتمَد عليها فقط من خطوة التحليل)، يُعرَض زر
  "افتح صفحة التنزيل" — والضغط عليه يستدعي
  `webbrowser.open(self._download_url)` (يفتح متصفح صاحب المحل
  **الخاص** على صفحة؛ والتطبيق نفسه لا يزال لا يُصدِر أي طلب آخر).
  تُسجَّل في سجل التدقيق `details="new_version:<version>"`.
- **فشل** (`_on_failed(category)`): تربط `FAILURE_OFFLINE` /
  `FAILURE_SSL` / `FAILURE_INVALID` برسائل عربية
  `UPDATE_CHECK_FAILED_OFFLINE` / `_FAILED_SSL` /
  `_FAILED_INVALID_RESPONSE` (أي فئة غير معروفة تعود إلى رسالة عدم
  الاتصال)؛ وتُسجَّل في سجل التدقيق `details="failed:<category>"`.
- في كل الحالتين، يُعاد تفعيل زر الفحص
  (`self._check_button.setEnabled(True)`) بحيث يمكن لصاحب المحل إعادة
  المحاولة فورًا.
- لا يقوم التطبيق أبدًا بأي تنزيل بنفسه — زر "فتح صفحة التنزيل" يفتح
  فقط *الصفحة* في متصفح حقيقي؛ وجلب وتشغيل برنامج التثبيت هو إجراء
  يدوي بالكامل يقوم به صاحب المحل خارج Derby.

## 2. مؤكَّد: الاتصال الشبكي محصور

أدلّة جُمعت بفحص (grep) شجرة حزمة `derby/` كاملة (لا الملفات المقروءة
لهذا المستند فقط):

**تظهر `urllib.request` في ملف واحد فقط بالضبط:**

```
$ grep -rl "urllib\.request" derby/
derby/core/updates/update_check.py
```

لا يستورد أو يشير أي ملف آخر إلى `urllib.request`. (تُستخدَم
`urllib.parse` في مكان آخر — مثل دالة `quote()` في `whatsapp.py` — لكن
ذلك ترميز نصّي خالص، بلا أي إدخال/إخراج شبكي؛ ويؤكِّد اختبار
`tests/test_policy.py`'s
`test_urllib_parse_is_allowed_but_not_urllib_request_outside_update_check`
هذا الفصل تحديدًا.)

**لا يوجد `QtNetwork`، أو مقابس (sockets) خام، أو أي مكتبات عميل HTTP
في أي مكان:**

```
$ grep -rl "import (socket|ssl|http|requests)|QtNetwork" derby/
<no matches>
```

(تستورد `update_check.py` نفسها `socket` و `ssl`، لكن فقط *لاعتراض*
`socket.timeout`/`ssl.SSLError` التي تُرفَع من داخل `urllib.request` —
فهي لا تفتح أي مقبس مباشرة.)

**`whatsapp.py` لا تُصدِر أبدًا طلب HTTP بنفسها** — مؤكَّد بقراءة
`derby/core/integrations/whatsapp.py` كاملة (انظر
`docs/overview/en/09-closing-backup-reports.md` §6 للتتبُّع الدقيق
فرعًا بفرع): كل مسار في الشيفرة يستدعي إما
`os.startfile(whatsapp_url)` (يُسلِّم رابط `whatsapp://` إلى معالِج
واتساب لسطح المكتب المسجَّل لدى نظام التشغيل)، أو
`webbrowser.open(wa_me_url)` (يُسلِّم رابط `https://wa.me/...` إلى
متصفح صاحب المحل الافتراضي الخاص)، أو ينسخ نصًا إلى الحافظة. لا يوجد
أي استيراد لـ `urllib`/`socket`/`http.client` في الملف على الإطلاق.

**حصر `os.startfile`/`webbrowser` — نتيجة grep، مع تصحيح واحد لنثر
`CLAUDE.md`:**

```
$ grep -rn "os\.startfile|webbrowser\.open" derby/
derby/core/integrations/whatsapp.py:102   os.startfile(url)              # whatsapp:// hand-off
derby/core/integrations/whatsapp.py:104   webbrowser.open(build_web_url(...))
derby/features/closing/backups_list_dialog.py:117   os.startfile(str(folder))   # local backup folder
derby/features/reports/export_panel.py:113   os.startfile(str(self._last_folder))  # local export folder
derby/features/settings/about_panel.py:68   os.startfile(str(folder))   # (local folder; see note)
derby/features/settings/update_check_panel.py:100   webbrowser.open(self._download_url)  # opens download page
```

يُسمِّي نثر القيد الصارم في `CLAUDE.md` ثلاثة ملفات فقط (`whatsapp.py`،
`update_check_panel.py`، `export_panel.py`). أما **السياسة الفعلية
المُنفَّذة**، مجموعة `ALLOWED_STARTFILE_OR_BROWSER_FILES` في
`tests/test_policy.py`، فتسرد **خمسة**: تلك الثلاثة إضافة إلى
`derby/features/settings/about_panel.py` و
`derby/features/closing/backups_list_dialog.py` — وكلاهما مُعلَّق عليه
في الاختبار كفتح مجلد محلي (نفس فئة الأمان الخاصة بزر "فتح مجلد
التصدير الحاوي" في `export_panel.py`)، وليس أبدًا طلبًا شبكيًا. هذه
**ثغرة توثيقية، لا خطر سلوكي**: الاختبار
(`test_startfile_and_webbrowser_confined_to_allowed_files`) هو الضمان
الفعلي، والملفان المضافان يستخدمان كلاهما `os.startfile` على مسار
محلي مطابقة للملفات المسموحة سابقًا، وجميع الاستخدامات الخمسة فُحصت
فرديًا أعلاه — ولا واحد منها يُصدِر طلبًا شبكيًا. ومع ذلك، نصّ
`CLAUDE.md` نفسه متقادم بالنسبة لاختباره الخاص، وربما ينبغي تحديثه
لتسمية الملفات الخمسة صراحة.

## 3. مخطط تسلسلي — مسار فحص التحديثات

```mermaid
sequenceDiagram
    participant Owner as صاحب المحل
    participant Panel as UpdateCheckPanel
    participant Worker as UpdateCheckWorker (QThread)
    participant Logic as version_logic.py
    participant Server as raw.githubusercontent.com

    Owner->>Panel: ضغط "فحص التحديثات"
    Panel->>Worker: start()
    Worker->>Server: GET version.json (https، مهلة 5 ثوانٍ،\nUser-Agent: Derby-Update-Check)

    alt فشل شبكة/SSL/عدم اتصال
        Server--xWorker: timeout / URLError / SSLError
        Worker->>Panel: failed("offline" | "ssl")
        Panel->>Owner: عرض رسالة فشل بالعربية
        Panel->>Panel: audit_repo.log("update_check", "failed:<category>")
    else تم استلام البيان (manifest)
        Server->>Worker: 200 OK + نص JSON
        Worker->>Logic: parse_manifest(raw_text)
        alt بيان مُشوَّه
            Logic--xWorker: ManifestError
            Worker->>Panel: failed("invalid")
            Panel->>Owner: عرض رسالة "استجابة غير صالحة"
            Panel->>Panel: audit_repo.log("update_check", "failed:invalid")
        else البيان صالح
            Logic->>Worker: {version, notes, download_url, sha256}
            Worker->>Logic: is_newer(derby.__version__, version)
            alt مُحدَّث (up to date)
                Worker->>Panel: succeeded(up_to_date=True)
                Panel->>Owner: عرض "محدَّث بالفعل"
                Panel->>Panel: audit_repo.log("update_check", "up_to_date")
            else يوجد إصدار أحدث
                Worker->>Panel: succeeded(up_to_date=False, version, notes,\ndownload_url, sha256)
                Panel->>Panel: إعادة فحص is_allowed_download_url(download_url)
                Panel->>Owner: عرض الإصدار + الملاحظات + sha256،\nعرض زر "فتح صفحة التنزيل"
                Panel->>Panel: audit_repo.log("update_check", "new_version:<version>")
                opt صاحب المحل يضغط "فتح صفحة التنزيل"
                    Owner->>Panel: ضغط
                    Panel->>Owner: webbrowser.open(download_url)\n(متصفح صاحب المحل الخاص، لا Derby)
                end
            end
        end
    end
```

## 4. غير مؤكد

- قائمة القيد الصارم في `CLAUDE.md` للملفات المسموح لها باستخدام
  `os.startfile`/`webbrowser.open` (ثلاثة أسماء) لا تطابق قائمة السماح
  الفعلية المُنفَّذة في الاختبار (خمسة أسماء) — انظر §2. يُعامَل هذا
  هنا كتباين توثيقي في `CLAUDE.md` نفسه، لا كعيب في الشيفرة؛ وقد تم
  التأكُّد فرديًا من أن الملفَّين الإضافيَّين (`about_panel.py`،
  `backups_list_dialog.py`) يفتحان فقط مجلدات محلية.
- لم يُعثَر على ما إذا كان أي شيء لاحق لنتيجة "يتوفَّر إصدار جديد"
  ناجحة يقوم بجلب/التحقق من `sha256` تلقائيًا — فاللوحة فقط *تعرض*
  قيمة SHA-256 كنصّ بجانب الملاحظات؛ ويبدو أن التحقق من برنامج
  التثبيت المُنزَّل مقابلها خطوة يدوية يقوم بها صاحب المحل، لكن لم
  يُعثَر على أي مسار شيفرة يُنفِّذ أو يطلب ذلك التحقق في الملفات
  المقروءة.
