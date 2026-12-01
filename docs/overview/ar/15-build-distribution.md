# ديربي — البناء والتوزيع

## جدول المحتويات

1. [لماذا بناء 32-bit](#لماذا-بناء-32-bit)
2. [tools/build.py](#toolsbuildpy)
3. [derby.spec (PyInstaller)](#derbyspec-pyinstaller)
4. [installer/derby.iss (Inno Setup)](#installerderbyiss-inno-setup)
5. [tools/build_installer.py](#toolsbuild_installerpy)
6. [tools/make_release.py — أمر الإصدار الواحد](#toolsmake_releasepy--أمر-الإصدار-الواحد)
7. [tools/publish_release.py](#toolspublish_releasepy)
8. [شكل release/version.json](#شكل-releaseversionjson)
9. [سكربتات مساعدة](#سكربتات-مساعدة)
10. [غير مؤكد](#غير-مؤكد)

## لماذا بناء 32-bit

يذكر تعليق التوثيق في وحدة `tools/build.py` أن البناء "يجب أن يُشغَّل
تحت venv32 (Python 3.8.10 32-bit) — البناء المُوزَّع يستهدف Windows 7
SP1 بإصداريه 32-bit و 64-bit من نفس المُفسِّر/البناء 32-bit، بحيث لو
استُخدم مُفسِّر 64-bit هنا فسيُنتج ملفًا تنفيذيًا صامتًا لا يعمل أبدًا
على الهدف 32-bit." يفرض السكربت هذا القيد عبر
`check_32bit_interpreter()` (`tools/build.py:72-81`، يفحص
`struct.calcsize("P") * 8 == 32`) ويلغي العملية فورًا في غير ذلك. يؤكد
`installer/derby.iss` هذه النتيجة: فهو لا يحتوي على أي توجيه
`ArchitecturesAllowed`/`ArchitecturesInstallIn64BitMode` لأن "التطبيق
مبني كملف ثنائي 32-bit ... بحيث يعمل دون تعديل على كل من Windows 7 SP1
32-bit و 64-bit، وعلى Windows 10 64-bit تحت WOW64"
(`installer/derby.iss:45-48`). ينعكس ذلك أيضًا في الالتزام (commit)
الأخير `93aae94` ("Build Derby as a 32-bit binary to drop the VC++
redist/UCRT requirement") الظاهر في سجل git.

## tools/build.py

مخصص لوقت التطوير فقط؛ يُغلِّف بناء PyInstaller المحدَّد في
`derby.spec`. الخطوات، بالترتيب (`tools/build.py:main`، السطور
184-195):

1. `check_32bit_interpreter()` — يلغي العملية إذا لم يكن المُفسِّر
   32-bit.
2. `run_quality_gates()` — `ruff check .`، ثم `pytest -q` (الحزمة
   الكاملة، بما فيها `tests/test_policy.py`)؛ يُلغي البناء عند أي
   فشل.
3. `run_pyinstaller()` — `python -m PyInstaller --noconfirm --clean derby.spec`.
4. `ensure_ucrt_dlls()` — إذا كان الملف
   `dist/Derby/api-ms-win-crt-runtime-l1-1-0.dll` غير موجود، يبحث في
   مجلدات إعادة توزيع UCRT الخاصة بـ Windows 10 SDK
   (`UCRT_REDIST_GLOBS`) وينسخ كل ملف DLL يجده هناك إلى `dist/Derby`،
   بحيث يعمل التطبيق على جهاز Windows 7 لم يُثبِّت KB2999226 أبدًا. إذا
   لم تُوجد حزمة إعادة التوزيع، يطبع تحذيرًا ويستمر (غير قاتل للعملية).
5. `check_no_forbidden_dlls()` — يتجوّل في `dist/Derby` ويلغي العملية
   إذا احتوى اسم أي ملف على `qtnetwork`، أو `qtsvg`، أو
   `qtwebengine`، أو `qt3d`.
6. `report_folder_stats()` — يطبع عدد الملفات والحجم الإجمالي.
7. `run_frozen_selftest()` — يُشغِّل `dist/Derby/Derby.exe --selftest`
   مع توجيه `DERBY_DATA_DIR`/`DERBY_DOCS_DIR` إلى مجلد مؤقت جديد
   و `QT_QPA_PLATFORM=offscreen`؛ يُلغي العملية إذا لم يخرج بالرمز 0؛
   يطبع الزمن المنقضي كـ "مؤشر تقريبي لبدء التشغيل البارد" (الاختبار
   الذاتي يقوم بعمل أكثر من إقلاع عادي، فهذا توقيت متحفظ).
8. `print_sha256()` — بصمة SHA-256 لملف `dist/Derby/Derby.exe`.

## derby.spec (PyInstaller)

نمط one-dir (وليس one-file — "إقلاع أسرع، وأسهل في التفقّد/التحقق")،
بلا UPX ("سبب شائع لإنذارات خاطئة من برامج مكافحة الفيروسات على جهاز
كمبيوتر مقهى")، في نافذة (`console=False`). المحتويات الأساسية
(`derby.spec`):

- **سكربت الدخول**: `derby/__main__.py` (`derby.spec:84`).
- **وحدات PySide2 المستثناة** (`EXCLUDED_MODULES`،
  `derby.spec:33-75`): `QtWebEngineCore/Widgets/QtWebEngine`، كل
  `Qt3D*`، `QtMultimedia*`، `QtQml`، `QtQuick*`،
  `QtQuickControls2`، `QtNetwork`، `QtSql`، `QtCharts`،
  `QtDataVisualization`، `QtSvg`/`QtSvgWidgets`، `QtWebSockets`،
  `QtPositioning`، `QtLocation`، `QtSensors`، `QtSerialPort`،
  `QtBluetooth`، `QtNfc`، `QtTest`، `QtHelp`، `QtDesigner`،
  `QtXmlPatterns`، `QtRemoteObjects`، `QtScxml`، `QtWebChannel`،
  `QtOpenGL`، `QtPrintSupport`؛ وأيضًا `tkinter`، `unittest`،
  `pytest`، `pydoc`. يُشير التعليق إلى أن إضافات
  `platforms/qwindows`، و `imageformats`، و `styles` مُستثناة عمدًا
  **من** الاستبعاد — فالتطبيق يحتاجها ليعمل أساسًا.
- **البيانات المجمَّعة** (`datas`، `derby.spec:77-81`): مجلد
  `assets/` بالكامل، بالإضافة إلى مخرجات `collect_data_files()`
  لكل من `tzdata`، و `backports.zoneinfo`، و `openpyxl`، و
  `et_xmlfile`.
- **الاستيرادات المخفية**: `backports.zoneinfo`، `et_xmlfile`،
  `openpyxl.cell._writer`.
- **مورد الإصدار**: `version=build_version_info(derby.__version__)`،
  يبنيه `tools/version_info.py` (انظر أدناه)، بحيث تُظهر لسان خصائص
  الملف في ويندوز لـ `Derby.exe` اسم المنتج/الإصدار/حقوق النشر
  الصحيحة.
- **الأيقونة**: `assets/derby.ico`.
- المخرجات: `COLLECT(...)` في حزمة من نوع one-dir تحمل اسم `Derby`
  (أي `dist/Derby/Derby.exe` مع كل الملفات المعتمدة بجانبه — ولهذا
  يُحلّل `resource_path.py` الخاصية `project_root()` إلى
  `Path(sys.executable).resolve().parent` عند التجميد، دون أي خطوة
  استخراج لـ `_MEIPASS`).

## installer/derby.iss (Inno Setup)

مُجمَّع بواسطة Inno Setup 6 (وليس 5). الأقسام الأساسية:

- **`[Setup]`**: `AppId` هو GUID ثابت، تولَّد مرة واحدة وليس المقصود
  تغييره أبدًا (كسره سيُفسد التحديثات في مكانها). يُثبَّت في
  `{autopf}\Derby` (Program Files، على مستوى الجهاز المشترك، تثبيت
  واحد). `MinVersion=6.1sp1` (الحد الأدنى Windows 7 SP1).
  لا توجد توجيهات معمارية، بحسب أساس التبرير 32-bit أعلاه.
  `PrivilegesRequired=admin` مع
  `PrivilegesRequiredOverridesAllowed=commandline` — يحصل المستخدم
  النهائي العادي على تلقين UAC المعتاد، لكن التحقّق الآلي في
  `tools/build_installer.py` يمكنه تمرير `/CURRENTUSER` لتجاوز رفع
  الصلاحيات في تشغيل بلا واجهة (headless).
- **`[Languages]`**: واجهة المعالج الإنجليزية فقط (`compiler:Default.isl`)؛
  ملف `.isl` عربي غير مُجمَّع مع Inno Setup 6 افتراضيًا والمشروع لا
  يجلبه أبدًا (لا وصول للشبكة في أي مكان بعملية البناء). واجهة
  التطبيق نفسها عربية بالكامل بصرف النظر عن واجهة المُثبِّت.
- **`[CustomMessages]`**: نصوص عربية لثلاثة تنبيهات محددة —
  `UninstallDataNotice` (تُوضِّح أن إزالة التثبيت لا تحذف أبدًا
  `%APPDATA%\Derby` أو `Documents\Derby`)، و `UCRTWarning`، و
  `AddDllDirectoryWarning` (كلاهما خاص بـ Windows 7، وغير مُعطِّل
  للعملية، مجرد تنبيهات توضيحية).
- **`[Files]`**: ينسخ كل شيء من `..\dist\Derby\*` إلى `{app}`.
- **`[Code]`** (سكربت Pascal):
  - `IsWindows7()` — يفحص `GetWindowsVersionEx` بحثًا عن major=6،
    minor=1.
  - `IsUCRTAvailable()` — يفحص إن كانت حمولة هذا البناء نفسها (أو
    مجلد النظام، كبديل احتياطي) تحمل أصلًا ملف
    `api-ms-win-crt-runtime-l1-1-0.dll`، لأن البناء المُجمَّد يحمل
    ملفات DLL لإعادة توجيه UCRT بنفسه (راجع `ensure_ucrt_dlls` في
    `tools/build.py`).
  - `IsAddDllDirectoryAvailable()` — يستكشف وجود `AddDllDirectory` في
    `kernel32.dll` عبر استيراد خارجي مُؤجَّل التحميل، داخل
    try/except، لأن هذه الدالة لا توجد إلا على Windows 7 بعد تطبيق
    KB2533623.
  - `InitializeSetup()` — يعرض التحذيرين الخاصين بـ Windows 7 (غير
    معطِّلين للعملية؛ يستمر التثبيت في كل الأحوال) إذا فشل أي من
    الفحصين.
  - `InitializeUninstallProgressForm()` — يعرض `UninstallDataNotice`،
    بشرط `not UninstallSilent()` بحيث لا تُعلَّق إزالة تثبيت آلية
    `/VERYSILENT` (المستخدَمة من قِبل تحقّق `tools/build_installer.py`
    نفسه) على `MsgBox` غير مُشاهَد.
- لا يوجد أي مدخل `[UninstallDelete]` لـ `%APPDATA%\Derby` أو
  `Documents\Derby` — عمدًا، بحيث لا تلمس إزالة التثبيت أبدًا بيانات
  المستخدم.

## tools/build_installer.py

مخصص لوقت التطوير فقط. الخطوات (`tools/build_installer.py:main`):

1. `regenerate_version_include()` — يُشغِّل
   `tools/write_installer_version.py` لتحديث `installer/version.iss`
   من `derby.__version__`.
2. يبحث عن `ISCC.exe` (`find_iscc()`، يفحص PATH ثم موقعي تثبيت
   افتراضيين). إذا لم يُعثر عليه، يطبع من أين يُمكن الحصول على Inno
   Setup 6 والأمر الدقيق للتجميع اليدوي، ويُعيد رمز الخروج `2` (يُعالَج
   بشكل خاص من `tools/make_release.py`، انظر أدناه) دون فشل صارم.
3. يُجمِّع `installer/derby.iss` إلى
   `release/Derby-Setup-<version>.exe`.
4. `verify_installer()`: يُثبِّت بصمت في مجلد **مؤقت** باستخدام
   `/CURRENTUSER /VERYSILENT /SUPPRESSMSGBOXES /NOICONS /DIR=<temp>`
   (ليس Program Files أبدًا، ولا اختصار حقيقي أبدًا)؛ يُشغِّل
   `Derby.exe --selftest` المُثبَّت مع `DERBY_DATA_DIR`/`DERBY_DOCS_DIR`
   المعزولين الخاصين به و `QT_QPA_PLATFORM=offscreen`؛ يُزيل التثبيت
   بصمت عبر `unins000.exe /VERYSILENT /SUPPRESSMSGBOXES`؛ يستقصي
   (حتى حوالي 5 ثوانٍ) حتى يصبح مجلد التثبيت فارغًا (مع احتساب سلوك
   إزالة المُثبِّت لنفسه بشكل غير متزامن)، ويتأكد أن مجلد بيانات
   الاختبار الذاتي المعزول نفسه لم تمسّه إزالة التثبيت.
5. `print_checksums()` — بصمة SHA-256 للمُثبِّت، تُكتب في
   `release/SHA256SUMS.txt`.

## tools/make_release.py — أمر الإصدار الواحد

الأمر الوحيد للمشروع لإصدار كامل
(`venv32\Scripts\python.exe tools\make_release.py`، مع خيار
`--publish [--yes]`). بذاته، هذا السكربت **لا يلمس git أبدًا، ولا
يدفع (push) أبدًا، ولا يقوم بأي طلب شبكة أبدًا**؛ `--publish` هو
الخيار الوحيد للاشتراك في أي من ذلك. خطوات المعالجة
(`tools/make_release.py:main`):

1. `run_quality_gates()` — `ruff check .` ثم `pytest -q`.
2. `run_build()` — `tools/build.py`.
3. `run_build_installer()` — `tools/build_installer.py`؛ يُعامَل رمز
   الخروج `2` (عدم وجود ISCC) كإلغاء مع إشارة إلى أمر التجميع اليدوي.
4. `write_version_json(version)` — يحسب بصمة SHA-256 **الحقيقية**
   لملف `release/Derby-Setup-<version>.exe` ويكتب
   `release/version.json` مع `version`، و `notes`
   (`"إصدار ديربي {version}"`)، و `download_url` (مُهيَّأ بقالب
   يُشير إلى صفحة GitHub Releases الخاصة بهذا المستودع)، و `sha256`.
5. `write_public_files(manifest)` — يكتب `release/public/version.json`
   (نفس البيان) و `release/public/README.md` (نص بديل قصير يُوضِّح أن
   الملف لا يحتوي على كود مصدري أو بيانات مقهى) — هذه هي المعاينة
   المحمية خصوصيًّا لما سيُدفع إلى فرع `releases`.
6. `run_public_files_check()` — يُشغِّل `tools/check_public_files.py`
   على `release/public/`؛ يُلغي العملية عند أي مشكلة.
7. `print_manual_steps(version)` — يطبع الخطوات اليدوية الدقيقة
   للالتزام/الدفع/إصدار GitHub، أو، إذا تم تمرير `--publish`، يُشغِّل
   `tools/publish_release.py` (يمرّر `--yes` إذا أُعطي) ويُلغي العملية
   إذا فشل.

## tools/publish_release.py

مخصص لوقت التطوير فقط، لا يُستورَد أبدًا من التطبيق، ولا يُعتبر جزءًا
من بناء PyInstaller أبدًا. يستخدم **فقط** `git` و `gh` عبر
`subprocess` — بلا أي مكتبة اتصال شبكي بلغة Python — بما يتوافق مع
روح قاعدة "بلا شبكة" في CLAUDE.md، بصفته أداة تطوير صريحة يُشغِّلها
المالك يدويًّا. هذا السكربت **لا يُبدِّل الفروع أبدًا ولا يلمس شجرة
العمل الرئيسية للمستودع أبدًا**: كل عمل git يحدث في نسخة مستنسخة
منفصلة تحت `build/releases-clone/`.

الشروط المسبقة التي تفحصها `check_preconditions()` (تُلغي العملية مع
رسالة خطأ `PublishError` إنجليزية واضحة عند أول فشل):
- وجود `release/Derby-Setup-<version>.exe`، و
  `release/SHA256SUMS.txt`، و `release/public/version.json` جميعها.
- تطابق `version` في البيان مع `derby.__version__`.
- تطابق `sha256` في البيان مع بصمة ملف المُثبِّت الحقيقي.
- عدم وجود مشاكل يرصدها `tools/check_public_files.check_public_dir()`.
- نجاح كل من `gh --version` و `gh auth status`.
- عدم وجود الوسم (tag) `v<version>` مسبقًا على
  `Dabash99/derpy_cashier` (يرفض نشر نفس الإصدار مرتين).

تسلسل النشر بعد التأكيد (يُطلَب تأكيد إلا إذا مُرِّر `--yes`؛
`--dry-run` يطبع الملخّص ويتوقف):
1. `clone_or_update_working_copy()` — ينفّذ `gh repo clone` إذا لم
   تكن النسخة المستنسخة موجودة بعد، ثم
   `_ensure_releases_branch_checked_out()`، التي تُنشِئ الفرع المحلي
   `releases` إذا كان موجودًا (مع `pull --ff-only` إذا كان موجودًا
   أيضًا على البعيد)، أو تُنشئه من `origin/releases` إذا كان موجودًا
   على البعيد فقط، أو تُنشئه من الصفر كفرع **يتيم** (orphan) (بلا
   تاريخ، بلا كود مصدري) إذا لم يكن موجودًا في أي مكان.
2. `update_working_copy_files(manifest)` — يدمج هذا الإصدار في
   `releases-history.json` (تستبدل `merge_history()` أي صف موجود
   لنفس الإصدار، بحيث لا تُكرِّره إعادة المحاولة مطلقًا)، ويُعيد كتابة
   `version.json`، ويُعيد بناء `README.md` من `README_TEMPLATE`
   (رابط التحميل، بصمة SHA-256، متطلب Windows 7 SP1/10 64-bit،
   ملاحظة SmartScreen "مزيد من المعلومات ← التشغيل مع ذلك"، وجدول
   بكل الإصدارات السابقة).
3. `commit_and_push_if_needed(version)` — يتجاوز الالتزام تمامًا إذا
   كان `git status --porcelain` فارغًا (إعادة محاولة قابلة للتكرار
   بعد فشل جزئي)، وإلا يلتزم بالرسالة `"Release {version}"` ويدفع.
4. `create_github_release(version, manifest)` — ينفّذ
   `gh release create` مع المُثبِّت و `SHA256SUMS.txt` كملحقات،
   بعنوان `"Derby {version}"`، وملاحظات من حقل `notes` في البيان.
5. `verify_release(version, manifest)` — ينفّذ `gh release view ...
   --json assets,url` ويُقارِن حجم كل ملحق منشور بالملف المحلي، ويرفع
   استثناءً إذا اختلفا.

## شكل release/version.json

الملف الحقيقي الحالي (`release/version.json`):

```json
{
  "version": "1.2.0",
  "notes": "إصدار ديربي 1.2.0",
  "download_url": "https://github.com/Dabash99/derpy_cashier/releases/download/v1.2.0/Derby-Setup-1.2.0.exe",
  "sha256": "69be4a266ff4a03736d6e499690879e40dd33582da66f52722241226f9c222ca"
}
```

| الحقل | المعنى |
|---|---|
| `version` | نص إصدار الإصدار؛ يجب أن يُساوي `derby.__version__` وقت النشر (يُفرَض بواسطة `tools/publish_release.py:check_preconditions`). |
| `notes` | ملاحظة إصدار عربية قصيرة، مُهيَّأة كقالب `"إصدار ديربي {version}"`. |
| `download_url` | رابط مباشر لملف المُثبِّت `.exe` كمَلحَق على إصدار GitHub الموسوم لهذا المستودع؛ يجب أن يكون على مضيف مسموح به
  (`derby/core/updates/version_logic.py:ALLOWED_DOWNLOAD_HOSTS`، يُشار إليه من
  `tools/write_version_json.py`). |
| `sha256` | بصمة SHA-256 لملف المُثبِّت `.exe`، مُحسَّبة مجددًا من الملف الحقيقي (لا تُحرَّر يدويًا أبدًا) — هي الشيء الوحيد الذي يتحقق منه زر "فحص التحديثات" اليدوي في ديربي عند تحميل الملف. |

هذا الملف نفسه بالضبط (أو نسخته في `release/public/`) هو أيضًا ما
يُقيِّده `tools/check_public_files.py` على المفاتيح
`{"version", "notes", "download_url", "sha256"}` بالضبط، ويفحص
`notes` و `download_url` بحثًا عن أي شيء يُشبه مسار مستخدم ويندوز
حقيقي، أو `%APPDATA%`، أو عنوان بريد إلكتروني، أو تسلسل من 10 أرقام
فأكثر (رقم هاتف) — راجع
`tools/check_public_files.py:_SUSPICIOUS_PATTERNS`.

## سكربتات مساعدة

| السكربت | الدور |
|---|---|
| `tools/version_info.py` | يبني مورد معلومات إصدار ويندوز الخاص بـ PyInstaller (`CompanyName`، `FileDescription`، `FileVersion`، إلخ) من `derby.__version__`، ويستخدمه `derby.spec`. |
| `tools/write_installer_version.py` | يكتب `installer/version.iss` (`#define MyAppVersion "..."`) من `derby.__version__`؛ يُشغَّل تلقائيًّا من `tools/build_installer.py`. |
| `tools/write_version_json.py` | أداة معاينة سريعة لوقت التطوير تكتب `release/version.json` مباشرة (باستخدام بصمة SHA-256 بديلة كلها أصفار إذا لم يُبنَ أي مُثبِّت بعد) — صريحةً **ليست** للإصدارات الحقيقية؛ `tools/make_release.py` هو المسار الحقيقي. |
| `tools/check_public_files.py` | حارس الخصوصية، قابل للاستخدام منفردًا أو كمكتبة (`check_public_dir()`)، تستخدمه كل من `make_release.py` و `publish_release.py` على `release/public/` ونسخة فرع `releases` المستنسخة على التوالي. |

## غير مؤكد

- عُدِّدت `tools/make_installer_images.py`، و
  `tools/make_user_guide_pdf.py`، و `tools/preview_screens.py`، و
  `tools/render_assets.py`/`make_icon.py` في البنية العامة لمجلدات
  CLAUDE.md ولكن لم تُقرأ في هذه الجولة؛ سلوكها الدقيق غير مُوثَّق
  هنا.
- لم يُتحقَّق بشكل مستقل من إصدار وقت تشغيل PySide2/Qt الدقيق
  المُجمَّع (مقارنة بتثبيت 5.15.2.1 المذكور في CLAUDE.md) مقابل ملف
  requirements/lock.
- لم تُفحَص محتويات `installer/redist/`.
