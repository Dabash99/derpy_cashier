# Manual checklist — prepaid, matches timer, player tabs, drawer speed

Run on the cafe PC (or a copy of its database) after installing the build.
Use a test device with rates and match prices set (Settings → الأجهزة).
UI labels are quoted in Arabic exactly as they appear.

Tip: to fast-forward the matches timer without waiting, set the device's
"ماتش جديد كل (دقيقة)" to 1 minute in Settings → إدارة الأجهزة.

## A. Home screen
- [ ] الرئيسية has **no** "النقدية في الدرج" tile and no empty gap where it was.
- [ ] Start a prepaid session (ابدأ بمبلغ مدفوع). Within 5 s the device appears in
      "الطلبات المفتوحة" with its name, "مدفوع: X" and a live countdown "متبقي: MM:SS".
- [ ] On the PlayStation screen the card says "مدفوع مقدماً" and has **no**
      Start Single/Multi/prepaid buttons.
- [ ] Let it expire: the home card flips to overtime ("تجاوز: …").

## B1. Transfer a prepaid device
- [ ] On a prepaid card press "نقل لجهاز آخر" → only FREE devices are listed.
- [ ] Pick one: old device is فاضي, new device shows "مدفوع مقدماً".
- [ ] Remaining time on the new card equals the old one (±2 s), amount paid unchanged,
      even when the two devices have different hourly rates.
- [ ] Alarm still fires on the new device when time ends.
- [ ] Audit log (سجل العمليات) has "نقل دفع مقدم لجهاز آخر".

## B2. Cancel a prepaid invoice with refund
Open the drawer first (الخزنة → فتح الدرج) and note الرصيد المتوقع.
- [ ] **Full refund, cash** (e.g. 30 ج.م): "إلغاء واسترجاع" → confirm. الخزنة shows a
      "رد" entry of −30; expected cash is back to the original; المبيعات (daily stats /
      reports) no longer include the 30; the device is فاضي and the alarm stopped.
- [ ] **Partial refund, cash**: start 30 ج.م, cancel after a few minutes choosing
      "المدفوع ناقص سعر الوقت المستخدم" (or type your own amount). الخزنة shows
      −refund; reports show net sales = amount kept; PS hours drop proportionally.
- [ ] **InstaPay**: same, but الخزنة shows **no** new entry; the InstaPay total in
      reports/daily close is reduced.
- [ ] Invoice is still listed in سجل المبيعات (void or reduced) — never deleted.
- [ ] As a cashier the owner PIN is requested; wrong PIN refuses.
- [ ] Daily close report (إغلاق اليوم) totals match the screens above.
- [ ] Audit has "إلغاء دفع مقدم واسترجاع" (critical).

## C. Matches timer
- [ ] Tap "ماتش فردي": the card shows "ماتش 1 • الجاي بعد 14:59" immediately and the device
      bill has 1 match.
- [ ] Wait / use the 1-minute interval: the count goes up by itself and a green notice
      "اتضاف ماتش جديد" appears for a few seconds (non-blocking).
- [ ] **Restart test (45+ min):** note the count at start, close the app completely, wait
      so that ≥ 45 min have passed since start, reopen. Count = 1 + floor(elapsed / 15)
      (e.g. 4 after 45 min) — no matches lost, none doubled. Same after PC sleep.
- [ ] There is no pause button; the timer stops only via "إنهاء الماتشات" or by paying/
      closing the device bill.
- [ ] "+ ماتش" / "− ماتش" change the count but the countdown keeps running.
- [ ] Switch price type (فردي ↔ مشترك) mid-session: matches already created keep
      their old price (check the bill/pending list), new ones use the new price.
- [ ] Hourly-only devices behave exactly as before.

## D. Players
- [ ] "شاشة الماتشات" → "+ لاعب": name autocompletes from earlier players/customers; blank
      name becomes "لاعب 1", "لاعب 2"; "تعديل الاسم" works.
- [ ] With 3 players, matches arrive as "بانتظار الخسران" (badge on the card and dialog).
- [ ] **Rotation:** tap "خسر: <name>" repeatedly — the OLDEST pending match goes to
      that player at its stored price; chip totals update.
- [ ] A player leaves and comes back: his tab stays open; add him nothing new, just keep
      assigning to the same chip.
- [ ] **Several pending:** assign two in order, assign one individually from the pending
      row ("إسناد إلى ▾"), mark one "بدون خسران" — it disappears from billing.
- [ ] "تراجع" undoes the last assignment / بدون خسران (repeat to go further back).
- [ ] POS: open the device bill and add a product → "الطلب ده لمين؟" (default = last
      player). Two players ordering the same drink get two separate lines, each tagged
      `[name]`. "بدون لاعب" keeps it on the device bill.
- [ ] **One player closes while others continue:** "قفل فاتورة" → matches grouped
      (count × price), orders, total → pay cash. Others keep playing; he vanishes from
      the "خسر" buttons; the sale appears in سجل المبيعات, الخزنة, daily stats, reports.
- [ ] **آجل:** player named like an existing customer is pre-selected; otherwise pick or
      create one. Customer balance increases; no cash enters الخزنة.
- [ ] **Blocked close:** with an open player or a pending match, try "إنهاء الماتشات",
      pay the device bill, and move it to a table — each refuses with a message listing
      the reasons (open players' names / number of pending matches). After closing the
      players and resolving pending matches, it is allowed.
- [ ] **Last player:** closing him asks for confirmation; afterwards the matches timer is
      stopped, the device is free, and any hourly "وقت الجهاز" line is on his invoice.
      (If matches are still pending, the invoice closes but the device stays open and a
      message says why.)
- [ ] **No players:** start matches, never add a player → matches go straight onto the
      device bill (a new one every interval), pay it normally — works as before and
      ends the timer.
- [ ] Audit log has entries for: بدء/إنهاء وضع الماتشات, إضافة لاعب, إسناد ماتش, ماتش بدون
      خسران, تراجع, قفل فاتورة لاعب, نقل/إلغاء الدفع المقدم.

## E. الخزنة speed
- [ ] With months of data, الخزنة opens instantly (< 1 s); the ledger shows the newest 100
      rows with "عرض المزيد"; the CSV/Excel export still contains the full history.
- [ ] `.venv\Scripts\python.exe tools\bench_drawer.py --months 6 --per-day 60` prints
      build/show/reload times (see report for reference numbers).

## F. Layout (1366×768, 1024×768, 1920×1080)
- [ ] `.venv\Scripts\python.exe tools\ui_audit.py` reports no findings; look through
      `build\ui_audit\*.png` once, especially playstation_1024x768 and matches_dialog_*.
