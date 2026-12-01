# ركن البلايستيشن (PlayStation Corner)

## جدول المحتويات

1. [شاشة البلايستيشن](#شاشة-البلايستيشن)
2. [لوحة إدارة الأجهزة](#لوحة-إدارة-الأجهزة)
3. [منطق التسعير](#منطق-التسعير)
4. [الماتشات (ماتشات)](#الماتشات-ماتشات)
5. [الدفع المقدم، العدّاد التنازلي، والمنبّه (دفع مقدم)](#الدفع-المقدم-العدّاد-التنازلي-والمنبّه-دفع-مقدم)
6. [إغلاق التطبيق / تعطّله أثناء الجلسة](#إغلاق-التطبيق--تعطّله-أثناء-الجلسة)
7. [مخططات التدفق](#مخططات-التدفق)
8. [غير مؤكَّد](#غير-مؤكَّد)

---

## شاشة البلايستيشن

تعرض `derby/features/playstation/playstation_screen.py:PlaystationScreen` بطاقة
واحدة لكل جهاز نشط، في شبكة من 3 أعمدة قابلة للالتفاف داخل منطقة تمرير
(`_GRID_COLUMNS = 3`، `playstation_screen.py:41`)، بالإضافة إلى تبويب "إدارة
الأجهزة" (`PsDeviceManagementPanel`) مخصّص للمالك فقط، ومحكوم بشرط
`permissions.manage_ps_devices(user["role"])`
(`playstation_screen.py:283-286`).

يتحكّم `QTimer` واحد مشترك بفاصل ثانية واحدة (`playstation_screen.py:266-268`)
في تحديث جميع البطاقات، لكنه لا يعمل إلا عندما يكون هناك جهاز واحد على الأقل
لديه جلسة قيد التشغيل فعليًا — فالدالة `_update_timer_state` تُشغّله/توقفه
بناءً على `card.has_running_session()` (`playstation_screen.py:328-333`)،
وذلك للحفاظ على خفّة التطبيق على جهاز ضعيف، وفقًا لتعليق الكود في أعلى الملف.

### حالات بطاقة الجهاز والأزرار

كل `_DeviceCard` (`playstation_screen.py:45`) يقرأ الحالة الحيّة من
`ps_service.current_state(conn, device_id)` في كل `refresh()`
(`playstation_screen.py:135-187`)، ويعرض واحدة من أربع حالات:

| الحالة | الشرط | الأزرار الظاهرة |
|---|---|---|
| قيد التشغيل | `state["running_session"]` ليست `None` | إخفاء تشغيل فردي/مشترك؛ ظهور "تحويل لفردي/مشترك" (تبديل)، "إيقاف"، "ضبط وقت البدء"، "فتح الفاتورة" |
| متوقف مع وجود فاتورة (بها عناصر) | لا جلسة قيد التشغيل، الفاتورة موجودة، و `orders_repo.list_order_items(...)` غير فارغة | أزرار البدء، "فتح الفاتورة"، "نقل" |
| فاتورة فارغة (لا عناصر متبقية) | الفاتورة موجودة لكنها بلا عناصر (تم إلغاء سطر `ps_time` الوحيد فيها) | أزرار البدء، "إغلاق الفاتورة الفارغة" (إغلاق بضغطة واحدة، بلا موافقة) |
| حرّ | لا توجد فاتورة على الإطلاق | أزرار البدء فقط |

ربط الأزرار بدقّة (`playstation_screen.py:96-124`):

- **تشغيل فردي** / **تشغيل مشترك** (`_start_single_button` /
  `_start_multi_button`) → `self._on_start(ps_service.MODE_SINGLE /
  MODE_MULTI)` → `ps_service.start_session` (`playstation_screen.py:201-209`).
  الأخطاء تُعرض مضمَّنة في الشاشة: `DeviceRateNotSetError` (السعر صفر/غير
  محدَّد لهذا الوضع) أو `SessionRunningError` (الجهاز لديه بالفعل جلسة قيد
  التشغيل) — `ps_service.py:43-51`.
- **تحويل لفردي/مشترك** (زر التبديل، يتغيّر نصّه حسب الوضع الحالي،
  `playstation_screen.py:164-166`) → `_on_switch` → `ps_service.switch_mode`.
  يقوم هذا بـ **إيقاف الجلسة الحالية باعتباره إيقافًا غير نهائي**
  (`is_final=False`، أي لا يُطبَّق الحد الأدنى لـ30 دقيقة هنا أبدًا — انظر
  قسم التسعير)، ثم يبدأ فورًا جلسة جديدة بالوضع الآخر على نفس الفاتورة
  (`ps_service.py:66-90`). يرفع `DeviceRateNotSetError` إن كان سعر الوضع
  الجديد غير محدَّد.
- **إيقاف** (`_stop_button`، بتصميم تحذيري) → `_on_stop` →
  `ps_service.stop_session` → `_stop_session_internal(..., is_final=True)`
  (`ps_service.py:93-107, 130-149`): يحتسب فاتورة الجزء الأخير من الزيارة
  (مطبِّقًا الحد الأدنى لكل زيارة إن لزم)، ويكتب سطر `order_items` واحد من
  نوع `ps_time`، ويحدّث سطر الجلسة، ويعيد حساب إجماليات الفاتورة، ثم يُثبّت
  (commit).
- **ضبط وقت البدء** (adjust start) → يفتح `PsAdjustStartDialog` (ظاهر/مفيد
  فقط أثناء التشغيل، `playstation_screen.py:196, 230-233`).
- **فتح الفاتورة** (open invoice) → `_on_open_invoice` → يصدر إشارة
  `order_opened(order["id"])`، التي تُعاد بثّها من `PlaystationScreen` إلى
  الصدفة (shell) للتوجيه إلى شاشة الطلب/السلة
  (`playstation_screen.py:235-238, 316`).
- **نقل** (move، تظهر فقط عند حالة متوقف-مع-فاتورة) → `_on_move` → يفتح
  `MoveOrderDialog` مقيَّدًا بأهداف `("table", "device")`
  (`playstation_screen.py:247-254`).
- **إغلاق الفاتورة الفارغة** (close empty invoice، تظهر فقط لفاتورة متبقية
  فارغة) → `_on_close_empty_invoice` → `orders_service.cancel`، بلا حاجة
  لموافقة المالك (`playstation_screen.py:240-245`).

### حالات الفراغ / الأخطاء

- **لا توجد أجهزة**: تبني `reload()` صفر بطاقات في الشبكة فقط
  (`playstation_screen.py:307-321`) — لا تُعرض أي رسالة بديلة صريحة لـ"لا
  توجد أجهزة"؛ تبقى منطقة الشبكة فارغة ببساطة. *(انظر قسم غير مؤكَّد)*
- **جهاز مشغول بالفعل** (بدء تشغيل أثناء جلسة قائمة): يُمنع هذا على مستوى
  طبقة الخدمة بواسطة `SessionRunningError` قبل أي كتابة في قاعدة البيانات
  (`ps_service.py:49-50`)، ويظهر كنص أحمر مضمَّن عبر `_error_label`. لا توجد
  حالة "مشغول" منفصلة تُعرض في الشبكة نفسها لأن البطاقة تعكس دائمًا فاتورة
  جهاز واحد، فتبدو البطاقة ببساطة "قيد التشغيل" بدلًا من أن تظهر كفتحة حرّة.
- **السعر غير مضبوط**: بدء جلسة على جهاز يكون سعره المعني `0` يرفع
  `DeviceRateNotSetError` برسالة عربية هي
  `ar.PS_ERROR_RATE_NOT_SET.format(mode=...)` (`ps_service.py:46-48`).

---

## لوحة إدارة الأجهزة

`derby/features/playstation/ps_device_management_panel.py:PsDeviceManagementPanel`
هي قائمة CRUD بسيطة، مخصّصة للمالك فقط (محكومة من الشاشة الأم، وليست من
داخل اللوحة نفسها). كل الإجراءات يتبعها `reload()` وإصدار
`devices_changed.emit()`:

- **إضافة جهاز** (add device) → `_on_add` → `ps_service.add_device` →
  `ps_devices_repo.create_device(conn, name)` مع ضبط كلا السعرين على 0
  افتراضيًا (`ps_device_management_panel.py:135-143`،
  `ps_devices_repo.py:13-23`). يُرفض الاسم الفارغ من جانب الواجهة
  (`ar.PS_DEVICE_ERROR_NAME_REQUIRED`).
- **إعادة تسمية** (rename) → `_on_rename` → `ps_service.rename_device`
  (`ps_device_management_panel.py:145-155`).
- **حفظ الأسعار** (save rates) → `_on_save_rates` → يحلّل كلا حقلي السعر
  باستخدام `parse_product_price` (محلِّل القيم النقدية)، ثم يستدعي
  `ps_service.set_rates`، الذي يضبط `single_rate_piasters_per_hour` و
  `multi_rate_piasters_per_hour` بشكل مستقل لكل جهاز
  (`ps_device_management_panel.py:157-169`، `ps_service.py:242-258`). هذا هو
  "وضع التسعير لكل جهاز": كل جهاز يحمل سعره الساعي الخاص للفردي والمشترك؛
  لا يوجد وضع تسعير آخر لكل جهاز (مثلًا لا يوجد وضع سعر ثابت أو متدرّج).
- **تحريك لأعلى/لأسفل** (move up/down) → `_on_move` →
  `ps_service.move_device` → `ps_devices_repo.move_device` يُبدِّل
  `sort_order` مع الجهاز المجاور (`ps_device_management_panel.py:171-177`،
  `ps_devices_repo.py:56-69`).
- **تعطيل/تفعيل** (deactivate/reactivate) → `_on_toggle_active` →
  `ps_service.set_device_active`. تعطيل جهاز لديه فاتورة مفتوحة أو جلسة قيد
  التشغيل يُرفض برفع `SessionRunningError` ← يُعرض كـ
  `ar.PS_DEVICE_ERROR_CANNOT_DISABLE_BUSY`
  (`ps_device_management_panel.py:179-190`، `ps_service.py:261-267`). هذا
  مذكور صريحًا في docstring الوحدة بوصفه "القاعدة التجارية الوحيدة بعد عمليات
  CRUD البسيطة" (`ps_device_management_panel.py:1-4`).
- أصبح زر **حفظ الأسعار** يحفظ الآن **زوجين من الأسعار بضغطة واحدة**:
  الأسعار الساعية (`ps_service.set_rates`، بلا تغيير) وسعرَي الماتش
  الثابتين (`ps_service.set_match_prices`،
  `ps_device_management_panel.py:172-180`)، كلٌّ في صفّ `QLineEdit`
  خاص به (`PS_DEVICE_SINGLE_MATCH_PRICE_LABEL`/
  `PS_DEVICE_MULTI_MATCH_PRICE_LABEL`، أُضيف أسفل صفّ السعر الساعي). لا
  يُدمَج الحفظان في مدخل تدقيق واحد — لا تزال `set_rates` تسجّل
  `"ps_device_rate_changed"` عبر `audit_repo.log` مباشرة، بينما تسجّل
  `set_match_prices` مدخلًا مستقلًا `"ps_match_price_changed"` عبر
  `audit_service.log` (خطورة WARNING، مع الأسعار قبل/بعد في `details`)
  — انظر [الماتشات](#الماتشات-ماتشات) أدناه.

الأجهزة المعطَّلة تُستبعد من الشبكة الحيّة (`list_devices(conn,
active_only=True)` في `playstation_screen.py:314`) لكنها تظهر (بإضافة لاحقة
"(غير نشط)") في قائمة الإدارة (`ps_devices_repo.list_devices` بدون أي فلتر،
`ps_device_management_panel.py:114-116`).

---

## منطق التسعير

جميع العمليات الحسابية الخالصة موجودة في
`derby/features/playstation/pricing.py`، بلا أي اعتماد على قاعدة البيانات
أو Qt، وفقًا لـ docstring الوحدة ("كل شيء حسابات أعداد صحيحة على
بياسترات/دقائق/ثوانٍ").

### القيم المُهيَّأة

تُقرأ من `settings_repo` عند لحظة الفوترة، في `ps_service.py:28-37`:

- `ps_min_minutes` — القيمة الافتراضية `"30"` ← الحد الأدنى لكل زيارة
  وهو 30 دقيقة (`ps_service.py:28-29`).
- `rounding_step_egp` — القيمة الافتراضية `"5"`، تُحوَّل إلى بياسترات
  (`* 100`) في `_rounding_step_piasters` (`ps_service.py:32-33`). **هذا
  يؤكّد أن خطوة التقريب هي إعداد (قيمة قابلة للتعديل) وليست مُثبّتة في
  الكود**، مع أن قيمتها الافتراضية هي 5 جنيهات.
- `ps_long_session_hours` — القيمة الافتراضية `"6"` ← تُستخدَم فقط لعلَم
  واجهة "جلسة طويلة" (long-session)، لا للتسعير (`ps_service.py:36-37`).

### actual_minutes_from_seconds

```python
def actual_minutes_from_seconds(elapsed_seconds: int) -> int:
    elapsed_seconds = max(0, elapsed_seconds)
    minutes = (elapsed_seconds + 59) // 60
    return max(1, minutes)
```
(`pricing.py:9-14`) — الوقت المنقضي يُقرَّب للأعلى (`ceil`) إلى أقرب دقيقة
كاملة، بحد أدنى دقيقة واحدة، وأي وقت منقضٍ سالب (إذا تحرّكت ساعة النظام
للخلف) يُثبَّت عند 0 قبل هذه الخطوة.

### قاعدة الحد الأدنى لـ30 دقيقة

```python
def billed_minutes_for_session(prior_billed_total, this_actual_minutes, min_minutes, is_final):
    if not is_final:
        return this_actual_minutes
    if prior_billed_total + this_actual_minutes >= min_minutes:
        return this_actual_minutes
    return min_minutes - prior_billed_total
```
(`pricing.py:17-28`). docstring هذه الدالة واضح بشأن القاعدة: الحد الأدنى
لكل زيارة (`settings.ps_min_minutes`) يُطبَّق **مرّة واحدة فقط لكل فاتورة**،
وفقط عند الإيقاف النهائي للزيارة، عن طريق استكمال دقائق الفوترة لهذا الجزء
النهائي الواحد حتى يصل إجمالي الدقائق *المتراكم* للزيارة إلى الحد الأدنى.
تبديل الوضع (`is_final=False`، من `switch_mode`) يحتسب دائمًا الدقائق
الفعلية فقط — بلا أي استكمال أبدًا — وبمجرد أن يكون إيقاف نهائي سابق قد بلغ
الحد الأدنى، فإن `prior_billed_total` وحده يحقّق الشرط الأول فلا يُعاد تطبيق
الحد الأدنى على إيقاف نهائي لاحق لنفس الفاتورة. القيمة `prior_billed_total`
تأتي من `ps_sessions_repo.sum_billed_minutes_for_order`، التي تجمع
`billed_minutes` للجلسات المتوقفة وغير الملغاة في هذه الفاتورة
(`ps_sessions_repo.py:55-63`).

### التقريب — لكل سطر، لا لكل زيارة

```python
def ps_price(hourly_rate_piasters: int, billed_minutes: int, step_piasters: int) -> int:
    """price = hourly_rate x billed_minutes / 60, rounded to the nearest step."""
    return ps_session_price_piasters(hourly_rate_piasters, billed_minutes, step_piasters)
```
(`pricing.py:31-33`)، والتي تُفوِّض إلى
`derby/core/utils/money.py:ps_session_price_piasters`:

```python
def ps_session_price_piasters(hourly_rate_piasters, minutes, step_piasters=DEFAULT_ROUNDING_STEP_PIASTERS):
    """price = hourly_rate x minutes / 60, rounded to the nearest step.

    Uses integer math throughout (scaled by 60) to avoid float error before
    the final rounding step.
    """
    exact_scaled_by_60 = hourly_rate_piasters * minutes  # == price_piasters * 60
    quotient, remainder = divmod(exact_scaled_by_60, 60)
    if remainder * 2 >= 60:
        quotient += 1
    return round_to_nearest(quotient, step_piasters)
```
(`money.py:76-86`).

يُستدعى `ps_price` / `ps_session_price_piasters` مرّة واحدة بالضبط لكل جزء
من جلسة، داخل `_billed_minutes_and_price` (`ps_service.py:110-114`)، التي
تُستدعى بدورها مرّة واحدة لكل عملية `stop_session` أو `switch_mode`
(`ps_service.py:99, 79`). ولأن الدالة تأخذ فقط `billed_minutes` لذلك الجزء
الواحد وتقرِّب فورًا، فإن **كل سطر جلسة (فردي أو مشترك) يُقرَّب إلى أقرب
`rounding_step_egp` بشكل مستقل** — فزيارة متعددة الجلسات (مثل تبديل
فردي←مشترك←فردي، حيث يُنشئ كل تبديل سطر `ps_time` خاصًا به في الفاتورة) هي
*مجموع سطور مُقرَّبة مسبقًا بالفعل*، وليست تقريبًا واحدًا يُطبَّق على
إجمالي الزيارة. هذا يطابق القاعدة المذكورة حرفيًا في اتفاقية "PlayStation
session pricing" في `CLAUDE.md`، والكود والمستند متّفقان.

كل جزء يُوقَف يصبح سطر `order_items` مستقلًا من نوع `"ps_time"`
(`orders_repo.create_order_item(..., "ps_time", ...)`،
`ps_service.py:138-141`)، يحمل السعر المُقرَّب مسبقًا باعتباره سعر الوحدة
وإجمالي السطر معًا (`create_order_item(..., price, 1, price, note, ...)`).

---

## الماتشات (ماتشات)

سطر "ماتش" بسعر ثابت هو **مسار فوترة ثانٍ ومستقل لكل جهاز** — يوجد
بجانب (لا بدلًا من) جلسات الفردي/المشترك الساعية الموصوفة أعلاه. كل
جهاز يحمل سعرَيه الخاصَّين `single_match_price_piasters`/
`multi_match_price_piasters` (الترحيل 0018)، يُضبطان من لوحة إدارة
الأجهزة (انظر فقرة "حفظ الأسعار" أعلاه)، بشكل مستقل تمامًا عن أسعاره
الساعية.

### نموذج الفوترة

- زرَّا **ماتش فردي** / **ماتش مشترك** على بطاقة الجهاز (في
  `_DeviceCard` بملف `playstation_screen.py`، أُضيفا بجانب ملصق السعر
  الساعي) يستدعيان `ps_service.add_match(conn, device_id, mode,
  user_id)` (`ps_service.py:239-291`)، التي تبحث عن سعر الماتش
  *الحالي* لهذا الجهاز وهذا الوضع (`_match_price_for_mode`،
  `ps_service.py:216-217`)، وإن كان `> 0` تُنشئ (أو تزيد) سطر
  `order_items` واحد من نوع `kind='ps_match'` على الفاتورة الحالية
  للجهاز (`orders_service.get_or_create_device_order` — نفس "فاتورة
  الجهاز" التي تُنشأ بتكاسل ويتشاركها كل سطر `ps_time` ساعي وكل سطر
  منتج عادي). إن كان السعر `0` (غير مضبوط)، يظهر الزر **معطَّلًا** مع
  تلميح (`ar.PS_ERROR_MATCH_PRICE_NOT_SET`) بدل أن يرفع خطأ فقط عند
  الضغط — بما يُماثل كيف يُعطِّل سعر ساعي غير مضبوط أزرار البدء.
- **لا يُطبَّق عليه الحد الأدنى للزيارة أبدًا ولا يُقرَّب أبدًا.** قواعد
  `billed_minutes_for_session`/`ps_price` في `pricing.py` تنطبق فقط على
  جلسات `ps_time`؛ يُحتسَب الماتش بسعره المحفوظ بالضبط — `qty × price`
  كإجمالي السطر — بصفر `actual_minutes`/`billed_minutes` **وبلا أي سطر
  `ps_sessions` على الإطلاق** (له جدوله الخاص، `ps_matches` — انظر
  `12-database.md`). تعليق قسم الوحدة أعلى `ps_service.add_match` يذكر
  هذا بوضوح: "fixed price, no minimum, no rounding, zero minutes"
  (`ps_service.py:213`).
- **قاعدة الدمج**: الضغط على نفس زر الوضع مرّة أخرى، بسعر الجهاز
  *الحالي*، يزيد `order_items.qty` للسطر النشط الموجود بمقدار 1
  (`ps_matches_repo.find_active_line`، مفتاحها `(order_id, device_id,
  mode, price_snapshot_piasters)`، مدعومة بفهرس فريد جزئي مطابق
  `idx_ps_matches_active_line` — الترحيل 0018) بدل إنشاء سطر ثانٍ. وإن
  تغيَّر سعر الماتش لهذا الوضع منذ إضافة سطر سابق، يبدأ الضغط التالي
  سطرًا **جديدًا منفصلًا** بالسعر الجديد — `price_snapshot_piasters` لكل
  سطر مُجمَّد لحظة إنشائه، بنفس انضباط اللقطة (snapshot) المُطبَّق على
  `ps_sessions.rate_snapshot_piasters_per_hour`.
- **العدّ الحيّ**: تجمع `ps_service.match_counts_for_order`
  (`ps_service.py:225-236`) `order_items.qty` لكل سطر نشط (لا عدد صفوف)
  حسب الوضع، ويُعرَض على بطاقة الجهاز كـ `ar.PS_MATCH_COUNTS_LABEL`
  ("ماتشات: فردي N — مشترك M")، ومجددًا في التقارير/نص الإقفال بنفس
  التفصيل لكل جهاز وبالإجمالي — انظر `09-closing-backup-reports.md`.

### الأسعار على مستوى الجهاز

كلا سعرَي الماتش يعيشان في `ps_devices`
(`single_match_price_piasters`، `multi_match_price_piasters`، الترحيل
0018) ويُضبطان من المالك عبر `PsDeviceManagementPanel` — انظر فقرة
"حفظ الأسعار" في [لوحة إدارة الأجهزة](#لوحة-إدارة-الأجهزة) أعلاه لمعرفة
كيفية تقسيم الحفظ/التدقيق بالضبط.

### قاعدة الدمج / الحذف (بموافقة المالك بالرقم السري)

حذف سطر ماتش، من السلة (`CartPanel._on_remove_match`،
`cart_panel.py:268-291`)، يطلب تأكيدًا أولًا دومًا
(`ar.POS_REMOVE_MATCH_CONFIRM_TITLE`، مع
`POS_REMOVE_MATCH_LINE_CONFIRM_MESSAGE` لحذف السطر كاملًا أو
`POS_REMOVE_MATCH_ONE_CONFIRM_MESSAGE` لحذف وحدة واحدة من سطر متعدد
الكمية)، ثم يتطلّب **موافقة بالرقم السري من المالك لأي طالب غير
المالك** (`ask_for_owner_pin`) قبل استدعاء `ps_service.remove_match`
(`ps_service.py:294-343`) — **بنفس آلية الموافقة المستخدَمة لحذف سطر
`ps_time`** بالضبط، لا تُوافَق أبدًا من الكاشير نفسه بصرف النظر عن
الكمية. وبخلاف سطر `ps_time` (يُحذَف كاملًا فقط دومًا)، يدعم سطر الماتش
**الحذف الجزئي**: زرّه "−" الخاص يحذف وحدة واحدة في كل مرّة
(`qty_to_remove=1`)؛ وزرّه "حذف" يحذف السطر كاملًا
(`qty_to_remove=item["qty"]`). حذف آخر وحدة من السطر يُعلِّم سطر
`ps_matches` الخاص به كملغًى (`ps_matches_repo.mark_voided` — لا يُحذَف
أبدًا، بنفس انضباط `ps_sessions_repo.mark_voided`) ويحذف سطر
`order_items`؛ وحذف عدد أقل من الوحدات يقلّص كمية/إجمالي السطر في مكانه
فقط.

ملاحظات التكلفة/التقارير، للاكتمال: تضبط `stock_service.
apply_sale_deductions` قيمة `cost_at_sale_piasters = 0` لسطر
`ps_match` (لا مخزون، ولا تكلفة كهرباء/استهلاك بالساعة — تلك تنطبق فقط
على *الوقت* المحتسَب، `stock_service.py:211-215`)؛ وتضمّ
`reports_repo.list_ps_match_rows` / `report_service._aggregate_ps_matches`
إيراد الماتشات **إلى داخل** إيراد كل جهاز من إيراد البلايستيشن مع
ترك `minutes` دون تغيير (الماتش يضيف دائمًا صفر ساعة بلايستيشن) —
الأرقام الكاملة في `09-closing-backup-reports.md` و `12-database.md`.

---

## الدفع المقدم، العدّاد التنازلي، والمنبّه (دفع مقدم)

يدفع العميل مبلغًا ثابتًا **مقدَّمًا**؛ يتحوَّل إلى دقائق بالسعر الساعي
*الحالي* للوضع المختار، ويُشغِّل عدّادًا تنازليًا محفوظًا على بطاقة
الجهاز (وشريط تنبيه أعلى النافذة)، ويُصدر منبِّهًا عند انتهاء الوقت.
هذا مسار فوترة بلايستيشن **ثالث** (إلى جانب الجلسات الساعية والماتشات)،
يُتابَع في جدوله الخاص، `ps_prepaid_timers` (الترحيل 0019) — انظر
`12-database.md`.

### الحوار ← إنشاء الجلسة والفاتورة بشكل ذرّي

- **ابدأ بمبلغ مدفوع** (`ar.PS_PREPAID_START_BUTTON`، يظهر فقط إن لم
  يكن للجهاز عدّاد دفع مقدم قيد التشغيل) يفتح `PsPrepaidDialog`
  (`ps_prepaid_dialog.py`): محدِّد وضع (يتذكّر آخر وضع مُستخدَم عبر
  `settings.ps_prepaid_last_mode`)، وحقل مبلغ بإدخال حرّ (بالجنيه) مع
  أزرار سريعة 10/20/30/50/100 جنيه، ومحدِّد طريقة دفع (نقدي/إنستاباي)،
  وملصق معاينة حيّ (`ar.PS_PREPAID_PREVIEW_LABEL`، "= N دقيقة
  (rate/ساعة)")، وحقل رقم سري للمالك يظهر دومًا لطالب غير المالك (يُطبَّق
  فعليًا فقط إن كانت الدقائق الناتجة أقل من `settings.ps_min_minutes` —
  نفس نمط "يظهر دومًا حتى لا يُفاجئ الكاشير بظهوره وسط العملية" المُطبَّق
  في حوار الخصم).
- التأكيد يستدعي `ps_service.start_prepaid_session`
  (`ps_service.py:516-569`): يرفض سعرًا يساوي 0 لهذا الوضع
  (`DeviceRateNotSetError`)، وجهازًا يُشغِّل بالفعل جلسة ساعية أو عدّاد
  دفع مقدم آخر (`SessionRunningError`)، ومبلغًا لا يكفي لشراء دقيقة
  واحدة حتى بالسعر الحالي (`InvalidPrepaidAmountError`، غير قابل
  للموافقة أبدًا — بخلاف الحد الأدنى للزيارة الذي يمكن للمالك/بالرقم
  السري تجاوزه). الدقائق تُحسَب بـ
  `pricing.minutes_for_amount(amount_piasters, rate) = floor(amount_piasters
  × 60 / hourly_rate_piasters)` — حسابات أعداد صحيحة خالصة، **لا تُقرَّب
  أبدًا إلى `rounding_step_egp`** (ذلك يطبَّق فقط على فاتورة جلسة
  ساعية).
- يمرّ كلٌّ من البدء الأولي وأيّ "تمديد بمبلغ" لاحق عبر نفس الدالة
  المساعِدة الخاصة، `_create_prepaid_event` (`ps_service.py:448-513`)
  — **معاملة ذرّية واحدة**: تُنشئ سطر `ps_prepaid_timers` (فقط عند أول
  حدث، لا عند التمديد)، وفاتورة مخصَّصة تُنشَأ **مدفوعة بالفعل**
  (`orders_repo.create_order_paid`: `status='paid'` مباشرة، لا تمرّ
  أبدًا بحالة `'open'` — فلا تلمس أبدًا
  `idx_orders_one_open_per_device`، وتبقى حسابات المشروبات/الماتشات
  العادية للجهاز، إن وُجدت، مستقلة تمامًا وقابلة للدفع بشكل منفصل)،
  وسطر `order_items` واحد من نوع `ps_time`، وسطر `ps_sessions`
  **نهائي** عبر `ps_sessions_repo.create_prepaid_event`
  (`is_prepaid=1`، و `started_at_utc == stopped_at_utc` == توقيت
  الحدث، و `is_final=1`، و `actual_minutes == billed_minutes == الدقائق
  التي اشتراها هذا الحدث بالضبط`)، إضافةً إلى خصم المخزون المعتاد
  (`stock_service.apply_sale_deductions`)، وقيد في درج النقدية إن
  دُفع نقدًا — يُثبَّت كل ذلك معًا أو يُتراجَع عنه معًا، فلا يمكن أبدًا
  لعطل في منتصف الطريق أن يترك عدّادًا نصف-محتسَب (مؤكَّد بحالة الفشل
  المحاكاة في `tests/test_ps_prepaid.py`). ولأن كل حدث مالي هو سطر
  `ps_sessions` نهائي مستقل بذاته (لا إجمالي متراكم يُحدَّث في مكانه)،
  فإن كل استعلام *موجود* من قبل لتقارير/تكلفة `ps_time`
  (`reports_repo.list_ps_item_rows`، و `_ps_item_cost` في
  `stock_service`، …) يستوعب إيراد الدفع المقدم و"ساعات البلايستيشن =
  الدقائق المباعة" بشكل صحيح تلقائيًا، بجمع كل سطر على حدة تمامًا كما
  كان يفعل دائمًا — فلم تكن هناك حاجة لأي تغيير في منطق التجميع هذا.

### العدّاد التنازلي

الوقت المتبقي/الزائد **يُشتَق دائمًا**، وليس عدّادًا في الذاكرة أبدًا:
تحسب `pricing.remaining_and_overtime_seconds(started_at,
planned_minutes, now)` (`pricing.py:50-60`) القيمة `end_at = started_at
+ planned_minutes` وتُعيد `(max(0, remaining), max(0, -remaining))`،
حيث `started_at` هي `started_at_utc` المحفوظة للعدّاد و
`planned_minutes` هي `ps_sessions_repo.sum_minutes_for_prepaid_timer` —
مجموع `actual_minutes` لكل الأحداث المرتبطة (البدء وكل تمديد) لهذا
العدّاد. هذا دقيق فورًا بعد إعادة تشغيل التطبيق أو إعادة إقلاع الجهاز،
حتى لعدّاد منتهٍ بالفعل. تعرضه بطاقة الجهاز عبر `_format_mmss_or_hmmss`
(`MM:SS`، أو `H:MM:SS` بعد تجاوز ساعة) مع `QProgressBar` (مداه 0–1000)
يتتبّع الكسر المنقضي من الوقت المخطَّط.

### التنبيه المسبق

مرّة واحدة لكل عدّاد، عندما يكون `remaining_seconds <=
settings.ps_prewarn_minutes × 60` (القيمة الافتراضية 5 دقائق؛ `0`
يُعطِّل هذا) **و** لم يسبق تنبيه هذا العدّاد
(`ps_prepaid_timers.prewarned_at_utc IS NULL`): يُشغِّل المُجدوِل على
مستوى التطبيق (انظر أدناه، و `13-background-timers.md`) صوت
`ps_alarm_sound.play_prewarn()` مرّة واحدة (إن كانت
`settings.ps_alarm_sound_enabled` مفعَّلة) ويُعلِّم `prewarned_at_utc`
(`ps_service.mark_prepaid_prewarned`) فلا يتكرّر لهذا العدّاد أبدًا —
فقط التمديد (الذي يستدعي
`ps_prepaid_timers_repo.clear_alarm_state`) يمكنه إعادة تأهيله للتنبيه
المسبق مجددًا، لأن العدّاد يملك وقتًا متبقيًا جديدًا فعليًا حينها.

### منبّه الانتهاء

عندما يصبح `remaining_seconds <= 0` ولم يُسكَت المنبّه بعد
(`alarm_acknowledged_at_utc IS NULL`، أي أن `should_alarm` في
`prepaid_timer_state` صحيحة): يُعيد المُجدوِل على مستوى التطبيق بفاصل
ثانية واحدة (`AppController._on_prepaid_tick` في `app.py`) تشغيل صوت
`ps_alarm_sound.play_alarm()` كل `settings.ps_alarm_repeat_seconds`
(القيمة الافتراضية 10) ويُحرِّك أمرين ظاهرين معًا — **شريط تنبيه غير
مُعطِّل أعلى النافذة** (`PrepaidAlarmBanner`، ظاهر من *أي* شاشة، لا
البلايستيشن فقط) وعلى بطاقة الجهاز نفسها أثناء فتح شاشة البلايستيشن،
**خلفية تومض بالأحمر**
(`QFrame[variant="card"][prepaidAlarm="true"]`، تُبدَّل تشغيلًا/إيقافًا
كل ثانية بواسطة `PlaystationScreen._tick` — انظر
`13-background-timers.md`). كلا السطحين يقدِّمان نفس إجراءات الحلّ
الأربعة.

### تم / إنهاء الجلسة / تمديد بمبلغ / كمّل بالساعة

تظهر نفس الإجراءات الأربعة على بطاقة الجهاز (أثناء الانتهاء/التنبيه أو
أثناء العدّ التنازلي، حسب قواعد الظهور أدناه) وعلى
`PrepaidAlarmBanner`:

| الإجراء | ثابت الزر | استدعاء الخدمة | التأثير |
|---|---|---|---|
| تم | `PS_PREPAID_ACK_BUTTON` | `ps_service.acknowledge_prepaid_alarm` | يُسكِت الصوت + الومض (يظهر فقط حين تكون `should_alarm` صحيحة) — يبقى العدّاد منتهيًا/متجاوزًا حتى يُحسَم فعليًا بأحد الإجراءات الثلاثة التالية. |
| إنهاء الجلسة | `PS_PREPAID_STOP_BUTTON` | `ps_service.stop_prepaid_session` | إيقاف مبكّر أو متأخّر: ما دُفع بالفعل يبقى مدفوعًا (بلا استرداد تلقائي)؛ تبقى الدقائق المُسجَّلة هي كامل المقدار المخطَّط. فقط العدّاد الحيّ يتوقّف (`ended_reason='stopped_early'`). ظاهر دومًا أثناء تشغيل العدّاد. |
| تمديد بمبلغ | `PS_PREPAID_EXTEND_BUTTON` | يفتح `PsPrepaidDialog(is_extend=True)` ← `ps_service.extend_prepaid_session` | حدث مالي ذرّي كامل آخر على **نفس** العدّاد (الوضع مُقفَل على وضع العدّاد نفسه، لا يُسأل مجددًا) — يضيف دقائقه إلى العدّاد ويمسح أي تنبيه مسبق/إسكات سابق، لأن هناك الآن وقتًا متبقيًا جديدًا فعليًا. ظاهر دومًا أثناء تشغيل العدّاد. |
| كمّل بالساعة | `PS_PREPAID_CONVERT_BUTTON` | `ps_service.convert_prepaid_to_hourly` | يوقف العدّاد (`ended_reason='converted'`، دقائقه/سعره المباع دون تغيير — لا إعادة فوترة) ويبدأ سطر `ps_sessions` ساعيًا **قيد التشغيل** عاديًا بنفس الوضع على فاتورة الجهاز نفسها، مع `minimum_waived=True` فلا يُعاد تطبيق الحد الأدنى للزيارة على زيارة أشبعها الجزء المدفوع مقدمًا بالفعل. يظهر **فقط بعد انتهاء العدّاد فعليًا** (`prepaid["is_expired"]`). |

### الاستبعاد المتبادل مع الجلسات الساعية

لا يمكن لجهاز أن يُشغِّل جلسة ساعية وعدّاد دفع مقدم في نفس الوقت. ولأن
عدّاد الدفع المقدم لا يُنشئ أبدًا "فاتورة مفتوحة" خاصة به في جدول
`orders` (فاتورته مدفوعة `'paid'` بالفعل)، فإن الفهرس المعتاد "فاتورة
مفتوحة واحدة لكل جهاز" لا يمكنه بمفرده الإمساك بهذا التعارض عبر
الجدولَين — فتفحص `ps_service` بشكل صريح
`ps_prepaid_timers_repo.get_running_timer`، رافعة نفس
`SessionRunningError` (عبر دالة مساعِدة مشتركة
`_prepaid_running_error`، `ps_service.py:83-85`)، في **أربعة** مواضع:
`start_session` (لا يمكن بدء جلسة ساعية أثناء دفع مقدم قيد التشغيل)،
و `start_prepaid_session` (لا يمكن بدء دفع مقدم أثناء جلسة ساعية أو
دفع مقدم آخر قيد التشغيل)، و `set_device_active` (لا يمكن تعطيل جهاز
لديه عدّاد دفع مقدم قيد التشغيل)، و `orders_service.move_order` (لا
يمكن نقل فاتورة جهاز بعيدًا أثناء تشغيل عدّاده، **ولا** نقل فاتورة
*إلى* جهاز تكون إشارة انشغاله الوحيدة عدّاد دفع مقدم بلا فاتورة مفتوحة
خاصة به يُمسكها الفحص المعتاد).

### إبطال فاتورة دفع مقدم

إبطال **أي** فاتورة دفع مقدم مدفوعة — البدء الأولي أو تمديد لاحق — عبر
`orders_service.void()` يُوقف أيضًا **العدّاد كاملًا**
(`ended_reason='voided'`)، وإن كانت مدفوعة نقدًا، يعكس قيد الدرج
الأصلي بقيد `TYPE_REFUND`، ويسجّل مدخل تدقيق مخصَّصًا
`"ps_prepaid_voided"` (خطورة CRITICAL) بالإضافة إلى مدخل
`"order_voided"` العادي. **لا يوجد إبطال جزئي**: إبطال فاتورة تمديد
واحد يوقف العدّاد بالكامل، لا هذا الحدث وحده — الكود يصرِّح بذلك كحالة
خارج النطاق (`orders_service.py`، تعليق أعلى معالجة الدفع المقدم عند
الإبطال).

### الإعدادات

أربعة إعدادات تحكم هذه الميزة، كلها مزروعة بالترحيل 0019 وقابلة
للتحرير من المالك على تبويب الإعدادات العامة — انظر `10-settings.md`
لجدول الحقول الكامل: `ps_alarm_sound_enabled` (الافتراضي `"1"`)،
`ps_prewarn_minutes` (الافتراضي `"5"`)، `ps_alarm_repeat_seconds`
(الافتراضي `"10"`)، و `ps_prepaid_last_mode` (الافتراضي `"single"`،
يُضبط برمجيًا من الحوار نفسه، وغير مُعرَض كحقل على التبويب العام).

---

## إغلاق التطبيق / تعطّله أثناء الجلسة

تم تتبُّع هذا بدقّة من الكود نفسه:

- **الوقت المنقضي ليس عدّادًا في الذاكرة أبدًا.** كل موضع يُحسَب فيه الوقت
  المنقضي — `current_state` (لعرض البطاقة الحيّة، `ps_service.py:171-173`)
  و `_stop_session_internal` (للفوترة، `ps_service.py:131-132`) — يُعيد
  اشتقاقه كـ
  `(now - parse_utc_iso(session["started_at_utc"])).total_seconds()`، حيث
  `started_at_utc` هي القيمة المحفوظة في سطر `ps_sessions` منذ لحظة
  `start_session`. يذكر docstring الوحدة هذا صريحًا: "تُحسَب المؤقّتات
  دائمًا من `started_at` بتوقيت UTC يُقرأ من قاعدة البيانات (وليس من عدّاد
  قيد التشغيل في الذاكرة)، لذا يبقى الوقت المنقضي صحيحًا حتى بعد إعادة
  تشغيل التطبيق أو إعادة إقلاع الجهاز." (`ps_service.py:1-5`). فإذا أُغلق
  التطبيق (أو أُعيد إقلاع الجهاز) أثناء جلسة قيد التشغيل، وأُعيد فتح التطبيق
  لاحقًا، يبقى سطر الجلسة موجودًا في `ps_sessions` بقيمة `stopped_at_utc IS
  NULL` (`get_running_session`، `ps_sessions_repo.py:45-48`)، وتتعرّف
  البطاقة عليها كجلسة لا تزال قيد التشغيل، ويُحسَب الوقت المنقضي المعروض/
  المحتسَب عند الإيقاف النهائي من الفاصل الزمني الحقيقي بين `started_at_utc`
  الأصلي ولحظة الإيقاف النهائي — أي أن العميل يُحاسَب على المدة الحقيقية
  الكاملة التي كان البلايستيشن فيها "مستأجَرًا"، لا أن تُصفَّر أو تُجمَّد
  عند لحظة الإغلاق.
- **لا توجد خطوة استرداد خاصة بـ"هل أُغلق التطبيق أثناء جلسة قائمة"** غير ما
  سبق — تبقى الجلسة قيد التشغيل في قاعدة البيانات إلى أجل غير محدَّد حتى
  يضغط أحد الكاشيرز/المالك زر "إيقاف" عليها، في أي وقت يحدث ذلك، حتى لو كان
  بعد ساعات أو أيام من التعطّل. تُعلِم الواجهة بهذا عبر `is_long_session`
  (الوقت المنقضي ≥ `ps_long_session_hours`، وقيمتها الافتراضية 6 ساعات) و
  `is_previous_day` (`ps_service.py:181, 183`، تظهران كشارتَي
  `ar.PS_FLAG_LONG_SESSION` / `ar.PS_FLAG_PREVIOUS_DAY` على البطاقة،
  `playstation_screen.py:146-150`)، وتوجد أيضًا فحصًا لـ"تنبيهات" في لوحة
  المعلومات (dashboard) عبر `ps_sessions_repo.list_running_sessions` للجلسات
  طويلة التشغيل (`ps_sessions_repo.py:121-125`، يستهلكها
  `derby/features/dashboard/alerts_service.py`) — لكن هذه مجرّد تحذيرات،
  وليست إيقافًا/استردادًا تلقائيًا.
- **ما تُعيده `run_startup_consistency_check` فعليًا للصلاح** هو عطل مختلف
  وأضيق نطاقًا: جلسة كانت *موقوفة بالفعل* (قيمة `stopped_at_utc` محدَّدة)
  لكن التطبيق تعطّل بين إنشاء سطر `order_items` الخاص بها والتثبيت
  (commit) (`order_item_id IS NULL`) — مثلًا توقّفت العملية داخل كتلة
  try في `_stop_session_internal` مباشرة بعد `ps_sessions_repo.stop_session`
  وقبل أن يصل `conn.commit()` إلى عنصر الفاتورة، أو أي تضارب آخر يكون فيه
  الإيقاف مسجَّلًا لكن السطر القابل للفوترة غير مكتوب. تُستدعى هذه الدالة
  مرّة واحدة في كل إقلاع للتطبيق (`derby/app.py:272`، بتعليق: "يصلح أي جلسة
  بلايستيشن توقّفت أثناء تعطّل مفاجئ؛ ويسجّل كل إصلاح")، وتُعيد اشتقاق
  السعر/السطر لكل حالة شاذّة يجدها
  `ps_sessions_repo.list_stopped_sessions_without_order_item`
  (`ps_sessions_repo.py:128-131`)، وتسجّل مدخل تدقيق (audit) واحد
  `ps_consistency_repair` لكل إصلاح (`ps_service.py:273-302`). **لا تلمس
  هذه الدالة الجلسات التي لا تزال قيد التشغيل (`stopped_at_utc IS NULL`)**
  — تُترَك هذه عمدًا، لأن وقتها المنقضي يبقى ذا دلالة وقابلًا للاسترداد من
  `started_at_utc` في أي وقت يُوقَفون فيه أخيرًا.
- لأن `_stop_session_internal` يكتب عنصر الفاتورة وتحديث الجلسة
  و `orders_service.recompute_totals` كلّها داخل كتلة `try` واحدة مع
  `conn.commit()` / `conn.rollback()` صريحَين عند حدوث استثناء
  (`ps_service.py:137-149`)، فإن حدوث عطل *خلال* هذه الكتلة يترك الجلسة إما
  "قيد التشغيل" فعليًا بالكامل (لا شيء تم تثبيته) أو متّسقة بالكامل (كل شيء
  تم تثبيته) — باستثناء حالة الشذوذ المحدَّدة "موقوفة بلا عنصر فاتورة" التي
  يستهدفها فحص الإقلاع، وهذا يُشير إلى أن تلك النافذة الضيقة هي الثغرة
  الوحيدة التي حدَّدها مؤلفو الكود وعالجوها.

---

## مخططات التدفق

### بدء جلسة

```mermaid
flowchart TD
    A[الكاشير يضغط تشغيل فردي/مشترك] --> B[ps_service.start_session]
    B --> C{سعر هذا الوضع أكبر من صفر؟}
    C -- لا --> D[DeviceRateNotSetError تُعرض مضمَّنة]
    C -- نعم --> E{الجهاز لديه جلسة قيد التشغيل بالفعل؟}
    E -- نعم --> F[SessionRunningError تُعرض مضمَّنة]
    E -- لا --> G[orders_service.get_or_create_device_order]
    G --> H[ps_sessions_repo.create_session: started_at_utc = الآن، لقطة السعر، الوضع]
    H --> I[audit_repo.log ps_session_started]
    I --> J[bus.notify -> تحديث الشاشات]
    J --> K[البطاقة تعرض الآن حالة قيد التشغيل، مؤقّت حيّ يتحرّك من started_at_utc]
```

### إيقاف / فوترة جلسة

```mermaid
flowchart TD
    A[الكاشير يضغط إيقاف] --> B[ps_service.stop_session, is_final=True]
    B --> C[elapsed_seconds = الآن - started_at_utc]
    C --> D[actual_minutes = ceil للوقت المنقضي بالثواني/60، بحد أدنى 1]
    D --> E[prior_billed_total = SUM لـ billed_minutes لجلسات الفاتورة الموقوفة]
    E --> F{prior_billed_total + actual_minutes >= ps_min_minutes؟}
    F -- نعم --> G[billed_minutes = actual_minutes]
    F -- لا --> H[billed_minutes = ps_min_minutes - prior_billed_total]
    G --> I[price = ps_price للسعر وbilled_minutes وخطوة التقريب -- يُقرَّب لهذا السطر فقط]
    H --> I
    I --> J[orders_repo.create_order_item kind=ps_time, price, note]
    J --> K[ps_sessions_repo.stop_session: stopped_at_utc، الدقائق الفعلية/المحتسَبة، السعر، order_item_id]
    K --> L[orders_service.recompute_totals]
    L --> M[conn.commit -- الكل أو لا شيء]
    M --> N[audit_repo.log ps_session_stopped + bus.notify]
```

### نقل جلسة (تبديل الوضع / نقل الفاتورة)

```mermaid
flowchart TD
    subgraph تبديل الوضع على نفس الجهاز
        A1[الكاشير يضغط تحويل لفردي/مشترك] --> B1[ps_service.switch_mode]
        B1 --> C1[_stop_session_internal is_final=False: يحتسب الدقائق الفعلية فقط، بلا استكمال لـ30 دقيقة]
        C1 --> D1[يُنشَأ سطر ps_sessions جديد: نفس order_id، وضع جديد، started_at_utc = الآن]
        D1 --> E1[audit_repo.log ps_session_mode_changed + bus.notify]
    end
    subgraph نقل الفاتورة إلى جهاز أو طاولة أخرى
        A2[الكاشير يضغط نقل على بطاقة متوقف-مع-فاتورة] --> B2[MoveOrderDialog يسرد الطاولات/الأجهزة الحرّة]
        B2 --> C2[orders_service.move_order]
        C2 --> D2{الجهاز لا يزال لديه جلسة قيد التشغيل؟}
        D2 -- نعم --> E2[SessionRunningError -- يجب إيقاف الجلسة أولًا]
        D2 -- لا --> F2{الطاولة/الجهاز الهدف لديه بالفعل فاتورة مفتوحة؟}
        F2 -- نعم --> G2[TableBusyError / DeviceBusyError -- لا يحدث دمج أبدًا]
        F2 -- لا --> H2[يتم تحديث table_id/device_id للفاتورة إلى الهدف]
    end
```

### دورة حياة الدفع المقدم (دفع مقدم)

```mermaid
flowchart TD
    A[الكاشير يضغط ابدأ بمبلغ مدفوع] --> B[PsPrepaidDialog: الوضع، المبلغ، طريقة الدفع]
    B --> C[ps_service.start_prepaid_session]
    C --> D{السعر مضبوط، لا جلسة ساعية/دفع مقدم قيد التشغيل، والمبلغ يشتري دقيقة واحدة على الأقل؟}
    D -- لا --> E[خطأ يُعرض مضمَّنًا -- بلا أي كتابة]
    D -- نعم --> F[_create_prepaid_event: معاملة واحدة]
    F --> G[سطر ps_prepaid_timers يُنشَأ، status=running]
    F --> H[orders_repo.create_order_paid -- status='paid' مباشرة]
    F --> I[سطر order_items kind=ps_time + سطر ps_sessions نهائي، is_prepaid=1]
    F --> J[خصم مخزون + قيد درج نقدي إن كان الدفع نقدًا]
    J --> K[conn.commit -- الكل أو لا شيء]
    K --> L[audit_repo.log ps_prepaid_started + bus.notify]
    L --> M[بطاقة الجهاز تعرض عدّادًا حيًّا من started_at_utc + planned_minutes]

    M --> N{remaining_seconds <= prewarn_minutes × 60؟}
    N -- نعم، مرّة واحدة --> O[تشغيل صوت play_prewarn + mark_prepaid_prewarned]
    N -- لا --> M
    O --> M

    M --> P{remaining_seconds <= 0؟}
    P -- لا --> M
    P -- نعم --> Q[should_alarm=true: شريط تنبيه + بطاقة تومض + تكرار صوت play_alarm]

    Q --> R{إجراء الكاشير/المالك}
    R -- تم --> S[acknowledge_prepaid_alarm -- يُسكِت الصوت/الومض، يبقى العدّاد منتهيًا]
    S --> Q
    R -- إنهاء الجلسة --> T[stop_prepaid_session -- يتوقف العدّاد، المبلغ المدفوع يبقى مدفوعًا]
    R -- تمديد بمبلغ --> U[extend_prepaid_session -- حدث مالي ذرّي آخر على نفس العدّاد]
    U --> V[clear_alarm_state: إعادة ضبط التنبيه المسبق/الإسكات] --> M
    R -- كمّل بالساعة --> W[convert_prepaid_to_hourly -- إيقاف العدّاد، بدء جلسة ساعية عادية قيد التشغيل، minimum_waived=true]
```

---

## غير مؤكَّد

- **لا توجد أجهزة مُهيَّأة**: تبويب الشبكة يُرسَم بصفر بطاقات، ولم يُعثر على
  أي رسالة ظاهرة لحالة فراغ/بديلة في `playstation_screen.py`؛ لم يُؤكَّد ما
  إذا كانت توجد حالة فراغ على مستوى شاشة أخرى في مكان آخر.
- **استرداد التعطّل لجلسة لا تزال قيد التشغيل**: تم التأكّد من *عدم* وجود
  خطوة صريحة "استرداد/استكمال" لجلسة لا تزال مُعلَّمة كقيد التشغيل عند
  الإقلاع — تبقى قيد التشغيل ببساطة، ويُعاد حساب وقتها المنقضي دائمًا بشكل
  حيّ من `started_at_utc` المحفوظ. لم يُذكَر في أي مكان، غير شارتَي تحذير
  الواجهة `is_long_session`/`is_previous_day`، ما إذا كان هذا سلوكًا مقصودًا
  للمنتج (وهو الأرجح، بالنظر إلى docstring) أم ثغرة معروفة، مثلًا لجلسة
  تُركت قيد التشغيل لأيام بالخطأ؛ لا يوجد قطع تلقائي.
  `run_startup_consistency_check` يُصلح فقط الجلسات *الموقوفة* التي تفتقد
  عنصر فاتورتها — لم يكن ممكنًا، من الكود وحده، إيجاد أي تفسير موثَّق لِمَ لا
  تُغلَق جلسة قيد التشغيل تلقائيًا عند حدود اليوم أو ما شابه. يُعلَّم هذا
  كغير مؤكَّد بدلًا من تخمين سياسة.
  - لم يُعثر على النص العربي الدقيق لـ `ar.PS_FLAG_LONG_SESSION` /
    `ar.PS_FLAG_PREVIOUS_DAY` — لم تُقرأ كجزء من هذه المهمة (موجودة في
    `derby/core/i18n/ar.py`)، فصياغتها الدقيقة غير مؤكَّدة هنا.
- **إجراء "إيقاف مؤقّت" (Pause)**: لم يُعثر على أي زر إيقاف مؤقّت أو دالة
  خدمة له لجلسات البلايستيشن — توجد فقط: بدء، إيقاف (نهائي)، وتبديل الوضع
  (فردي↔مشترك). غياب هذه الميزة مؤكَّد لا مفترَض.
