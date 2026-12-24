# Derby — UI Screens Inventory

Snapshot of every screen, dialog, widget and state that exists in the code **today** (version in `derby/__init__.py`, branch `main`). Nothing here is a proposal; where the code is inconsistent, that is recorded in [§9 Findings](#9-findings-gaps-and-inconsistencies-found-while-reading) rather than silently smoothed over.

**Conventions used below**

- **Roles**: the app has exactly two: **Owner** (`صاحب الكافيه`) and **Cashier** (`كاشير`). There is no third role. Access is decided in `derby/features/auth/permissions.py` and by the `SECTIONS` table in `derby/features/shell/sidebar.py`.
- **Arabic text** is quoted exactly as in `derby/core/i18n/ar.py` (constant name in parentheses where useful). Text that is **hard-coded outside `ar.py`** is marked ⚑.
- `{name}` etc. are `str.format` placeholders in the shipped string.
- "Msg label" = an inline `QLabel` with `role="error"` (red, `#B3261E`) under the form; "Msg box" = a `QMessageBox`.
- Files: `derby/...` paths are relative to the repo root.
- Scope of reading: every UI module under `derby/features/**`, `derby/core/theme/**`, `derby/app.py` and `derby/core/i18n/ar.py` was read. Service-layer modules were read only for the errors they raise into the UI. Some dialogs are summarised from their widget construction rather than every branch; those are the ones where the doc says "see file".

---

## 1. Roles and access matrix

Sidebar order is the order of `SECTIONS`. A section a role may not use is **not built at all** (no widget, no sidebar button) — there is no "access denied" screen anywhere in the app; permission is enforced by hiding, and (for a few actions) by a service-level exception.

| # | Key | Sidebar label (AR) | Icon asset | Owner | Cashier | Permission fn |
|---|---|---|---|:-:|:-:|---|
| 1 | `daily_stats` | الرئيسية (`SIDEBAR_HOME`) | `reports` | ✔ | ✔ | `_everyone` (always true) |
| 2 | `menu` | المنيو | `menu` | ✔ | ✘ | `can_manage_menu` |
| 3 | `pos` | الكاشير | `cashier` | ✔ | ✔ | `use_pos` |
| 4 | `tables` | الترابيزات | `tables` | ✔ | ✔ | `view_tables` |
| 5 | `sales_log` | سجل المبيعات | `sales_log` | ✔ (any date) | ✔ (today only) | `view_sales_today` / `view_sales_all_dates` |
| 6 | `playstation` | البلاي ستيشن | `playstation` | ✔ | ✔ | `use_ps` |
| 7 | `inventory` | المخزون | `expenses` (reused) | ✔ | ✘ | `manage_inventory` |
| 8 | `drawer` | الخزنة | `expenses` (reused) | ✔ | ✔ (cash-only view) | `view_drawer` |
| 9 | `expenses` | المصروفات | `expenses` | ✔ | ✘ | `can_access_expenses` |
| 10 | `supplies` | المستلزمات | `expenses` (reused) | ✔ | ✔ | `view_supplies` |
| 11 | `reports` | التقارير | `reports` | ✔ | ✘ | `can_access_reports` |
| 12 | `customers` | العملاء | `user` | ✔ | ✔ | `view_customers` |
| 13 | `shifts_employees` | الورديات والموظفين | `cashier` (reused) | ✔ | ✔ (2 of 5 tabs) | `view_shift_report` |
| 14 | `audit_log` | سجل العمليات | `reports` (reused) | ✔ | ✘ | `view_audit_log` |
| 15 | `settings` | الإعدادات | `settings` | ✔ | ✘ | `can_access_settings` |

So the **Owner sidebar has 15 entries; the Cashier sidebar has 9** (الرئيسية، الكاشير، الترابيزات، سجل المبيعات، البلاي ستيشن، الخزنة، المستلزمات، العملاء، الورديات والموظفين).

Default landing screen = first allowed entry = **الرئيسية** for both roles.

### Role differences *inside* shared screens

| Screen | Owner | Cashier |
|---|---|---|
| الرئيسية | + alerts center, + 4 owner tiles (expenses, net today, gross profit, external-backup status) | none of those |
| سجل المبيعات | date field editable; **إلغاء الفاتورة** button visible | date field disabled (today's business date); void button hidden |
| الترابيزات | + tab **إدارة الترابيزات** | grid tab only |
| البلاي ستيشن | + tab **إدارة الأجهزة**; adjust-start/prepaid need no PIN | grid tab only; adjust-start and below-minimum prepaid ask for owner PIN |
| الخزنة | + **مراجعة البضاعة** (goods review) section | no goods-review section |
| المستلزمات | **تحويل لمصروف** button on bought items | button not shown |
| الورديات والموظفين | tabs: الوردية، سجل الورديات، الحضور والانصراف، الموظفون، الرواتب | tabs: الوردية، الحضور والانصراف only; attendance employee picker disabled (own record) |
| Discount / cancel non-empty order / remove PS line / remove match | direct | must type an **owner PIN** |
| Sell on آجل | always | only if setting `cashiers_may_sell_on_credit` is on (no UI toggle — see §9) |

Permission helpers defined but **not referenced by any UI** (so the matching controls are visible to a Cashier on screens they can open): `manage_customers`, `record_customer_payment`, `manage_drawer`, `export_data`, `manage_expenses`, `clock_in_out`, `view_cost_data`, `view_profit_report` (UI uses `view_reports` instead), `manage_discount_presets`, `manage_alerts_settings`, `manage_backups`, `sell_on_credit`, `apply_discount_direct`. See §9.

---

## 2. Application shell and pre-login surfaces

### 2.1 Startup message boxes (`derby/app.py`)

| Trigger | Type | Title | Message |
|---|---|---|---|
| Second instance launched | `QMessageBox.warning` | البرنامج يعمل بالفعل | البرنامج مفتوح بالفعل على هذا الجهاز. لا يمكن فتح نسخة ثانية في نفس الوقت |
| Pre-migration backup fails | `QMessageBox.critical` | تعذر تحديث البرنامج | قبل تحديث قاعدة البيانات، يحاول البرنامج أخذ نسخة احتياطية أولًا للأمان، ولكن هذا فشل:\n{error}\n\nلم يتم تعديل بياناتك. تأكد من توفر مساحة كافية ومن إمكانية الوصول لمجلد النسخ الاحتياطي، ثم أعد تشغيل البرنامج. |
| Migration itself fails | `QMessageBox.critical` (same title) | — | تم أخذ نسخة احتياطية من بياناتك قبل محاولة التحديث، ولكن التحديث نفسه فشل:\n{error}\n\nلم يتم تعديل قاعدة البيانات الأصلية. نسخة احتياطية سليمة من بياناتك قبل التحديث موجودة هنا:\n{backup_path}\n\nتواصل مع الدعم الفني قبل إعادة المحاولة. |
| Quit with exit-backup enabled | Bare `QDialog` (title `Derby — ديربي`) with one label | — | جاري حفظ نسخة احتياطية... (`CLOSING_EXIT_BACKUP_IN_PROGRESS`) |

### 2.2 Global unexpected-error box (`derby/core/utils/error_log.py`)

`sys.excepthook` → `QMessageBox`: title **حصل خطأ غير متوقع**, text **حصل خطأ غير متوقع، بياناتك متحفوظة.\n\nملف السجل: {log_path}**, extra action button **نسخ التفاصيل**. This is the *only* fallback for any exception a screen does not catch (see §9 for known ways to reach it).

### 2.3 Auth window (`QStackedWidget` in `AppController`)

Window title `Derby — ديربي`, sized ≈30 % × 85 % of the screen, minimum 380×560. Contains one of two screens:

#### Setup screen — `derby/features/auth/setup_screen.py`
- **Shown when**: the `users` table is empty (first run). After success it flips to Login.
- **Purpose**: create cafe name + first owner account.
- **Components**: logo (transparent, 140 px) · title **إعداد البرنامج لأول مرة** (role=title) · four labelled `QLineEdit`s: **اسم الكافيه**, **اسم صاحب الكافيه**, **الرقم السري (٤ إلى ٦ أرقام)** (password echo, `\d{0,6}`), **تأكيد الرقم السري** (password, `\d{0,6}`) · error label · primary button **إنشاء الحساب والبدء**.
- **Access**: nobody is logged in yet.
- **States**: default · validation error (single msg label, one message at a time, checked in this order):
  1. empty cafe → من فضلك اكتب اسم الكافيه
  2. empty owner → من فضلك اكتب اسم صاحب الكافيه
  3. PIN not 4–6 digits → الرقم السري يجب أن يكون من ٤ إلى ٦ أرقام فقط
  4. mismatch → الرقمان السريان غير متطابقين
- No loading state; no "success" message (it just switches to Login).

#### Login screen — `derby/features/auth/login_screen.py`
- **Purpose**: PIN-only login (the PIN identifies the user; there is no username field).
- **Components**: tiled coffee-bean texture painted behind everything · logo (transparent, 180 px) · title **تسجيل الدخول** (role=title) · masked PIN field (centered, max 6 digits) · 3×4 on-screen keypad: `1–9`, **مسح**, `0` (no blank/backspace key; 11 buttons, min height 48) · primary **دخول** (height 48) · centered, word-wrapped error label. Physical keyboard + Enter also work.
- **Access**: everyone.
- **States**:
  | State | UI |
  |---|---|
  | Idle | empty PIN, no error, focus in PIN field |
  | Wrong PIN | PIN cleared; **الرقم السري غير صحيح**; audit `login_failed` (warning) |
  | 5 consecutive wrong PINs | locked 5 min: **تم قفل الدخول مؤقتًا بسبب محاولات خاطئة كثيرة. حاول مرة أخرى بعد {minutes} دقيقة و {seconds} ثانية**; **دخول** disabled; a 1 s timer re-renders the countdown and re-enables the button when it ends. Survives app restart (stored in `settings`) |
  | No users at all | **لا يوجد مستخدمون نشطون. تواصل مع صاحب الكافيه** |
  | Success | audit `login`; main window opens, auth window hides |
- Shown again after manual lock (**قفل**) or idle auto-lock. (`AUTO_LOCK_RETURN_TO_LOGIN` "تم قفل الشاشة بسبب عدم النشاط" exists in `ar.py` but is **never displayed**.)

---

## 3. Main window chrome (`derby/features/shell/`)

`MainWindow` — title `Derby — ديربي`, minimum 1024×680, opens maximized (or true fullscreen if setting `window_fullscreen`=1). **F11** toggles fullscreen (and writes the setting). **Esc** = "back" only while the Cashier working page is showing, no modal is open and focus is not in a text field. Vertical stack: Header → [Closing banner] → Prepaid-alarm banner → (Sidebar | content stack).

### 3.1 Header (`header.py`)
Black bar (`#0F0F10`). RTL left→right visually: logo mark (mono-white, 32 px) · cafe name (title, cream) · stretch · `"{user} — {role}"` (subtitle role; role text **صاحب الكافيه** or **كاشير**) · ghost button **قفل** with lock icon (light).
- Button: lock → returns to login.

### 3.2 Sidebar (`sidebar.py`)
Black scroll area, thin custom scrollbar. One `QPushButton` per allowed section (16 px, weight 500, 20×20 light icon). Active button: `#292929` background, amber-500 text, 3 px amber right border, weight 700. See the matrix in §1 for labels/icons. Inactive/hover: transparent / `#292929`.

### 3.3 Closing banner (`features/closing/closing_banner.py`) — **Owner only**
- **Shown when**: there is a day-closure whose WhatsApp report has not been marked sent, and/or the last backup is old. Hidden when nothing to show; `reload()` after a manual closing.
- **Components** (amber-100 banner): per unsent closure a row: **تقرير يوم {date} جاهز للإرسال** + buttons **واتساب**, **فتح في المتصفح**, **نسخ النص**, **عرض**, **تم الإرسال**. Old-backup warning row (red text): **آخر نسخة احتياطية أقدم من يومين — تحقق من مجلدات النسخ الاحتياطي**.
- Sending result feedback (hand-off, never a network call by the app): تم فتح واتساب لسطح المكتب / تم فتح واتساب في المتصفح / تم نسخ النص / لا يوجد رقم محفوظ، تم نسخ النص بدلًا من ذلك / النص طويل جدًا، تم نسخه بدلًا من فتح واتساب / تعذر فتح واتساب ({error})، تم نسخ النص بدلًا من ذلك. Number validation texts: الرقم يجب أن يكون أرقامًا فقط · الرقم يجب أن يكون من ٨ إلى ١٥ رقمًا مع كود الدولة · هذا يبدو رقمًا مصريًا محليًا — جرّب استبدال الصفر في البداية بـ 20.

### 3.4 Prepaid-alarm banner (`features/playstation/prepaid_alarm_banner.py`) — **both roles, every screen**
- **Shown when**: ≥1 PlayStation prepaid timer has expired and is unacknowledged. Driven by the app-level 1 s scheduler; rows rebuild only when the set of alarming devices changes. Hidden otherwise. A looping alarm sound plays (see Settings → عام).
- **Row**: red text **انتهى وقت بلاي ستيشن {device}** + buttons **تم** (acknowledge), **إنهاء الجلسة** (danger), **تمديد بمبلغ**, **كمّل بالساعة** (primary). Each button first stops the sound. Errors from the service are swallowed silently here (no message).

### 3.5 Owner-only "due recurring expenses" popup after login
`RecurringDueDialog` is opened automatically right after an **Owner** logs in if any recurring expense is due this month. See §5.9.

### 3.6 Other shell behaviours
- **Idle auto-lock** after `auto_lock_minutes` (default 10; range 1–120) of no mouse/key/wheel/touch activity → login screen. No warning countdown.
- Placeholder screen (`placeholder_screen.py`): text **قريبًا — المرحلة {phase}** — class exists, but **no section currently uses it** (all 15 sections are built).
- Every data screen is built once and kept alive; it re-queries on show and when the global data-changed bus fires.

---

## 4. Screens

Format per screen: **Purpose · Access · Components · Actions · States · Validation/messages**.

### 4.1 الرئيسية — Home / daily stats (`features/dashboard/daily_stats_screen.py`)
- **Purpose**: landing page: start a new invoice, see open orders, and one business day's numbers (default today; owner/cashier can step back through history).
- **Access**: Owner + Cashier (owner-only blocks noted).
- **Components (top→bottom)**:
  1. Title **إحصائيات اليوم** (role=title).
  2. Primary button **فاتورة بيع جديدة**.
  3. *(Owner)* **Alerts center** (§4.1.2).
  4. Day navigator: **اليوم السابق** · date label · **اليوم التالي**. Label is `اليوم (YYYY-MM-DD)` for today, else just the ISO date.
  5. Scrollable body:
     - Stat tiles row 1 (7): **إجمالي المبيعات**, **عدد الفواتير**, **متوسط الفاتورة**, **الخصومات**, **نقدي**, **إنستاباي**, **آجل**.
     - *(Owner)* tiles row 2 (4): **المصروفات**, **صافي اليوم**, **إجمالي الربح اليوم**, **آخر نسخة خارجية** (value = سليمة / متأخرة / غير موجودة, colored green/amber/red).
     - Tile **عناصر ناقصة في المخزون** (shown to both roles).
     - Text line **الترابيزات: {busy} مشغولة / {free} فاضية**.
     - **Open orders panel** (§4.1.1).
     - Charts block (hidden when the day has no invoices): **المبيعات حسب الساعة** (24-bar chart) · **الأصناف الأكثر طلبًا اليوم** (top 5: `name — qty — price`) · **المبيعات حسب القسم** (horizontal bars) · **البلاي ستيشن مقابل الكافيه** (two bars: **البلاي ستيشن** accent amber, **باقي الكافيه** black) · two comparison labels **مقارنة بالأمس: ▲ +12%** and **مقارنة بنفس يوم الأسبوع الماضي: ▼ -5%**.
- **Actions**:
  - **فاتورة بيع جديدة** → small dialog **اختر نوع الفاتورة** with three primary buttons **تيك أواي** (goes straight to the Cashier working page as a pending takeaway), **ترابيزة** (navigates to الترابيزات), **بلايستيشن** (navigates to البلاي ستيشن), and **إلغاء**.
  - prev/next day; clicking an open-order card opens it in الكاشير; alert **عرض** buttons navigate.
- **States**:
  | State | UI |
  |---|---|
  | Today | label `اليوم (date)`; next-day disabled |
  | Past day | label = date; next enabled |
  | Earliest allowed day | prev-day disabled (bounded by `earliest_selectable_date`) |
  | No invoices that day | charts hidden; **لا توجد مبيعات في هذا اليوم حتى الآن**; tiles show 0 |
  | Comparison no data | **لا توجد بيانات** (subtitle grey) |
  | Comparison up/down | ▲ green (`success`) / ▼ red (`error`) |
  | A sub-query throws (stock count, backup status, alerts) | caught + logged; low-stock tile shows `—`; backup tile falls back to "غير موجودة"; screen stays up |
  | Role = Cashier | owner tiles + alerts hidden |
- Auto-refresh every 30 s while visible; stops when hidden.

#### 4.1.1 Open orders panel (`open_orders_panel.py`)
- **Header**: **الطلبات المفتوحة ({count}) — الإجمالي: {total}**.
- **Filter chips** (variant=chip, selected = amber fill): **الكل**, **ترابيزات**, **بلاي ستيشن** (takeaway only appears under "الكل").
- **Card** (variant `openOrderCard`, min 200×120, pointer cursor, 4-col grid): kind icon (tables / playstation / cashier) · name (title) · elapsed `HH:MM:SS` (Montserrat/Cairo bold 16) · PS mode badge · total (`تقديري: {total}` for a running PS order) · **{count} صنف** · **فتحها: {name}** (only if known).
- **Card states**:
  | Kind | Right border (4 px) |
  |---|---|
  | playstation | amber-500 `#D98E04` |
  | table | jet black `#0F0F10` |
  | takeaway | `#777777` |
  | stale (≥ 2 h open) | background amber-100 `#F5D18A` |
  Running-PS cards tick every second locally; the list re-queries every 5 s. Takeaway label on card: **تيك أواي**.
- **Empty state**: logo mark (mono-black, 48 px) + **مفيش طلبات مفتوحة دلوقتي** (colloquial Egyptian, unlike the formal register elsewhere).
- A single broken card is logged and skipped; whole query failure → empty list.

#### 4.1.2 Alerts center (`alerts_center.py`, **Owner only**)
- Amber banner titled **تنبيهات**; one row per alert (text wraps; `error` role = red, `warning` = amber-900 bold) + **عرض** button when the alert has a target. **Hidden entirely when there are no alerts** (`ALERTS_CENTER_EMPTY` is never shown).
- Alert catalogue (each can be switched off in Settings → الخصومات والتنبيهات):
  | Alert | Text | Target |
  |---|---|---|
  | Long PS session | جلسة بلايستيشن {device} شغالة من أكثر من {hours} ساعة | البلاي ستيشن |
  | Overdue customers | {count} عميل متأخر في السداد | العملاء |
  | External backup late | النسخة الاحتياطية الخارجية متأخرة | الإعدادات |
  | Low stock | {count} عنصر مخزون ناقص | المخزون |
  | Drawer not opened | الدرج لم يُفتح اليوم بعد | الخزنة |
  | Shift left open | توجد وردية مفتوحة من يوم سابق | الورديات والموظفين |
  | Unpaid supplier invoices | {count} فاتورة مورد غير مدفوعة من أكثر من {days} يوم | المخزون |
  All current alerts use `SEVERITY_WARNING` (amber); `SEVERITY_ERROR` styling exists but no check emits it.

#### 4.1.3 Hourly bar chart (`hourly_bar_chart.py`)
Custom-painted, 24 bars (hour 0 at the **right**), height 160 + 20 label strip, labels every 3 h as `00 03 06 …`. Bars jet black; the **peak hour is amber-500**; axis `#B8B8BB`; labels `#454545`. Hover tooltip `HH:00 — {amount}`. No animation, no empty message of its own (parent hides it).

---

### 4.2 الكاشير — Cashier / POS (`features/pos/pos_screen.py`)
Two internal pages in a `QStackedWidget`.

#### 4.2.1 Chooser page
- **Components**: a plain title label **الكاشير** (no role styling) · grid (4 per row) of buttons, one per **free active table** (min 120×80, label = table name) · button **طلب تيك أواي جديد**.
- **Actions**: table button → working page with a *pending* order (no DB row until the first item is added); takeaway button → pending takeaway.
- **States**: no free tables → grid empty, no message. Busy tables are simply absent.

#### 4.2.2 Working page
- **Top bar**: square icon back-arrow button (tooltip/accessible name **رجوع**) · order label (table name, takeaway label or **تيك أواي**; title role) · primary **دفع** (disabled while a PS session runs) · danger **إلغاء الطلب** · **رجوع للترابيزات**.
- **Body**: left = **Product grid**, right = **Cart panel**.
- **Back target**: remembers the screen it came from (الترابيزات / البلاي ستيشن / الرئيسية); else falls back to the chooser.
- **Pending order**: nothing is written until the first item/session; pressing **إلغاء الطلب** on a pending order just leaves.

##### Product grid (`product_grid.py`, `product_card.py`)
- Search box (placeholder **بحث بالاسم...**; Arabic-normalized: أ/إ/آ→ا, ى→ي, ة→ه) · horizontally scrolling category chips: **كل الأقسام** + one per active category (selected chip = amber fill) · responsive card grid (columns computed from width; lazy image loading).
- **Product card** (variant `productCard`, white, 12 px radius, hover = 1 px amber border, pressed = 2 px amber): image (placeholder = amber-100 fill with logo mark) · Arabic name · amber **price pill** (black bold text).
- **States**: no products match → empty grid, no message. Inactive/archived products never appear.
- Click → if the product has active add-on groups, **Add-on dialog** (§5.1), else adds qty 1.

##### Cart panel (`cart_panel.py`)
- **Components**: title **السلة** · scroll list of lines · `الإجمالي الفرعي: x` · `الخصم: x` · `الإجمالي: x` (title role) · red hint label · provisional PS label · **خصم** button.
- **Line widget** (framed): `name — line total` · for normal products: **−**, qty, **+**, **ملاحظة**, **حذف** · add-on lines `+ name` · note text.
- **Line kinds**:
  | Kind | Controls |
  |---|---|
  | product | − qty + · ملاحظة · حذف (no approval) |
  | `ps_time` | حذف only → confirm **حذف جلسة بلاي ستيشن**: "حذف هذا السطر يحتاج موافقة صاحب الكافيه. هل تريد الاستمرار؟" (+ owner PIN for cashier) |
  | `ps_match` | − (removes one) · qty · حذف (whole line); each asks **حذف ماتش** confirm: "حذف هذا الماتش يحتاج موافقة صاحب الكافيه…" / "حذف ماتش واحد من هذا السطر يحتاج موافقة صاحب الكافيه…" |
- **States**:
  | State | UI |
  |---|---|
  | No order/lines | **السلة فارغة**, totals blank/0 |
  | PS session running on this order | hint (red) **لا يمكن الدفع أثناء تشغيل جلسة بلاي ستيشن، أوقفها الأول**; label `{device} - {mode} (شغالة) — تقديري: {price}` refreshed live; **دفع** disabled |
  | Wrong owner PIN on PS/match removal | Msg box (title **خطأ**) **الرقم السري غير صحيح** |
  | Locked out | Msg box **تم قفل الدخول مؤقتًا … بعد 0 دقيقة و 0 ثانية** (always shows 0:0 — see §9) |
- Note edit uses a `QInputDialog` (title and prompt both **ملاحظة على الصنف**).

##### Pay / discount / cancel entry points
- **دفع** with empty cart → Msg box **خطأ** / **السلة فارغة، أضف أصنافًا أولًا**. Success → Payment dialog → Invoice dialog → back to chooser.
- **خصم** with no order → info box **السلة** / **السلة فارغة**.
- **إلغاء الطلب** → confirm **تأكيد الإلغاء** / **هل تريد إلغاء هذا الطلب؟**; non-empty + Cashier → owner-PIN prompt.

---

### 4.3 الترابيزات — Tables (`features/tables/tables_screen.py`)
- **Access**: both roles; tab **إدارة الترابيزات** owner-only.
- **Components**: title **الترابيزات** · tabs **الترابيزات** (+ **إدارة الترابيزات**).
- **Grid tab**: section label **طلب جديد** · primary **+ طلب تيك أواي** (min height 56) + line edit (placeholder **اسم / ملاحظة (اختياري)**, Enter also submits) · takeaway cards · 4-column table grid.
- **Table card states** (free/busy is conveyed by **text only**, no color):
  | State | Card |
  |---|---|
  | Free | one button, 3 lines: name / **فاضية** (min 150×110) → starts pending order |
  | Busy with items | button: name / **مشغولة** / `الإجمالي: x` / **من الساعة {HH:MM}** / (**من يوم سابق** if opened on a previous business day) + small button **نقل الفاتورة** |
  | Busy, empty order | label name / **طلب فارغ** + button **إغلاق** (cancels the empty order) |
- **Takeaway card** (variant `card`): title = label or **طلب #{id}**; **من الساعة {time}**; empty → **طلب فارغ** + **إغلاق**; else **عدد الأصناف: {n}** · `الإجمالي: x` · optional **من يوم سابق** · buttons **فتح الطلب**, **دفع** (primary — quick pay → Payment dialog), **تحويل لترابيزة**, **إلغاء الطلب** (danger).
- **Empty**: **لا توجد طلبات تيك أواي مفتوحة الآن** (subtitle).
- **Management tab** (`tables_management_panel.py`, owner): title **الترابيزات** · list (inactive suffix ` (معطّل)`) · msg label (red) · add row (placeholder **اسم الترابيزة** + **إضافة ترابيزة**) · rename field + **تعديل الاسم** · **↑** **↓** · **تعطيل/تفعيل**. Per-row actions disabled until a row is selected. Errors: **من فضلك اكتب اسم الترابيزة**; **لا يمكن تعطيل ترابيزة عليها طلب مفتوح**.
- Quick-pay in Tables does **not** catch `ShiftRequiredError` (§9).

#### Move-order dialog (`move_order_dialog.py`) — see §5.3

---

### 4.4 سجل المبيعات — Sales log (`features/pos/sales_log_screen.py`)
- **Purpose**: paid/void invoices for one business date. Cancelled orders never appear (no invoice number).
- **Access**: Owner (any date, can void) · Cashier (today only, read-only).
- **Components**: title **سجل المبيعات** · filter row: **التاريخ** (free-text `QLineEdit` `YYYY-MM-DD`, applies on editing-finished; disabled for Cashier), **طريقة الدفع** combo (الكل / نقدي / إنستاباي / آجل), **الحالة** combo (الكل / مدفوعة / باطلة) · 7-column table: **رقم الفاتورة · الوقت · الترابيزة · الإجمالي · طريقة الدفع · الكاشير · الحالة** · danger button **إلغاء الفاتورة** (owner only) · totals line.
- **Totals line**: `عدد الفواتير: {count}  —  الإجمالي: {total}  —  نقدي: {cash}  —  إنستاباي: {instapay}  —  آجل: {credit}` (always computed from *all paid*, not the filtered rows).
- **Actions**: double-click row → read-only invoice copy (badge **نسخة**). **إلغاء الفاتورة** → `QInputDialog` title **إلغاء فاتورة مدفوعة**, prompt **سبب الإلغاء** → on failure Msg box **خطأ** with the raw exception text.
- **Status values**: **مدفوعة** (paid), **باطلة** (void); `ملغاة` constant exists but can't occur here.
- **States**: no rows → empty table (no empty-state text). Invalid date text → not validated visibly (query just returns nothing). Cashier editing the date is impossible (disabled; reset to today on reload).

---

### 4.5 البلاي ستيشن — PlayStation (`features/playstation/playstation_screen.py`)
- **Access**: both roles; **إدارة الأجهزة** tab owner-only.
- **Components**: title **البلاي ستيشن** · tabs **الأجهزة** (+ **إدارة الأجهزة**). Grid tab = scrollable 3-column grid of **device cards** (min width 300), one per active device. A shared 1 s timer runs only while some card has a running session or prepaid timer; it also toggles the red flash on alarming cards.
- **No active devices** → empty grid, **no empty-state message** (§9).

#### Device card (variant `card`)
Header: device name (title) + state badge · big elapsed timer (Montserrat/Cairo bold 28, `HH:MM:SS`) · mode badge · price line · match buttons **ماتش فردي** / **ماتش مشترك** · match-count label `ماتشات: فردي {n} — مشترك {m}` · red flags line · prepaid block (badge, countdown 28 pt, progress bar 0–1000, buttons) · button rows · red error label.

| Card state | State badge | Visible controls |
|---|---|---|
| **Free** (no order) | **فاضي** | **بدء Single**, **بدء Multi**, **ابدأ بمبلغ مدفوع** |
| **Running** | **شغال ({Single\|Multi})** + mode badge + elapsed + `السعر التقديري: {price}` | switch (**تغيير إلى Multi/Single**), **إيقاف** (danger), **ضبط وقت البدء**, **فتح الفاتورة** (primary); start/move/close hidden |
| **Stopped, invoice has items** | **متوقف وفيه فاتورة** | start Single/Multi, **ابدأ بمبلغ مدفوع** (if no prepaid timer), **فتح الفاتورة**, **نقل الفاتورة** |
| **Stopped, empty invoice** | **متوقف، فاتورة فارغة** | start Single/Multi, prepaid start, **إغلاق الفاتورة** |
| **Prepaid running** | badge **دفع مقدم ({mode})**, countdown **متبقي: mm:ss**, progress bar fills | **إنهاء الجلسة** (danger), **تمديد بمبلغ** |
| **Prepaid expired** | badge **دفع مقدم ({mode}) — انتهى الوقت**, countdown **تجاوز: +mm:ss**, bar full; **card flashes** `#F6D4D1` bg + 2 px `#B3261E` border each second until acknowledged | + **تم** (while alarm active), **كمّل بالساعة** (primary) |
- **Flags** (red, joined with ` | `): **جلسة طويلة** (running ≥ threshold) · **من يوم سابق**.
- **Match buttons** disabled with tooltip **لم يتم ضبط سعر الماتش {Single|Multi} لهذا الجهاز، اضبطه من إدارة الأجهزة أولًا** when that match price is 0.
- **Errors (red label on card)**: start with unset rate → **لم يتم ضبط سعر {mode} لهذا الجهاز، اضبطه من إدارة الأجهزة أولًا**; session already running → shows the service's message — **currently English** (e.g. `device 3 already has a running session`), see §9.
- **Stop** has no confirmation.

#### Prepaid dialog — **ابدأ بمبلغ مدفوع** / **تمديد بمبلغ** (`ps_prepaid_dialog.py`) — §5.2
#### Adjust-start dialog — **ضبط وقت البدء** (`ps_adjust_start_dialog.py`) — §5.2

#### Device management tab (`ps_device_management_panel.py`, owner)
Title **البلاي ستيشن** · list (inactive suffix ` (معطّل)`) · red msg label · add row (placeholder **اسم الجهاز**, **إضافة جهاز**) · rename row (**تعديل الاسم**) · rates row: **سعر Single (جنيه/ساعة)**, **سعر Multi (جنيه/ساعة)** · match prices row: **سعر الماتش فردي (جنيه)**, **سعر الماتش مشترك (جنيه)** + **حفظ الأسعار** · **↑ ↓** · **تعطيل/تفعيل**. Per-device actions disabled until selection. Errors: **من فضلك اكتب اسم الجهاز**; **السعر غير صحيح**; **لا يمكن تعطيل جهاز عليه طلب مفتوح أو جلسة شغالة**.

---

### 4.6 المخزون — Inventory (`features/inventory/inventory_screen.py`, **Owner only**)
- **Components**: title **المخزون** · tabs **المخزون**, **المشتريات**, **الموردين**.
- **Stock tab**: primary **+ عنصر جديد** · **قائمة إعادة الطلب** · 7-col table **الاسم · الكمية · الحد الأدنى · متوسط التكلفة · القيمة · الحالة · (actions)** with per-row buttons **تعديل**, **شراء**, **هالك**, **جرد** · Export panel (CSV/Excel/PDF; filename `المخزون_YYYYMMDD`).
- **Stock status values** (text): **طبيعي** · **ناقص** (≤ minimum) · **سالب** (< 0).
- **Purchases tab**: primary **تسجيل مشترى جديد** · heading **سجل المشتريات** · table **التاريخ · المورد · الإجمالي · الحالة · (action)**; status **مدفوع** / **غير مدفوع**; row button **تحديد كمدفوع** (only unpaid) · Export (`المشتريات_…`).
- **Suppliers tab**: primary **+ مورد جديد** · table **الاسم · الهاتف · المستحق · (تعديل)**.
- **Dialogs** (all in `inventory_dialogs.py`; Save/Cancel = **حفظ**/**إلغاء** unless noted): see §5.4.
- **Empty**: tables simply empty (no empty-state text).

---

### 4.7 الخزنة — Cash drawer (`features/inventory/drawer_screen.py`)
- **Access**: both roles; the goods-review block is Owner only (`view_goods_review`).
- **Components**: title **الخزنة** · state label · expected-cash title `النقدية المتوقعة في الدرج: {amount}` · buttons **فتح الدرج**, **إيداع**, **سحب**, **جرد الدرج** · ledger **سجل الحركة** (**الوقت · النوع · المبلغ · المستخدم · ملاحظة**) · **عرض المزيد (معروض {shown} من {total})** · **سجل الجرد** table (**الوقت · المستخدم · المتوقع · المعدود · الفرق**) with a user filter (**كل المستخدمين**) · Export panel (`الخزنة_YYYYMMDD`).
- **Ledger types**: فتح الدرج · بيع نقدي · مصروف · مشترى · إيداع · سحب · استرجاع نقدي · تسوية جرد.
- **Owner extra — مراجعة البضاعة**: **قيمة المخزون** · **عناصر ناقصة** · **عناصر بالسالب** · **مستحقات الموردين غير المدفوعة** · summary **الإجمالي (نقدية + مخزون − مستحقات): {total}**.
- **States**: drawer not opened today → **لم يتم فتح الدرج اليوم بعد**, expected-cash hidden, **إيداع/سحب/جرد** disabled. Opened → expected cash shown, those enabled.
- **Dialogs** (`drawer_dialogs.py`): **فتح الدرج** (field **رصيد بداية الدرج**; error **مبلغ غير صحيح**) · **إيداع** / **سحب** (fields **المبلغ**, **ملاحظة (مطلوبة)**; errors **مبلغ غير صحيح**, **الملاحظة مطلوبة**) · **جرد الدرج** (shows expected, field **المبلغ الفعلي المعدود**, result **زيادة: {x}** / **عجز: {x}** / **مطابق تمامًا**). Withdrawal/deposit/open service errors surface as English raw text (§9).

---

### 4.8 المصروفات — Expenses (`features/expenses/expenses_screen.py`, **Owner only**)
- **Components**: title **المصروفات** · tabs **المصروفات**, **أنواع المصروفات**, **المصروفات الثابتة**.
- **List tab**: filters **الشهر** (free-text `YYYY-MM`, prefilled) and **النوع** combo (الكل + categories) · 6-col table **التاريخ · النوع · الوصف · المبلغ · الإيصال · الحالة** (receipt cell `✓`; status **فعّال** / **ملغي**) · buttons **إضافة مصروف**, **إلغاء / استبدال**, **عرض الإيصال**, **المصروفات الثابتة** · `إجمالي الشهر: {total}` · Export panel (`مصروفات_YYYY-MM`).
- **Invalid month text** → the screen silently returns without updating (no message).
- **Expense dialog** (`expense_dialog.py`): title **إضافة مصروف** or **استبدال مصروف**. Fields: **النوع** (combo), **المبلغ (جنيه)**, **التاريخ (سنة-شهر-يوم)**, **الوصف (اختياري)**, receipt row (**اختيار صورة**, **إزالة الصورة**, label **لا يوجد إيصال** → `✓`), plus in replace mode **سبب الإلغاء / التعديل**. Buttons: add → **حفظ**; replace → **حفظ كاستبدال** and danger **إلغاء بدون استبدال**. Errors: **المبلغ غير صحيح، يجب أن يكون أكبر من صفر** · **التاريخ غير صحيح (مثال: 2026-01-15)** · **لا يمكن أن يكون التاريخ في المستقبل** · **السبب مطلوب** · **الملف المختار ليس صورة صالحة**.
- **Receipt viewer**: title **الإيصال**; **لا يوجد إيصال** when none; **تم** to close.
- **Categories tab** (`expense_categories_panel.py`): title **أنواع المصروفات**; list; add (placeholder **اسم النوع**, **إضافة نوع**), **تعديل الاسم**, **↑ ↓**, **تعطيل/تفعيل**; error **من فضلك اكتب اسم النوع**.
- **Recurring tab** (`recurring_management_panel.py`): title **المصروفات الثابتة**; list `name — amount (معطّل)`; form **الاسم**, **النوع**, **المبلغ (جنيه)**, **يوم الاستحقاق من الشهر (١-٣١)**, **حفظ**, **تعطيل/تفعيل**. Errors: **من فضلك اكتب الاسم** · **المبلغ غير صحيح** · **يوم الاستحقاق يجب أن يكون بين ١ و٣١**.
- **Selecting no row then pressing إلغاء / استبدال / عرض الإيصال** has a defined message constant (**من فضلك اختر مصروفًا من الجدول أولًا**) that is **not used**; the actions just return.

---

### 4.9 المستلزمات — Supplies shopping list (`features/supplies/supplies_screen.py`)
- **Access**: both roles; **تحويل لمصروف** owner-only.
- **Components**: title **المستلزمات** · add row: **اسم المستلزم**, **الكمية (مثال: كرتونة)**, priority combo (**عادي** / **مستعجل**), primary **إضافة**; optional note field **ملاحظة (اختياري)** · filter combo **المطلوب / تم الشراء / الكل** + search **بحث بالاسم** · card list · **نسخ القائمة**, **إرسال بواتساب**.
- **Card** (variant `card`): name (title) + **مستعجل** badge · info line **أُضيف بواسطة {name} — {time}** · buttons: needed → **تم الشراء** (primary), **تعديل**, **إلغاء** (danger); bought → **تم الشراء بواسطة {name} — {time}** and (owner) **تحويل لمصروف**, or if converted `تم تحويله لمصروف — {cost}`.
- **States**: empty → **لا توجد مستلزمات مطلوبة الآن. أضف أول عنصر بالأعلى.** · name empty → **من فضلك اكتب اسم المستلزم** (status line) · copy → **تم نسخ القائمة** · cancel → confirm **تأكيد الإلغاء** / **هل تريد إلغاء هذا المستلزم من القائمة؟**.
- **Dialogs** (`supply_dialogs.py`): **تعديل المستلزم** (name, quantity, priority, note; **حفظ**; error **من فضلك اكتب اسم المستلزم**) · **تحويل إلى مصروف** (**التصنيف** combo — default category name ⚑ **أدوات شغل**, **التكلفة (جنيه)**, primary **تحويل لمصروف**; error **التكلفة غير صحيحة**).

---

### 4.10 التقارير — Reports (`features/reports/reports_screen.py`, **Owner only**)
- **Components**: title **التقارير** · tabs **يومي** (field **التاريخ**), **شهري** (**الشهر (سنة-شهر)**), **فترة مخصصة** (**من** / **إلى**). All date inputs are plain `QLineEdit`s applied on editing-finished; **invalid text is silently ignored** (the previous report stays).
- One shared scroll body (re-rendered per tab selection):
  1. **Warning banner** (amber-100, warning icon) when open orders/PS sessions exist: **لسه فيه {open_orders} طلب مفتوح و{running_sessions} جلسة بلاي ستيشن شغالة — الأرقام مش نهائية** (colloquial).
  2. Stat tiles: **إجمالي المبيعات, الخصومات, عدد الفواتير, متوسط الفاتورة, متوسط اليوم**; **المصروفات, الربح**.
  3. Section **الأرباح** tiles: **تكلفة البضاعة المباعة, الربح الإجمالي, المصروفات التشغيلية, الربح الصافي, إيرادات الكافيه, إيرادات البلايستيشن, تكلفة الهالك**.
  4. Tables (each with empty state **لا توجد بيانات في هذه الفترة**): **طرق الدفع** (الطريقة/العدد/الإجمالي) · **الأصناف الأكثر طلبًا (قبل خصم الفاتورة)** with a combo **بالكمية / بالإيراد** · **المبيعات حسب القسم** · **البلاي ستيشن** (الجهاز/الإيراد/عدد الساعات/الماتشات) + `النسبة من المبيعات: {x}%` + match total line + `عدد جلسات الدفع المقدم: {n}` · **المصروفات حسب النوع** · **تفاصيل الأيام** (التاريخ/الفواتير/المبيعات/المصروفات/الربح) · **الأعلى ربحًا** · **هامش منخفض أو سالب** (empty text **لا توجد عناصر بهامش منخفض**).
  5. Export panel (CSV/Excel/PDF).
- **Fixed-height tables** (`fit_table_height`, up to 12 rows then internal scroll).
- ⚑ payment-method labels in the table are hard-coded **نقدي / إنستاباي**.

---

### 4.11 العملاء — Customers / آجل (`features/customers/customers_screen.py`)
- **Access**: both roles can open it and every control is enabled for both (no per-control role gating in the UI; credit rules are enforced in the service).
- **Components**: title **العملاء** · search (**بحث بالاسم أو رقم التليفون...**) · table **الاسم · التليفون · الرصيد المستحق · آخر نشاط · متأخر** (overdue rows: text `#B3261E`, marker `!`) · add row (placeholders **الاسم**, **رقم التليفون (اختياري)**, credit limit spin with ⚑ suffix ` ج.م`, button **إضافة عميل**) · selected-customer actions: **كشف الحساب**, payment amount field (placeholder **المبلغ**) + **تسجيل دفعة (نقدي)** and **تسجيل دفعة (إنستاباي)**, **تذكير واتساب**, **تعطيل** · msg label.
- **Messages**: **تم الحفظ** · **تم تسجيل الدفعة** · amount error **مبلغ غير صحيح** (borrowed drawer string) · service errors shown as raw `str(error)` (English: `name is required`, `amount must be positive`) — §9.
- **Statement dialog** (`customer_statement_dialog.py`): title **كشف حساب: {name}**; columns **التاريخ · النوع · المبلغ · الرصيد بعدها**; types **فاتورة آجل / دفعة / تسوية / عكس (إبطال)**.
- **WhatsApp reminder text** (copied/sent): **تذكير من {cafe}: رصيدك المستحق {balance}. برجاء السداد في أقرب وقت. شكرًا**.
- **Credit sale dialog** (from Payment dialog) — §5.1.

---

### 4.12 الورديات والموظفين — Shifts & employees (`features/shifts/shifts_employees_screen.py`)
Title **الورديات والموظفين**; tab set depends on role:

| Tab | Owner | Cashier |
|---|:-:|:-:|
| **الوردية** (`shift_panel.py`) | ✔ | ✔ |
| **سجل الورديات** (`shifts_history_panel.py`) | ✔ | ✘ |
| **الحضور والانصراف** (`attendance_panel.py`) | ✔ | ✔ |
| **الموظفون** (`employees_panel.py`) | ✔ | ✘ |
| **الرواتب** (`payroll_panel.py`) | ✔ | ✘ |

- **الوردية**: status label (**لا توجد وردية مفتوحة** / **الوردية مفتوحة منذ {time} — {user}**) · open form **الرصيد الافتتاحي** + primary **فتح وردية** · close/handover form: **الكاش المعدود الآن**, **ملاحظات (اختياري)**, **تسليم إلى** + **إغلاق الوردية**, **تسليم الوردية لمستخدم آخر** · msg label · **تقرير الوردية** (text block: sales by method, discounts, voids, drawer difference). Open vs close inputs enable/disable by whether a shift is open. Success texts **تم إغلاق الوردية**, **تم تسليم الوردية بنجاح**. Invalid amount → **مبلغ غير صحيح**. Service errors (`a shift is already open`, `shift N is not open`) are shown **in English**.
- **سجل الورديات**: table **المستخدم · فتحت · أُقفلت · الفرق · الحالة**, status **مفتوحة / مُقفلة**.
- **الحضور والانصراف**: employee picker (**الموظف**; enabled only for Owner), status **في العمل منذ {time}** / **غير موجود**, **تسجيل حضور** (primary) / **تسجيل انصراف** (exclusive enable), `إجمالي الساعات هذا الشهر: {hours}`, table **اليوم · الحضور · الانصراف · معدَّل**, owner correction **تعديل (المالك فقط)** with `QInputDialog` **سبب التعديل (مطلوب)** (error as Msg box with raw text).
- **الموظفون**: list `name — job — نشط/معطّل`, form placeholders **الاسم / رقم التليفون (اختياري) / الوظيفة**, pay type (**شهري / يومي**), base amount (suffix ` ج.م`), linked login user (**بدون** or a user), **إضافة موظف**, **حفظ التعديلات**, **تعطيل/تفعيل**; **تم الحفظ**; errors raw (`name is required`).
- **الرواتب**: month field (**الشهر**), table **الموظف · الأساسي · الحوافز · السلف · الاستقطاعات · الصافي**, amount (suffix ` ج.م`) + note (**ملاحظة (اختياري)**), buttons **تسجيل سلفة / تسجيل استقطاع / تسجيل حافز**, payment method combo (نقدي/إنستاباي) + primary **تسجيل الدفع** (**تم تسجيل الدفع**), Export (`رواتب-YYYY-MM`). ⚑ export column titles are hard-coded Arabic.

---

### 4.13 سجل العمليات — Audit log (`features/audit/audit_log_screen.py`, **Owner only**)
- **Components**: title **سجل العمليات** · filters **من تاريخ**, **إلى تاريخ**, **المستخدم**, **نوع العملية**, **الخطورة** (**الكل / عادي / تنبيه / خطير**), search **بحث** (placeholder **بحث في الوصف...**) · count `عدد النتائج: {n}` · table **الوقت · يوم العمل · المستخدم · العملية · العنصر · الوصف · الخطورة** · pager **السابق** / `صفحة {page} من {total}` / **التالي** · Export panel (`سجل-العمليات-…`).
- **Row states**: `critical` rows are drawn with red text; warning/info use default. Prev/Next disabled at the ends.
- **Row double-click** → **Audit detail dialog** **تفاصيل العملية** (summary fields, **البيانات قبل وبعد** JSON block, or **لا توجد تفاصيل إضافية**, **تم**).
- **Empty**: `AUDIT_LOG_EMPTY` ("لا توجد عمليات مطابقة") is defined but **not shown**; the table is just empty.
- **Action labels** (≈70) live in `features/audit/action_labels.py` (e.g. login → تسجيل دخول, order_voided → إبطال فاتورة, drawer_count → جرد الدرج, day_closed → إقفال اليوم).

---

### 4.14 المنيو — Menu management (`features/menu/menu_screen.py`, **Owner only**)
- **Components**: title **المنيو** · tabs **المنتجات**, **الإضافات**.
- **Products tab**: toolbar — search **بحث بالاسم...**, checkboxes **إظهار المعطّل** and **المحذوفة**, buttons **إضافة منتج**, **استيراد منيو من CSV**, **تصدير المنيو CSV**. Body = products table (2/3) + categories panel (1/3).
- **Products table**: columns **الصورة · الاسم بالعربي · الاسم بالإنجليزي · السعر · الحالة · مراجعة**; status **نشط / معطّل**; review badge **⚠ السعر يحتاج مراجعة**; thumbnails 40 px, lazy-loaded. Buttons below: **تعديل**, **تعطيل/تفعيل**, **تأكيد السعر**, danger **حذف** — and in archive mode (**المحذوفة** checked; **إظهار المعطّل** disabled): **استعادة**, danger **حذف نهائي**. Edit-type buttons are disabled with no selection. Double-click row = edit.
- **Categories panel**: title **الأقسام**; list with first item **كل الأقسام** (inactive suffix ` (معطّل)`); checkbox **المحذوفة**; add (placeholder **اسم القسم**, **إضافة قسم**); **تعديل الاسم**, **↑ ↓**, **تعطيل/تفعيل**, **حذف**, archive mode **استعادة** / **حذف نهائي**. Errors: **من فضلك اكتب اسم القسم**, **اسم القسم موجود بالفعل**.
- **Delete flow** (product / category / add-on group / add-on): confirm **تأكيد الحذف**. If it has sales/recipe history → **سيتم أرشفة "{name}": سيختفي من شاشة الكاشير والمنيو، وتبقى فواتيره وتقاريره القديمة صحيحة كما هي. يمكن استعادته لاحقًا من فلتر "المحذوفة". متابعة؟** → success **تمت الأرشفة.**; else **سيتم حذف "{name}" نهائيًا ولا يمكن التراجع عن هذا -- لم يُستخدم من قبل في أي فاتورة أو وصفة. متابعة؟** → **تم الحذف النهائي.** Restore: **تمت الاستعادة.**; name clash → `QInputDialog` **الاسم "{name}" مستخدم الآن لعنصر آخر. اكتب اسمًا جديدًا للاستعادة:** (second clash → Msg box). Permanent delete: **حذف نهائي** / **سيتم حذف "{name}" نهائيًا ولا يمكن التراجع عن هذا. متابعة؟**; blocked → **تعذّر الحذف النهائي: لا يزال لهذا العنصر سجل سابق (مبيعات أو وصفة).**
- **Category delete with products**: dialog **القسم يحتوي على منتجات** — **قسم "{name}" يحتوي على {count} منتج. اختر ماذا تفعل بها قبل الحذف:** radios **نقل المنتجات إلى قسم آخر** (+ combo **نقل إلى قسم:**) / **حذف القسم ومنتجاته**; when no other category: **لا يوجد قسم آخر لنقل المنتجات إليه. أنشئ قسمًا جديدًا أولاً، أو اختر حذف القسم ومنتجاته.** (move radio disabled); move clash → **تعذّر النقل: المنتج "{name}" له اسم مكرر في القسم الهدف.**
- **Add-on groups tab** (`addon_groups_panel.py`): left = add-ons of the selected group (name, price, **إضافة إضافة**, toggle, **الوصفة**, delete/restore); right = groups list with title **مجموعات الإضافات**, **المحذوفة**, name field **اسم المجموعة**, spin **أقل عدد اختيار**, checkbox **أكبر عدد اختيار (اتركه فارغًا = بلا حد)** + spin, **حفظ المجموعة**, **إضافة مجموعة**, toggle, delete/restore. Errors: **من فضلك اكتب اسم المجموعة / اسم الإضافة**, **السعر غير صحيح**. Add-on price placeholder **سعر إضافي (جنيه)**.
- **Product dialog** (`product_dialog.py`): title **إضافة منتج** / **تعديل منتج**; fields **القسم** (combo), **الاسم بالعربي**, **الاسم بالإنجليزي (اختياري)**, **السعر (جنيه)**, **الصورة** (80×80 preview, **اختيار صورة**, **إزالة الصورة**), checkbox **نشط**, **الوصفة** (disabled until saved once; opens Recipe editor), **مجموعات الإضافات** (checkable list); buttons **حفظ / إلغاء**. Errors: **من فضلك اختر قسمًا** · **من فضلك اكتب الاسم بالعربي** · **هذا الاسم موجود بالفعل في هذا القسم** · **السعر غير صحيح (مثال: ٢٥ أو ٢٥.٥٠)** · **الملف المختار ليس صورة صالحة**. Image changes touch disk only on Save. Changing the price writes a *warning*-severity audit entry.
- **CSV import dialog** (`import_dialog.py`): title **استيراد منيو من CSV**; **اختيار ملف menu.csv**; preview table **الحالة · القسم · الاسم بالعربي · الاسم بالإنجليزي · السعر · ملف الصورة · ملاحظة**, status **جديد / موجود / غير صالح**; combo **تجاهل الموجود / تحديث السعر والصورة**; **بدء الاستيراد** (disabled until a valid file is loaded); messages **جاري الاستيراد...**, **من فضلك اختر ملف CSV**, **تعذرت قراءة الملف**, summary **تم الاستيراد: {new_count} جديد، {updated_count} تحديث، {skipped_count} تجاهل، {invalid_count} غير صالح، {missing_images_count} صورة مفقودة**. Export success: **تم تصدير المنيو إلى: {path}**.
- **Recipe editor** (`inventory/recipe_editor_dialog.py`, opened from product/add-on): title **وصفة: {name}**; rows of stock-item combo + qty (placeholder **الكمية لكل وحدة**) + **حذف**; **+ إضافة مكوّن**; labels **تكلفة الوحدة: {cost}** and **الهامش: {margin}%**; when no stock items exist **لا توجد عناصر مخزون — أضف عناصر من شاشة المخزون أولًا**; **حفظ / إلغاء**.

---

### 4.15 الإعدادات — Settings (`features/settings/settings_screen.py`, **Owner only**)
Title **الإعدادات** · 7 tabs, in this order:

| Tab | Content |
|---|---|
| **عام** | `GeneralSettingsForm` (scrollable) |
| **المستخدمون** | `UsersManagementWidget` |
| **التحديثات** | `UpdateCheckPanel` |
| **النسخ الاحتياطي والإقفال** | `BackupClosingPanel` |
| **الخصومات والتنبيهات** | `DiscountPresetsPanel` + `AlertsSettingsPanel` stacked in one scroll area |
| **عن البرنامج** | `AboutPanel` |
| **أدوات متقدمة** | `AdvancedToolsPanel` |

#### عام — `general_settings_form.py`
Form rows: **اسم الكافيه** · **وقت إغلاق اليوم التجاري** (text, `HH:MM`) · **أقل مدة محسوبة للبلاي ستيشن (دقيقة)** (1–180) · **تقريب السعر لأقرب (جنيه)** (1–100) · checkbox **تنبيه صوتي عند انتهاء الدفع المقدم** · **تنبيه قبل الانتهاء بـ (دقيقة، صفر = تعطيل)** (0–60) · **تكرار صوت المنبه كل (ثانية)** (3–120) · **صوت المنبه** (combo of bundled sounds + **تصفّح...**) · **مستوى صوت المنبه** (0–100) with buttons **تجربة الصوت** / **إيقاف** and hint **مستوى صوت ويندوز نفسه في الجهاز يؤثر أيضًا على شدة الصوت.** · **القفل التلقائي بعد (دقيقة)** (1–120) · checkbox **وضع ملء الشاشة (Fullscreen)** (tooltip **يمكن أيضًا التبديل بالضغط على F11**; applies immediately) · **حفظ** (`SETTINGS_SAVE_BUTTON`).
Errors: **من فضلك اكتب وقتًا صحيحًا بصيغة س:د** · **تعذّر نسخ ملف الصوت المختار**. Changed keys are audited. The success text **تم حفظ الإعدادات بنجاح** exists but is **not displayed** (save just clears the error label).

#### المستخدمون — `users_management.py`
Title **المستخدمون** · list `name — role — نشط/معطّل` · add row (name placeholder **الاسم**, role combo **كاشير/صاحب الكافيه**, PIN **الرقم السري**, confirm **تأكيد الرقم السري**, **إضافة مستخدم**) · actions section (disabled until a user is selected): rename field + **تعديل الاسم**, new PIN + confirm + **تغيير الرقم السري**, **تعطيل/تفعيل** · msg label.
Messages: **تم الحفظ بنجاح** · **من فضلك اكتب اسم المستخدم** · **الرقم السري يجب أن يكون من ٤ إلى ٦ أرقام فقط** · **الرقمان السريان غير متطابقين** · **هذا الرقم السري مستخدم من مستخدم آخر، اختر رقمًا مختلفًا** · **لا يمكنك تعطيل حسابك الحالي** · **لا يمكن تعطيل آخر صاحب كافيه نشط**.

#### التحديثات — `update_check_panel.py`
Button **فحص التحديثات** · status label · hidden-until-needed button **فتح صفحة التحميل**. States: **جاري الفحص...** (button disabled) → **أنت على آخر نسخة** | **يوجد إصدار جديد: {version}** (+ SHA-256 block labelled **بصمة التحقق (SHA-256)**) | failures: **تعذر الاتصال بالإنترنت. حاول مرة أخرى لاحقًا** · **تعذّر الاتصال الآمن. حدّث ويندوز أو نزّل التحديث يدويًا** · **رد غير صالح من رابط التحديثات** · **رابط التحميل غير موثوق، تم رفضه**. This is the only network call in the app.

#### النسخ الاحتياطي والإقفال — `backup_closing_panel.py`
Form: checkbox **تفعيل الإقفال اليومي** · **عدد النسخ المحتفظ بها** · **عدد النسخ الشهرية المحفوظة** · **تنبيه لو تأخرت النسخة الخارجية (بالأيام)** · **نسخة إضافية كل (ساعات، 0 = تعطيل)** · checkbox **نسخة احتياطية عند الخروج من البرنامج** · **رقم واتساب (مع كود الدولة)** · **طريقة الإرسال** (**واتساب لسطح المكتب / المتصفح / نسخ النص فقط**) · **المجلد الأساسي** and **المجلد الثاني (اختياري)** (each: path field + browse + **اختبار المجلد**) · red warning **المجلدان على نفس القرص — هذا ليس نسخة احتياطية ثانية حقيقية** · **حفظ**. Test result Msg box: **المجلد يعمل بشكل صحيح** / **تعذرت الكتابة في هذا المجلد**.
Status block **الحالة**: **آخر نسخة (المجلد الأساسي): {text}** · **آخر نسخة (المجلد الثاني): {text}** · **آخر إقفال: {text}** (text may be **لا توجد نسخة احتياطية بعد**). Actions: **نسخة احتياطية الآن**, **إقفال اليوم الآن** (primary), **إعادة المحاولة للمجلد الثاني**, **استرجاع نسخة**, **قائمة الإقفالات**, **عرض النسخ الاحتياطية**. While a background worker runs: **جاري التنفيذ...** and the three action buttons are disabled. Results: **تمت النسخة الاحتياطية بنجاح** · **فشلت النسخة الاحتياطية: {error}** · **تم إقفال اليوم بنجاح** · **اليوم مُقفل بالفعل، استخدم 'إعادة بناء التقرير'**. Backup verification error strings: فشل فحص سلامة النسخة الاحتياطية · إصدار قاعدة البيانات في النسخة الاحتياطية غير مطابق · عدد السجلات في النسخة الاحتياطية غير مطابق للبيانات الحالية · نسخة المجلد الثاني غير مطابقة للملف الأصلي · تعذر الوصول إلى المجلد · النسخة الاحتياطية فاضية أو حجمها صفر. A pending-prepaid warning line exists (`⏱ فيه {count} عداد دفع مقدم شغال`).
- **Backups list dialog** (`backups_list_dialog.py`): title **النسخ الاحتياطية**; table **التاريخ والوقت · المجلد (الأساسي/الخارجي) · النوع · الحجم · إصدار البرنامج · إصدار القاعدة · تم التحقق (نعم/لا)**; **فتح المجلد**; **حذف النسخ القديمة حسب السياسة** → **تم حذف {count} نسخة قديمة**; empty **لا توجد نسخ احتياطية بعد**.
- **Closures list dialog** (`closures_list_dialog.py`): title **قائمة الإقفالات**; columns **التاريخ · النسخة · المبيعات · النسخة الاحتياطية · الحالة** (**تم الإرسال** / **في الانتظار**, plus **تغيّر بعد الإقفال — أعد بناء التقرير** when stale); buttons **إعادة بناء التقرير**, **عرض النص**, **تم الإرسال**, **تم**. **عرض النص** opens `ClosingReportViewerDialog` (read-only text + **تم**).
- **Restore dialog** (`restore_dialog.py`): title **استرجاع نسخة احتياطية**; red **سيتم استبدال كل البيانات الحالية بالنسخة المختارة. هذا الإجراء لا يمكن التراجع عنه**; **اختيار ملف النسخة الاحتياطية**; checkbox **نسخ الصور المفقودة من النسخة الاحتياطية أيضًا**; **الرقم السري لتأكيد الاسترجاع**; danger **تأكيد الاسترجاع**. Errors: **الرقم السري غير صحيح** · **الملف تالف أو غير صالح** · **هذا الملف من إصدار أحدث من البرنامج الحالي** · lockout string. Success: Msg box **استرجاع نسخة احتياطية** / **تم تجهيز الاسترجاع، سيُعاد تشغيل البرنامج الآن** (app restarts).
- **Daily report text** (WhatsApp/copy; `closing_text.py`, ⚑ all hard-coded Arabic): weekday names الإثنين…الأحد, **عدد الفواتير**, **إجمالي المبيعات**, **نقدي / إنستاباي**, **الخصومات**, PS section, **مصروفات اليوم**, **الربح الإجمالي**, **الربح الصافي**, **تكلفة الهالك**, month summary, **⚠️ من يوم سابق**, **جرد الدرج: مطابق تمامًا / زيادة / عجز**, plus backup status lines **النسخة الاحتياطية: تمت ✅ / فشل المجلد الأساسي ⚠️ / فشل المجلد الثاني ⚠️**.

#### الخصومات والتنبيهات — two stacked panels
- **الخصومات المحفوظة** (`pos/discount_presets_panel.py`): title; list `name — kind amount [— معطّل ⚑]`; row: name field (**اسم الخصم**), kind combo (**مبلغ ثابت (جنيه)** / **نسبة مئوية (%)**), amount spin (1–100 000); **إضافة خصم محفوظ**, toggle **تعطيل/تفعيل**; msg **تم الحفظ** / error **اسم الخصم مطلوب**.
- **إعدادات التنبيهات** (`dashboard/alerts_settings_panel.py`): title **إعدادات التنبيهات**; 7 checkboxes (⚑ **جلسات بلايستيشن طويلة**, **عملاء متأخرون في السداد**, **تأخر النسخة الاحتياطية الخارجية**, **عناصر مخزون ناقصة**, **الدرج لم يُفتح اليوم**, **وردية مفتوحة من يوم سابق**, **فواتير موردين غير مدفوعة**); spins ⚑ **ساعات جلسة البلايستيشن الطويلة** (1–24), **أيام تأخر العميل** (1–90), **أيام تأخر فاتورة المورد** (1–90); **حفظ** (no confirmation text shown).

#### عن البرنامج — `about_panel.py`
Logo · **ديربي** (title) · **الإصدار: {version}** · **مجلد البيانات: {path}** · **الخطوط والأيقونات** + **خط Cairo وخط Montserrat مرخّصان بموجب SIL Open Font License؛ الشعار والأيقونات من تصميم ديربي.** · button **فتح فولدر السجلات**.

#### أدوات متقدمة — `advanced_tools_panel.py` + `go_live_cleanup_dialog.py`
Title **أدوات متقدمة**; danger button **تصفية بيانات التجربة** → dialog of the same title with a red multi-line warning (deletes orders, PS sessions, expenses, supplies, closures log and backup log; resets invoice numbering; keeps users, settings, menu, PS devices/rates, tables, expense categories & recurring; auto-backup first and aborts if it fails), **الرقم السري لصاحب الكافيه**, **اكتب كلمة "تصفية" للتأكيد**, danger **تأكيد التصفية**. Errors: **الرقم السري غير صحيح** · lockout · **كلمة التأكيد غير صحيحة** · **فشل أخذ نسخة احتياطية، تم إيقاف العملية ولم يُحذف أي شيء:\n{error}**. Success: **تمت التصفية بنجاح. تم أخذ نسخة احتياطية قبل الحذف في: {path}**.

---

## 5. Dialogs catalogue (modal)

### 5.1 POS dialogs
| Dialog | File | Opened from | Contents | Actions | States / validation |
|---|---|---|---|---|---|
| **Add-on picker** — title `اختر الإضافات — {product}` | `pos/addon_dialog.py` | product card with add-on groups | one label per active group; radios if `max_select == 1`, checkboxes otherwise; each option `name (+price)` | **إضافة للسلة**, **إلغاء** | Wrong count/required group missing → red **من فضلك اختر الإضافات المطلوبة حسب الشروط** |
| **Discount** — **خصم** | `pos/discount_dialog.py` | cart **خصم** | optional **خصومات محفوظة** preset buttons (fill kind/value/reason) · kind combo (**مبلغ ثابت (جنيه)** / **نسبة مئوية (%)**) · **القيمة** · **السبب** · **الرقم السري لصاحب الكافيه** (Cashier only) | **تطبيق الخصم**, **إزالة الخصم** | **السبب مطلوب** · **الخصم أكبر من الإجمالي الفرعي** · **السعر غير صحيح (مثال: ٢٥ أو ٢٥.٥٠)** (borrowed menu string, also used for a bad percent) · **الرقم السري غير صحيح** · lockout (0:0) |
| **Payment** — **الدفع** | `pos/payment_dialog.py` | **دفع**; takeaway card quick-pay | `الإجمالي المطلوب: x` (title) · **المبلغ المستلم (اختياري)** with live `الباقي: x` | primary **نقدي**, primary **إنستاباي**, plain **آجل** | Session still running → **في جلسة شغالة، أوقفها الأول**. `ShiftRequiredError` is not caught here (§9). `PAYMENT_CONFIRM_BUTTON` is unused |
| **Credit sale** — **بيع بالآجل** | `customers/credit_sale_dialog.py` | Payment → **آجل** | total · **العميل** combo · quick-create row (**الاسم**, **رقم التليفون (اختياري)**, **عميل جديد**) · primary confirm | confirm | **اسم العميل مطلوب** · **البيع بالآجل غير مسموح للكاشير حاليًا** · over limit → opens Owner-PIN prompt, then retries (the explanatory string `CUSTOMERS_LIMIT_EXCEEDED_NEEDS_PIN` is not shown; service text shown raw) |
| **Invoice** — **الفاتورة** | `pos/invoice_dialog.py` | after pay; sales-log double-click | logo · cafe name · badge **نسخة** (if reprint) · red badge **ملغاة** if void · **رقم الفاتورة** · **التاريخ** · **الترابيزة** / **الجهاز** / **تيك أواي — {label}** · lines `name × qty — total` + `+ addon (price)` + note · **الإجمالي الفرعي** · **الخصم** + **سبب الخصم** (if any) · **الإجمالي** (title) · **طريقة الدفع** · **الكاشير** | **تم** | on-screen only (no printer; `print_invoice` is a hook). An آجل sale stores `payment_method = NULL`, so the **طريقة الدفع** line is simply **omitted** for credit invoices (nothing says it was sold on credit — §9) |
| **Owner-PIN prompt** — **الرقم السري لصاحب الكافيه** | `pos/owner_pin_prompt.py` | non-empty cancel by Cashier; credit over limit | masked PIN | **تم** / **إلغاء** | wrong PIN is reported by the caller via Msg box |
| **Cancel confirm** | `pos/cancel_order_ui.py` | Cashier screen, Tables cards | `QMessageBox.question` **تأكيد الإلغاء** / **هل تريد إلغاء هذا الطلب؟** | Yes/No (stock Qt button text) | wrong PIN → box **خطأ** / **الرقم السري غير صحيح** |

### 5.2 PlayStation dialogs
| Dialog | Fields | Actions | Validation |
|---|---|---|---|
| **دفع مقدم** / **تمديد بمبلغ** (`ps_prepaid_dialog.py`) | **الوضع** (Single/Multi; locked on extend; remembers last mode) · **المبلغ (جنيه)** + quick buttons `10 20 30 50 100` · **طريقة الدفع** (نقدي/إنستاباي) · live preview `= {minutes} دقيقة ({rate}/ساعة)` · owner PIN for Cashier | **تأكيد** | **السعر غير صحيح (مثال: ٢٥ أو ٢٥.٥٠)** · **المبلغ لا يكفي لدقيقة واحدة على الأقل** · Cashier below-minimum hint **هذا المبلغ أقل من أقل مدة محسوبة ({minutes} دقيقة) -- يحتاج موافقة صاحب الكافيه** · rate-not-set message · **الرقم السري غير صحيح** · lockout |
| **ضبط وقت البدء** (`ps_adjust_start_dialog.py`) | **وقت البدء الجديد (س:د)** prefilled with current Cairo start time · owner PIN (Cashier) | **حفظ** | **من فضلك اكتب الوقت بصيغة س:د** · **لا يمكن أن يكون وقت البدء في المستقبل** (a future time is first rolled back one day, so this rarely fires) · **لا يمكن أن يكون وقت البدء أكثر من ١٢ ساعة قبل الآن** · PIN errors |

### 5.3 Other dialogs
| Dialog | File | Notes |
|---|---|---|
| **Move order** — **نقل الفاتورة** (or **تحويل لترابيزة** when restricted to tables) | `tables/move_order_dialog.py` | label **اختر الترابيزة الجديدة**; list of free tables and free PS devices (`name (البلاي ستيشن)`); **تم**/**إلغاء**. Errors **الترابيزة المطلوبة مشغولة بالفعل** · **في جلسة شغالة، أوقفها الأول** |
| **New invoice type** — **اختر نوع الفاتورة** | `dashboard/daily_stats_screen.py` | §4.1 |
| **Recurring due** — **مصروفات ثابتة مستحقة هذا الشهر** | `expenses/recurring_due_dialog.py` | Owner, auto-popup after login. Intro **المصروفات التالية مستحقة هذا الشهر، أكّد المبلغ أو تجاوزها**. One row per due template with editable amount, **تأكيد** (creates the expense) and **تجاوز هذا الشهر**; error **المبلغ غير صحيح**; empty **لا يوجد مصروفات ثابتة مستحقة**. |
| **Reorder list** — **قائمة إعادة الطلب** | `inventory/reorder_list_dialog.py` | table **المورد · العنصر · الحالي · المستهدف · الكمية المقترحة** (**بدون مورد** group), **نسخ كنص** → **تم النسخ**; empty **لا توجد عناصر ناقصة** |
| **Stock item** — **عنصر مخزون** | `inventory/inventory_dialogs.py` | **الاسم**, **الوحدة** (جرام/كيلوجرام/مل/لتر/قطعة), **الحد الأدنى للتنبيه**, **نشط**; errors **الاسم مطلوب**, **يوجد عنصر بهذا الاسم** |
| **Waste** — **تسجيل هالك** | " | **الكمية**, **السبب**; errors **كمية غير صحيحة**, **السبب مطلوب** |
| **Stocktake** — **جرد مخزون** | " | **الكمية الحالية في النظام** (read-only), **الكمية الفعلية بعد الجرد**, **ملاحظة**, live `الفرق: {difference} ({value})`; error **كمية غير صحيحة** |
| **Supplier** — **مورد** | " | **الاسم**, **رقم الهاتف (اختياري)**, **ملاحظات**; error **الاسم مطلوب** |
| **Purchase** — **تسجيل مشترى جديد** | " | **المورد (اختياري)** (first option `—` ⚑), **التاريخ**, checkbox **تم الدفع**, line rows (stock item combo + **الكمية** + **تكلفة الوحدة (قرش)** — *piasters*, unlike every other money field which is EGP) + **حذف**, **+ إضافة سطر**, `الإجمالي: x`, button **حفظ المشترى**; errors **أضف سطر واحد على الأقل**, **تأكد من الكمية والتكلفة في كل سطر**, **لا توجد عناصر مخزون — أضف عناصر من شاشة المخزون أولًا** |
| **Drawer dialogs** | `inventory/drawer_dialogs.py` | §4.7 |
| **Audit detail** | `audit/audit_detail_dialog.py` | §4.13 |
| **Statement / backups / closures / restore / cleanup** | — | §4.11, §4.15 |
| **Error box** | `core/utils/error_log.py` | §2.2 |

### 5.4 Native/system dialogs in use
`QFileDialog` (open image, open `menu.csv`/`.db`, save CSV, choose folder, choose sound file; filter strings are English: `Images (*.png *.jpg *.jpeg *.bmp *.gif)`, `CSV (*.csv)`, `SQLite DB (*.db)`) · `QInputDialog.getText` (note, void reason, restore name, attendance correction reason) · `QMessageBox` question/information/warning with stock Qt button captions (not localized by the app).

---

## 6. Shared widgets and building blocks

| Widget | File | What it is |
|---|---|---|
| `StatTile` | `core/theme/stat_tile.py` | variant `card`; big value (Montserrat→Cairo, **18 pt** bold, centered, role=title) over a centered, word-wrapped subtitle caption. `set_value(text, role)` re-roles the value (title / success / warning / error) — used by the external-backup tile |
| `ExportPanel` | `reports/export_panel.py` | row of **تصدير CSV**, **تصدير Excel**, **تصدير PDF** + status label + hidden **فتح المجلد**. States: idle → **جاري التصدير...** (buttons disabled) → **تم التصدير إلى: {path}** (+ open-folder shown) or **تعذر التصدير. تم تسجيل تفاصيل الخطأ.**. Used in Reports, Expenses, Drawer, Inventory (×2), Payroll, Audit log — **not** in Sales log despite the string comment |
| `HourlyBarChart` | `dashboard/hourly_bar_chart.py` | §4.1.3 |
| `_build_bar_row` | `dashboard/daily_stats_screen.py` | label + proportional black/amber bar in a `#B8B8BB` track (16 px) + value |
| Tab bar (`configure_tab_widget`) | `core/theme/tab_bar.py` | custom `QTabBar`: width = text + 48 px, min height 44, no eliding, scrolls if tabs exceed width. Selected tab: amber-900 text + 2 px amber-500 bottom border |
| `configure_table` / `fit_table_height` / `right_item` / `centered_item` / `mark_as_danger` | `core/theme/table_style.py` | row height 44, hidden vertical header, header min 40 right-aligned, elide-right; helper items right-align Arabic text, center short values, paint `#B3261E` text |
| `ProductCard`, `ProductGrid` | `pos/` | §4.2 |
| `_OpenOrderCardWidget`, `OpenOrdersPanel` | `dashboard/open_orders_panel.py` | §4.1.1 |
| `AlertsCenter` | `dashboard/alerts_center.py` | §4.1.2 |
| Banners | closing / prepaid alarm / report warning | all `variant="banner"` (amber-100 bg, amber-300 bottom border) |
| `size_dialog` / `fraction_size` | `core/theme/scale.py` | dialogs ask for a fraction of the screen's available geometry (no fixed pixel sizes) |
| Icons | `core/theme/icons.py` | 18 glyphs × {dark, light} × {24, 32} × {1x, 2x}: `arrow_back backup cashier check download expenses lock menu minus playstation plus reports sales_log search send settings tables trash user warning`; logo variants transparent / on-cream / on-black / on-amber; mark variants transparent / mono-black / mono-white; login bean-tile texture |

Common **row-list panels** (categories, tables, devices, users, expense categories, recurring, discount presets, supply lists) share one pattern: `QListWidget` + message label (red) + add row + per-row action buttons that stay **disabled until a row is selected**; inactive entries get the suffix ` (معطّل)` (`USERS_INACTIVE_LABEL`) and the toggle button flips between **تعطيل** and **تفعيل**.

---

## 7. State catalogue (cross-cutting)

| State | Where it exists | Presentation |
|---|---|---|
| **Empty list/table** | most tables | usually just an empty table; explicit text only at: Home open orders (مفيش طلبات مفتوحة دلوقتي), Home no-sales day (لا توجد مبيعات في هذا اليوم حتى الآن), Supplies (لا توجد مستلزمات…), Tables takeaway (لا توجد طلبات تيك أواي مفتوحة الآن), Cart (السلة فارغة), Reports sections (لا توجد بيانات في هذه الفترة), low-margin (لا توجد عناصر بهامش منخفض), Reorder (لا توجد عناصر ناقصة), Backups list (لا توجد نسخ احتياطية بعد), Receipt (لا يوجد إيصال), Recurring due (لا يوجد مصروفات ثابتة مستحقة), Drawer not opened (لم يتم فتح الدرج اليوم بعد), Audit detail (لا توجد تفاصيل إضافية), Home comparison (لا توجد بيانات) |
| **Loading** | there is no skeleton/spinner anywhere. Only text states: **جاري الفحص...** (update check), **جاري التصدير...** (export), **جاري التنفيذ...** (backup/closing), **جاري الاستيراد...** (CSV), **جاري حفظ نسخة احتياطية...** (exit backup). Long work runs in `QThread` workers |
| **Error (inline)** | red msg label under the form (`role="error"`) — the dominant pattern |
| **Error (modal)** | `QMessageBox.warning` titled **خطأ** (void, wrong PIN on removals, empty-cart pay, delete blocked) |
| **Error (unhandled)** | global **حصل خطأ غير متوقع** box |
| **Success** | inline msg (**تم الحفظ**, **تم الحفظ بنجاح**, **تم تسجيل الدفعة**…) or Msg box titled **تم بنجاح** (menu delete/restore/export) or none |
| **Permission denied** | no screen/banner/toast. Hidden sections; disabled controls (date field, employee picker); service exceptions surfaced raw (`only the owner can void a paid order`, `only the owner can convert a supply into an expense`) — normally unreachable because the control is hidden |
| **Owner approval required** | cashier gets a masked PIN field inline (discount, PS adjust, prepaid below minimum) or the **Owner-PIN prompt** (cancel, credit limit); wrong PIN = **الرقم السري غير صحيح**; shares the *global login lockout* |
| **Locked (login)** | §2.3 — countdown, disabled button |
| **Auto-lock** | silent switch to login after idle |
| **Timer/alarm** | PS prepaid: running → expired → flashing + banner + sound → acknowledged |
| **Stale** | open order ≥ 2 h (amber-100 card); closure changed after closing (**تغيّر بعد الإقفال — أعد بناء التقرير**) ; external backup late (amber/red) |
| **Archived/inactive** | ` (معطّل)` suffix, status column **معطّل**, **المحذوفة** archive mode in Menu |
| **Previous-day carry-over** | badge/flag **من يوم سابق** on Tables cards, takeaway cards, PS card |
| **Negative/low stock** | status text **ناقص** / **سالب** (text only, no color) |

### Status vocabularies (exact words)
- **Order/invoice**: مدفوعة · ملغاة · باطلة (+ badge ملغاة on invoice for void)
- **Payment method**: نقدي · إنستاباي · آجل
- **Table**: فاضية · مشغولة · طلب فارغ
- **PS device**: فاضي · شغال ({Single/Multi}) · متوقف وفيه فاتورة · متوقف، فاتورة فارغة · دفع مقدم ({mode}) · انتهى الوقت
- **User/entity**: نشط · معطّل · (expenses) فعّال · ملغي
- **Stock**: طبيعي · ناقص · سالب
- **Purchase**: مدفوع · غير مدفوع
- **Shift**: مفتوحة · مُقفلة
- **Closure**: تم الإرسال · في الانتظار
- **CSV row**: جديد · موجود · غير صالح
- **Audit severity**: عادي · تنبيه · خطير
- **External backup**: سليمة · متأخرة · غير موجودة
- **Customer ledger**: فاتورة آجل · دفعة · تسوية · عكس (إبطال)
- **Drawer ledger**: فتح الدرج · بيع نقدي · مصروف · مشترى · إيداع · سحب · استرجاع نقدي · تسوية جرد
- **Priority**: عادي · مستعجل

---

## 8. Visual design as implemented

### 8.1 Colors (source: `derby/core/theme/tokens.py`, consumed by `stylesheet.py`)

**Brand**
| Token | Hex | Role |
|---|---|---|
| `JET_BLACK` / `BLACK_900` | `#0F0F10` | sidebar, header, secondary button fill, primary text |
| `AMBER_GOLD` / `AMBER_500` | `#D98E04` | primary action fill, active indicator, focus ring, peak bar |
| `CREAM` | `#FAF6F0` | page background; text on dark |
| `WHITE` | `#FFFFFF` | cards, inputs, table body |

**Black scale**: `BLACK_700 #292929` (sidebar active/hover, secondary hover) · `BLACK_500 #454545` (secondary text, `INFO`) · `BLACK_300 #777777` (takeaway border, disabled text) · `BLACK_100 #B8B8BB` (borders, disabled fill, text-on-dark muted).
**Amber scale**: `AMBER_900 #9C6200` (warning text, selected tab text) · `AMBER_700 #B87900` (primary pressed) · `AMBER_500 #D98E04` · `AMBER_300 #E9AD36` (primary hover, banner bottom border) · `AMBER_100 #F5D18A` (badges, banners, selected list row, stale card, placeholder image fill).

**Semantic**
| Token | Hex | Used for |
|---|---|---|
| `BACKGROUND` | `#FAF6F0` | all widgets/windows |
| `SURFACE` / `SURFACE_BORDER` | `#FFFFFF` / `#B8B8BB` | cards, inputs, tables |
| `TEXT_PRIMARY` / `TEXT_SECONDARY` | `#0F0F10` / `#454545` | body / `role=subtitle` |
| `TEXT_ON_DARK` / `TEXT_ON_DARK_MUTED` | `#FAF6F0` / `#B8B8BB` | sidebar, header |
| `PRIMARY_FILL` (+hover/pressed) | `#D98E04` (`#E9AD36` / `#B87900`) | `variant="primary"` buttons, selected chip, price pill, input focus border |
| `PRIMARY_TEXT` | `#0F0F10` | text on amber (never white/cream) |
| `SECONDARY_FILL` (+hover/pressed) | `#0F0F10` (`#292929` / `#0F0F10`) | `variant="secondary"` (defined; **no screen uses it**) |
| `GHOST_*` | border `#B8B8BB`, text `#0F0F10` | `variant="ghost"` / `flat="true"` (defined; **no screen uses it**) |
| `DISABLED_FILL` / `DISABLED_TEXT` | `#B8B8BB` / `#777777` | disabled buttons |
| Plain `QPushButton` (no variant) | white fill, `#B8B8BB` border, hover = cream | default for most buttons |

### 8.2 Status / state colors
| Meaning | Color | Where |
|---|---|---|
| **Danger / error** | `DANGER #B3261E` (pressed `#8C1D17`) | `role="error"` labels, `danger="true"` buttons (white text), critical audit rows, overdue customers, alert rows (error), flags line on PS card, ▼ comparison, backup tile "غير موجودة" |
| **Danger tint** | `#F6D4D1` + 2 px `#B3261E` border | flashing PS card when prepaid alarm is unacknowledged |
| **Success** | `SUCCESS #1E6F46` (bold 600) | `role="success"`: ▲ comparison, backup tile "سليمة" |
| **Warning** | `WARNING = AMBER_900 #9C6200` (bold 600) | `role="warning"`: alert rows, backup tile "متأخرة" |
| **Info** | `INFO = #454545` | defined; no widget uses `role="info"` |
| **Banner** | bg `#F5D18A`, bottom border `#E9AD36` | closing banner, prepaid alarm banner, alerts center, report warning |
| **Badge** | bg `#F5D18A`, text `#0F0F10`, radius 4, bold | state/mode badges, **مستعجل**, PS state |
| **Open-order kind rail** (4 px, right edge) | PS `#D98E04` · table `#0F0F10` · takeaway `#777777` | Home open-orders cards |
| **Stale order** | bg `#F5D18A` | open order ≥ 2 h |
| **Chip selected** | bg `#D98E04`, black text, no border | category & filter chips |
| **Product hover / pressed** | 1 px / 2 px `#D98E04` border | product card |
| **Bars** | track `#B8B8BB`, fill `#0F0F10`, accent `#D98E04` | Home category/PS bars, hourly chart (peak = amber) |
| **Table free/busy, stock low/negative, invoice paid/void, shift open/closed** | **no color** — text only | by design ("never color alone") but several have *no* color at all |
| Tab selected | text `#9C6200`, 2 px `#D98E04` underline | all tab bars |
| Sidebar active | bg `#292929`, text `#D98E04`, 3 px `#D98E04` right border | nav |
| Focus | 2 px `#D98E04` outline (+ amber border on inputs) | buttons & inputs |
| xlsx export header | fill `#D98E04`, font `#0F0F10` bold | `export_service.py` |

Contrast rules from `docs/BRAND.md`: amber is never used as text on cream/white (except amber-900 for warning/selected-tab text and amber-500 on the black sidebar). Enforced by `tests/test_theme_contrast.py`.

**Off-token colors in code** (the only ones): `#D0D4DA` border on the product-dialog image preview (`menu/product_dialog.py:97`, a cool grey that is not in the palette); `QColor("white")` in `core/selftest.py` (test image only).

### 8.3 Typography
| Item | Value |
|---|---|
| UI font | **Cairo** (family string `"Cairo"`), bundled: `Cairo-Regular.ttf`, `Cairo-SemiBold.ttf`, `Cairo-Bold.ttf` in `assets/fonts/` |
| Latin / numbers font | **Montserrat** declared first in `latin_numeric_font()` (`setFamilies([Montserrat, Cairo])`) for StatTile values, PS timers/countdowns, open-order elapsed, PS price line. **The Montserrat `.ttf` files are not in `assets/fonts/`** (only `MONTSERRAT-PLACEHOLDER.md` + `OFL.txt`), so today everything renders in Cairo |
| Sizes (px, via QSS) | body **15** · small **13** (`FONT_SIZE_SMALL`, defined, not used by QSS) · subtitle **16** (primary-button text, sidebar items) · title **20** (role=title, weight 700) · display **28** (PS elapsed & prepaid countdown, set in code) |
| Sizes set in code (points) | StatTile value **18 pt** · PS price line **14 pt** · open-order elapsed **16 pt** (`tokens.FONT_SIZE_SUBTITLE` passed as a *point* size) — mixed px/pt units |
| Weights | regular 400 · medium 500 (ghost buttons, sidebar items) · semibold 600 (buttons, chips, badges, tabs, headers, success/warning) · bold 700 (titles, price pill, active sidebar) |
| Direction | `app.setLayoutDirection(Qt.RightToLeft)`; table cells: Arabic text right-aligned, numbers/status centered |
| Digits | UI uses Western digits in tables/prices; some static texts use Arabic-Indic numerals (e.g. "٤ إلى ٦", "١٢ ساعة", "(١-٣١)") |

### 8.4 Spacing, radius, sizes
| Token | Value |
|---|---|
| Spacing | 4 · 8 · 12 · 16 · 24 · 32 (`SPACE_1…8`) |
| Radius | 4 (`SM`: badges, scrollbar handle) · 8 (`MD`: buttons, inputs, tables) · 12 (`LG`: cards) · 999 (pill: chips, price pill) |
| Control heights | primary CTA **48** (login/keypad; QSS primary uses default 40 with larger font) · default button **40** · input **40** · table row **44** · chip min **32** · tab min **44** · square icon button **40×40** |
| Card | white, 1 px `#B8B8BB`, radius 12 |
| Window | main min 1024×680; dialogs sized as fractions of the screen |
| Effects | none: no shadows, gradients, transitions, animations (deliberate, for weak PCs) |

---

## 9. Findings, gaps and inconsistencies found while reading

Listed because they affect any redesign; none were changed.

**States that are missing or silent**
1. **No empty-state message** on: PlayStation grid (no active devices), Cashier chooser (no free tables), product grid (no match), Sales log, Audit log (the `AUDIT_LOG_EMPTY` constant exists, unused), most inventory/customer/employee tables.
2. **Invalid date/month text is silently ignored** in Reports (all 3 tabs) and Expenses (the previous data stays on screen with no error); Sales log date likewise has no validation message.
3. **No loading indicator** other than text; no progress bar for export, import or backup.
4. **No UI for permission denied**; sections are hidden, a couple of raw service exceptions can surface in English if reached.
5. The prepaid-alarm banner swallows all service errors silently.

**English / developer text reaching the user** (raw `str(error)` from services): PS card errors (`device N already has a running session`, `device N has no running prepaid timer`, …), Shift panel (`a shift is already open`, `shift N is not open`), Employees/Attendance/Payroll (`name is required`, `employee N is already clocked in`, `employee N is not clocked in`, `a reason is required`), Customers (`name is required`, `amount must be positive`), Drawer/Inventory (`amount must be positive`, `a note is required`, …), Sales-log void (`only the owner can void a paid order`). Cart/Discount/PS-adjust lockout messages always print "0 دقيقة و 0 ثانية".

**Unhandled path to the crash dialog**: when setting `require_open_shift` = 1 and no shift is open, `PaymentDialog._on_pay` and the Tables quick-pay do not catch `ShiftRequiredError` → global **حصل خطأ غير متوقع** box. The text `SHIFT_REQUIRED_ERROR` ("يجب فتح وردية قبل الدفع") exists but is never used. **`require_open_shift` and `cashiers_may_sell_on_credit` have no Settings control** (DB-only).

**Defined but never displayed** (`ar.py`): `LOGIN_ENTER_PIN`, `SIDEBAR_DAILY_STATS`, `EXPORT_CHOOSE_FOLDER_BUTTON`, `AUTO_LOCK_RETURN_TO_LOGIN`, `SETTINGS_SAVED_MESSAGE`, `SETTINGS_ERROR_INVALID_NUMBER`, `USERS_ROLE_LABEL`, `MENU_PRODUCTS_TITLE`, `MENU_RESTORE_NAME_PROMPT_LABEL`, `ADDON_DIALOG_QTY_LABEL`, `DISCOUNT_ERROR_LOCKED`, `PAYMENT_CONFIRM_BUTTON`, `EXPENSES_MANAGE_CATEGORIES_BUTTON`, `EXPENSES_CATEGORY_TOTALS_TITLE`, `EXPENSES_ERROR_SELECT_ROW`, `EXPENSE_RECEIPT_LABEL`, `RECURRING_ADD_BUTTON`, `RECURRING_DUE_AMOUNT_LABEL`, `SHIFT_ALREADY_OPEN_ERROR`, `SHIFT_REQUIRED_ERROR`, `EMPLOYEES_TITLE`, `EMPLOYEES_PAY_TYPE_LABEL`, `EMPLOYEES_BASE_AMOUNT_LABEL`, `EMPLOYEES_LINKED_USER_LABEL`, `EMPLOYEES_ERROR_NAME_REQUIRED`, `PAYROLL_AMOUNT_LABEL`, `PAYROLL_ALREADY_PAID_THIS_MONTH`, `CUSTOMERS_NOTES_LABEL`, `CUSTOMERS_CREDIT_LIMIT_LABEL`, `CUSTOMERS_SAVE_BUTTON`, `CUSTOMERS_REACTIVATE_BUTTON`, `CUSTOMERS_PAYMENT_METHOD_LABEL`, `CUSTOMERS_PAYMENT_NOTE_LABEL`, `CUSTOMERS_LIMIT_EXCEEDED_NEEDS_PIN`, `DASHBOARD_RECEIVABLES_LABEL`, `DASHBOARD_RECEIVABLES_OVERDUE_LABEL`, `ALERTS_CENTER_EMPTY`, `DASHBOARD_CASH_IN_DRAWER_LABEL`, `DASHBOARD_DRAWER_NOT_OPENED`, `DRAWER_COUNT_HISTORY_COLUMN_DIFFERENCE`, `PROFIT_REVENUE_LABEL`, `AUDIT_LOG_EMPTY`. (Detected by text search for the constant name; treat as "no reference found".) Notably there is **no Home tile for receivables or cash-in-drawer** and **no Customers "reactivate"/notes/credit-limit editing** in the UI even though strings for them exist.

**Arabic text outside `ar.py`** (contradicts CLAUDE.md rule 5, "all Arabic strings live in `ar.py`"): `reports_screen.py` payment labels · `alerts_settings_panel.py` (7 checkboxes + 3 row labels) · `discount_presets_panel.py` (` — معطّل`) · `export_service.py` (all export/PDF/Excel/CSV headings) · `closing_text.py` (whole daily report) · `shifts/shift_service.py` (shift report lines) · `payroll_panel.py` (export headers) · `audit/action_labels.py` and all `summary_ar` audit strings · ` ج.م` spin suffixes (customers, employees, payroll) · `—` placeholder in purchase supplier combo · default expense category **أدوات شغل** and fallback cafe name **ديربي** · export filename stems.

**Inconsistencies in vocabulary / register**: formal vs colloquial Arabic (`مفيش طلبات مفتوحة دلوقتي`, `لسه فيه … الأرقام مش نهائية`, `فاضية` vs `فاضي`, `مشغولة` vs `شغال`); two spellings **البلاي ستيشن** (sidebar/title) vs **بلايستيشن** (alerts, home dialog, audit); "جنيه" vs ` ج.م` vs the inventory purchase field in **قرش**; `الإجمالي الفرعي` vs `إجمالي`; payment methods mapped in several places with different coverage (Reports hard-codes نقدي/إنستاباي/آجل, Sales log maps all three, Invoice dialog maps only cash/instapay).

**Behavioural/UI quirks worth knowing**
- Role gating is by hiding; Customers, Drawer, Supplies and Shifts expose **all controls to Cashiers** that their screens contain (permission helpers like `manage_customers` exist but are unused).
- Stock Qt button captions (Yes/No/OK) are not localized in `QMessageBox.question` and `QInputDialog`.
- `variant="secondary"`, `variant="ghost"`/`flat="true"` and `role="info"` are defined in QSS with **zero users** in `derby/`; `FONT_SIZE_SMALL` is likewise unused. **Plain white buttons dominate**; there are 24 `variant="primary"` buttons app-wide.
- An آجل (credit) invoice shows no payment-method line at all (the method is stored as NULL), so the invoice never says it was sold on credit.
- Table free/busy, order status, stock status and shift status carry meaning in text only (no color), unlike PS alarm/alerts/overdue which do use color.
- Several screens (Cashier chooser, Tables management, PS management, Payment/Discount dialogs, Invoice) set no role/variant styling on titles and dialogs have no explicit size → they look noticeably plainer than Home/Reports/PS cards.
- Sidebar reuses the `expenses` icon for 3 unrelated sections (المخزون, الخزنة, المستلزمات), `reports` for الرئيسية and سجل العمليات, `cashier` for الكاشير and الورديات والموظفين.
- Montserrat is configured but absent (see §8.3).
