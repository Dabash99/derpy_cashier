# PlayStation Corner

## Table of contents

1. [PlayStation screen](#playstation-screen)
2. [Device management panel](#device-management-panel)
3. [Pricing logic](#pricing-logic)
4. [Matches (ماتشات)](#matches-ماتشات)
5. [Prepaid time, countdown, and alarm (دفع مقدم)](#prepaid-time-countdown-and-alarm-دفع-مقدم)
6. [App closed / crashed mid-session](#app-closed--crashed-mid-session)
7. [Flow diagrams](#flow-diagrams)
8. [Unconfirmed](#unconfirmed)

---

## PlayStation screen

`derby/features/playstation/playstation_screen.py:PlaystationScreen` shows one
card per active device in a wrapping 3-column grid inside a scroll area
(`_GRID_COLUMNS = 3`, `playstation_screen.py:41`), plus an owner-only "إدارة
الأجهزة" tab (`PsDeviceManagementPanel`) gated by
`permissions.manage_ps_devices(user["role"])`
(`playstation_screen.py:283-286`).

A single shared 1-second `QTimer` (`playstation_screen.py:266-268`) drives all
card refreshes, but only runs while at least one device actually has a
running session — `_update_timer_state` starts/stops it based on
`card.has_running_session()` (`playstation_screen.py:328-333`), to stay light
on a weak PC per the code comment at the top of the file.

### Device card states and buttons

Each `_DeviceCard` (`playstation_screen.py:45`) reads live state from
`ps_service.current_state(conn, device_id)` on every `refresh()`
(`playstation_screen.py:135-187`) and shows one of four states:

| State | Condition | Buttons visible |
|---|---|---|
| Running | `state["running_session"]` is not `None` | تشغيل فردي/مشترك hidden; "تحويل لفردي/مشترك" (switch), "إيقاف" (stop), "ضبط وقت البدء" (adjust start), "فتح الفاتورة" (open invoice) |
| Stopped with order (has items) | no running session, order exists, `orders_repo.list_order_items(...)` non-empty | start buttons, "فتح الفاتورة", "نقل" (move) |
| Empty order (no items left) | order exists but has zero items (its only `ps_time` line was voided) | start buttons, "إغلاق الفاتورة الفارغة" (one-click close, no approval) |
| Free | no order at all | start buttons only |

Button wiring, exactly (`playstation_screen.py:96-124`):

- **تشغيل فردي** / **تشغيل مشترك** (`_start_single_button` / `_start_multi_button`)
  → `self._on_start(ps_service.MODE_SINGLE / MODE_MULTI)` →
  `ps_service.start_session` (`playstation_screen.py:201-209`). Errors shown
  inline: `DeviceRateNotSetError` (rate is 0/unset for that mode) or
  `SessionRunningError` (device already has a running session) —
  `ps_service.py:43-51`.
- **تحويل لفردي/مشترك** (switch button, label flips per current mode,
  `playstation_screen.py:164-166`) → `_on_switch` → `ps_service.switch_mode`.
  This **stops the current session as non-final** (`is_final=False`, so the
  30-minute minimum is never applied here — see Pricing) and immediately
  starts a new session in the other mode on the same order
  (`ps_service.py:66-90`). Raises `DeviceRateNotSetError` if the new mode's
  rate is unset.
- **إيقاف** (`_stop_button`, danger-styled) → `_on_stop` →
  `ps_service.stop_session` → `_stop_session_internal(..., is_final=True)`
  (`ps_service.py:93-107, 130-149`): bills the final leg of the visit
  (applying the per-visit minimum if needed), writes one `ps_time`
  `order_items` row, updates the session row, recomputes order totals, and
  commits.
- **ضبط وقت البدء** (adjust start) → opens `PsAdjustStartDialog` (only
  visible/meaningful while running, `playstation_screen.py:196, 230-233`).
- **فتح الفاتورة** (open invoice) → `_on_open_invoice` → emits
  `order_opened(order["id"])`, which `PlaystationScreen` re-emits up to the
  shell to route to the order/cart screen (`playstation_screen.py:235-238,
  316`).
- **نقل** (move, only shown when stopped-with-order) → `_on_move` → opens
  `MoveOrderDialog` scoped to `("table", "device")` targets
  (`playstation_screen.py:247-254`).
- **إغلاق الفاتورة الفارغة** (close empty invoice, only shown for an
  empty leftover order) → `_on_close_empty_invoice` → `orders_service.cancel`,
  no owner approval required (`playstation_screen.py:240-245`).

### Empty / error states

- **No devices**: `reload()` just builds zero cards into the grid
  (`playstation_screen.py:307-321`) — no explicit "no devices" placeholder
  message is rendered; the grid area is simply blank. *(see Unconfirmed)*
- **Device already occupied** (start while running): blocked at the
  service layer by `SessionRunningError` before any DB write
  (`ps_service.py:49-50`), surfaced as inline red text via `_error_label`.
  There's no "occupied" state shown in the grid itself since a card always
  reflects one device's one order, so a card simply looks "Running" rather
  than appearing as a free slot.
- **Rate not configured**: starting a session on a device whose relevant
  rate is `0` raises `DeviceRateNotSetError` with the Arabic message
  `ar.PS_ERROR_RATE_NOT_SET.format(mode=...)` (`ps_service.py:46-48`).

---

## Device management panel

`derby/features/playstation/ps_device_management_panel.py:PsDeviceManagementPanel`
is a plain CRUD list, owner-only (gated by the parent screen, not by the
panel itself). Actions, each followed by `reload()` and
`devices_changed.emit()`:

- **إضافة جهاز** (add device) → `_on_add` → `ps_service.add_device` →
  `ps_devices_repo.create_device(conn, name)` with both rates defaulting to 0
  (`ps_device_management_panel.py:135-143`, `ps_devices_repo.py:13-23`).
  Empty name is rejected client-side (`ar.PS_DEVICE_ERROR_NAME_REQUIRED`).
- **إعادة تسمية** (rename) → `_on_rename` → `ps_service.rename_device`
  (`ps_device_management_panel.py:145-155`).
- **حفظ الأسعار** (save rates) → `_on_save_rates` → parses both rate fields
  with `parse_product_price` (money parser) and calls `ps_service.set_rates`,
  which sets `single_rate_piasters_per_hour` and
  `multi_rate_piasters_per_hour` independently per device
  (`ps_device_management_panel.py:157-169`, `ps_service.py:242-258`). This is
  the "pricing mode per device": each device carries its own Single and
  Multi hourly rate; there is no other per-device pricing mode (e.g. no
  flat-rate or tiered mode).
- **تحريك لأعلى/لأسفل** (move up/down) → `_on_move` → `ps_service.move_device`
  → `ps_devices_repo.move_device` swaps `sort_order` with the neighbor
  (`ps_device_management_panel.py:171-177`, `ps_devices_repo.py:56-69`).
- **تعطيل/تفعيل** (deactivate/reactivate) → `_on_toggle_active` →
  `ps_service.set_device_active`. Deactivating a device that has an open
  order or a running session is rejected with `SessionRunningError`
  → shown as `ar.PS_DEVICE_ERROR_CANNOT_DISABLE_BUSY`
  (`ps_device_management_panel.py:179-190`, `ps_service.py:261-267`). This is
  called out in the file's module docstring as "the one business rule beyond
  plain CRUD" (`ps_device_management_panel.py:1-4`).
- **حفظ الأسعار** now saves **two pairs of prices in one click**: the
  hourly rates (`ps_service.set_rates`, unchanged) and the two fixed
  match prices (`ps_service.set_match_prices`,
  `ps_device_management_panel.py:172-180`), each in its own `QLineEdit`
  row (`PS_DEVICE_SINGLE_MATCH_PRICE_LABEL`/`PS_DEVICE_MULTI_MATCH_PRICE_LABEL`,
  added below the hourly-rate row). The two saves are **not** merged into
  one audit entry — `set_rates` still logs `"ps_device_rate_changed"` via
  `audit_repo.log` directly, while `set_match_prices` logs a separate
  `"ps_match_price_changed"` via `audit_service.log` (WARNING severity,
  before/after prices in `details`) — see [Matches](#matches-ماتشات)
  below.

Deactivated devices are excluded from the live grid (`list_devices(conn,
active_only=True)` in `playstation_screen.py:314`) but still show (with an
"(غير نشط)" suffix) in the management list (`ps_devices_repo.list_devices`
with no filter, `ps_device_management_panel.py:114-116`).

---

## Pricing logic

All pure math lives in `derby/features/playstation/pricing.py`, with no DB or
Qt dependency, per its module docstring ("Everything is integer math on
piasters/minutes/seconds").

### Configured values

Read from `settings_repo` at billing time, in `ps_service.py:28-37`:

- `ps_min_minutes` — default `"30"` → the 30-minute per-visit minimum
  (`ps_service.py:28-29`).
- `rounding_step_egp` — default `"5"`, converted to piasters
  (`* 100`) in `_rounding_step_piasters` (`ps_service.py:32-33`). **This
  confirms the rounding step is a setting (editable value), not hardcoded**,
  though its default is 5 EGP.
- `ps_long_session_hours` — default `"6"` → used only for the "جلسة طويلة"
  (long-session) UI flag, not pricing (`ps_service.py:36-37`).

### actual_minutes_from_seconds

```python
def actual_minutes_from_seconds(elapsed_seconds: int) -> int:
    elapsed_seconds = max(0, elapsed_seconds)
    minutes = (elapsed_seconds + 59) // 60
    return max(1, minutes)
```
(`pricing.py:9-14`) — elapsed time is rounded UP (`ceil`) to the next whole
minute, with a floor of 1 minute, and a negative elapsed (if the system clock
moved backwards) is clamped to 0 before this.

### The 30-minute minimum rule

```python
def billed_minutes_for_session(prior_billed_total, this_actual_minutes, min_minutes, is_final):
    if not is_final:
        return this_actual_minutes
    if prior_billed_total + this_actual_minutes >= min_minutes:
        return this_actual_minutes
    return min_minutes - prior_billed_total
```
(`pricing.py:17-28`). The docstring on this function is explicit about the
rule: the per-visit minimum (`settings.ps_min_minutes`) is applied **once per
order**, only at the FINAL stop of a visit, by topping up the billed minutes
of that one final leg so the visit's *cumulative* billed total reaches the
minimum. A mode switch (`is_final=False`, from `switch_mode`) always bills
exactly the actual minutes — never topped up — and once a prior final stop
already reached the minimum, `prior_billed_total` alone satisfies the first
branch so the minimum is never reapplied on a later final stop of the same
order. `prior_billed_total` comes from
`ps_sessions_repo.sum_billed_minutes_for_order`, which sums `billed_minutes`
of this order's already-stopped, non-voided sessions
(`ps_sessions_repo.py:55-63`).

### Rounding — per-line, not per-visit

```python
def ps_price(hourly_rate_piasters: int, billed_minutes: int, step_piasters: int) -> int:
    """price = hourly_rate x billed_minutes / 60, rounded to the nearest step."""
    return ps_session_price_piasters(hourly_rate_piasters, billed_minutes, step_piasters)
```
(`pricing.py:31-33`), which delegates to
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

Each call to `ps_price` / `ps_session_price_piasters` is invoked exactly
once per session leg, in `_billed_minutes_and_price`
(`ps_service.py:110-114`), itself called once per `stop_session` or
`switch_mode` leg (`ps_service.py:99, 79`). Because the function takes only
that one leg's `billed_minutes` and rounds immediately, **each session line
(single or multi) is rounded to the nearest `rounding_step_egp`
independently** — a multi-session visit (e.g. switch single→multi→single,
each generating its own `ps_time` order-item line) is the *sum of
already-rounded lines*, not one rounding applied to the visit's total. This
matches the rule stated in `CLAUDE.md`'s "PlayStation session pricing"
convention verbatim, and the code and the doc agree.

Each stopped leg becomes its own `order_items` row of kind `"ps_time"`
(`orders_repo.create_order_item(..., "ps_time", ...)`, `ps_service.py:138-141`),
carrying the already-rounded `price` as both unit price and line total
(`create_order_item(..., price, 1, price, note, ...)`).

---

## Matches (ماتشات)

A fixed-price "ماتش" line is a **second, independent billing lane per
device** — it exists alongside (not instead of) the hourly single/multi
sessions documented above. Each device carries its own
`single_match_price_piasters`/`multi_match_price_piasters` (migration
0018), set on the Device management panel (see the "حفظ الأسعار" bullet
above), completely separate from its hourly rates.

### Billing model

- **ماتش فردي** / **ماتش مشترك** buttons on the device card
  (`playstation_screen.py`'s `_DeviceCard`, added next to the hourly
  price label) call `ps_service.add_match(conn, device_id, mode,
  user_id)` (`ps_service.py:239-291`), which looks up the device's
  *current* match price for that mode (`_match_price_for_mode`,
  `ps_service.py:216-217`) and, if it is `> 0`, creates (or bumps) one
  `order_items` line of `kind='ps_match'` on the device's current order
  (`orders_service.get_or_create_device_order` — the same lazily-created
  "device order" every hourly `ps_time` line and plain product line
  already shares). If the price is `0` (unset), the button is shown
  **disabled** with a tooltip (`ar.PS_ERROR_MATCH_PRICE_NOT_SET`) rather
  than raising only on click — mirroring how an unset hourly rate
  disables the start buttons.
- **Never triggers the per-visit minimum and never rounds.**
  `pricing.py`'s `billed_minutes_for_session`/`ps_price` rules apply only
  to `ps_time` sessions; a match is billed at its exact snapshot price —
  `qty x price` as the line total — with zero `actual_minutes`/
  `billed_minutes` and **no `ps_sessions` row at all** (it has its own
  table, `ps_matches` — see `12-database.md`). The module-section
  comment above `ps_service.add_match` states this plainly: "fixed
  price, no minimum, no rounding, zero minutes" (`ps_service.py:213`).
- **Merge rule**: pressing the same mode button again, at the device's
  *current* price, bumps the existing active line's `order_items.qty`
  by 1 (`ps_matches_repo.find_active_line`, keyed on `(order_id,
  device_id, mode, price_snapshot_piasters)`, backed by a matching
  unique partial index `idx_ps_matches_active_line` — migration
  0018) instead of creating a second line. If the device's match price
  for that mode changed since an earlier line was added, the next press
  starts a **separate** new line at the new price — each line's
  `price_snapshot_piasters` is frozen at creation time, the same
  snapshot discipline as `ps_sessions.rate_snapshot_piasters_per_hour`.
- **Live count**: `ps_service.match_counts_for_order` (`ps_service.py:225-236`)
  sums each active line's `order_items.qty` (not a row count) per mode
  and is shown on the device card as `ar.PS_MATCH_COUNTS_LABEL`
  ("ماتشات: فردي N — مشترك M"), and again in reports/closing text as the
  same per-device and grand-total breakdown — see
  `09-closing-backup-reports.md`.

### Device-level prices

Both match prices live on `ps_devices` (`single_match_price_piasters`,
`multi_match_price_piasters`, migration 0018) and are owner-set from
`PsDeviceManagementPanel` — see the "حفظ الأسعار" bullet in
[Device management panel](#device-management-panel) above for exactly
how the save/audit split works.

### Merge rule / removal (owner-PIN)

Removing a match line, from the cart (`CartPanel._on_remove_match`,
`cart_panel.py:268-291`), always asks for confirmation first
(`ar.POS_REMOVE_MATCH_CONFIRM_TITLE`, with
`POS_REMOVE_MATCH_LINE_CONFIRM_MESSAGE` for the whole line or
`POS_REMOVE_MATCH_ONE_CONFIRM_MESSAGE` for one unit off a multi-qty
line), then requires **owner PIN approval for a non-owner requester**
(`ask_for_owner_pin`) before calling `ps_service.remove_match`
(`ps_service.py:294-343`) — **the exact same approval mechanism as
removing a `ps_time` line**, never self-approved by a cashier regardless
of quantity. Unlike a `ps_time` line (only ever removable whole), a
match line supports **partial removal**: its own "−" button removes one
unit at a time (`qty_to_remove=1`); its "حذف" button removes the whole
line (`qty_to_remove=item["qty"]`). Removing the line's last unit marks
its `ps_matches` row voided (`ps_matches_repo.mark_voided` — never
deleted, same discipline as `ps_sessions_repo.mark_voided`) and deletes
the `order_items` row; removing fewer units just shrinks the line's
qty/total in place.

Cost/reporting notes, for completeness: `stock_service.
apply_sale_deductions` sets `cost_at_sale_piasters = 0` for a `ps_match`
line (no stock, no per-hour electricity/wear cost — that only applies to
billed *time*, `stock_service.py:211-215`); `reports_repo.
list_ps_match_rows` / `report_service._aggregate_ps_matches` fold match
revenue **into** each device's PS revenue while leaving its `minutes`
untouched (a match always adds 0 PS hours) — full figures in
`09-closing-backup-reports.md` and `12-database.md`.

---

## Prepaid time, countdown, and alarm (دفع مقدم)

A customer pays a fixed amount **up front**; it converts to minutes at
the device's *current* hourly rate for the chosen mode, runs a
persisted countdown on the device card (and a top-of-window banner), and
sounds an alarm once time is up. This is a **third** PlayStation billing
lane (alongside hourly sessions and matches), tracked in its own table,
`ps_prepaid_timers` (migration 0019) — see `12-database.md`.

### The dialog → atomic session + invoice creation

- **ابدأ بمبلغ مدفوع** (`ar.PS_PREPAID_START_BUTTON`, shown only while
  the device has no running prepaid timer) opens `PsPrepaidDialog`
  (`ps_prepaid_dialog.py`): a mode combobox (remembers the
  last-used mode via `settings.ps_prepaid_last_mode`), a free-entry
  amount field (EGP) plus quick 10/20/30/50/100 EGP buttons, a payment
  method combobox (نقدي/إنستاباي), a live preview label
  (`ar.PS_PREPAID_PREVIEW_LABEL`, "= N دقيقة (rate/ساعة)"), and an
  owner-PIN field shown unconditionally for a non-owner requester (only
  actually enforced if the resulting minutes fall below
  `settings.ps_min_minutes` — same "shown unconditionally so the field
  never surprises the cashier mid-flow" pattern as the discount dialog).
- Confirming calls `ps_service.start_prepaid_session`
  (`ps_service.py:516-569`): rejects a rate of 0 for that mode
  (`DeviceRateNotSetError`), a device already running an hourly session
  or another prepaid timer (`SessionRunningError`), and an amount that
  cannot buy even 1 minute at the current rate
  (`InvalidPrepaidAmountError`, never approvable — unlike the per-visit
  minimum, which an owner/PIN can override). Minutes are
  `pricing.minutes_for_amount(amount_piasters, rate) =
  floor(amount_piasters * 60 / hourly_rate_piasters)` — pure integer
  math, **never rounded to `rounding_step_egp`** (that only applies to
  an hourly session's bill).
- Both the initial start and a later "تمديد بمبلغ" extension go through
  the same private helper, `_create_prepaid_event`
  (`ps_service.py:448-513`) — **one atomic transaction**: creates the
  `ps_prepaid_timers` row (only on the very first event, never on an
  extension), a dedicated order created **already paid**
  (`orders_repo.create_order_paid`: `status='paid'` directly, never
  `'open'` — so it never touches `idx_orders_one_open_per_device`, and
  the device's normal drinks/matches tab, if any, stays completely
  independent and separately payable), one `order_items` line of kind
  `ps_time`, a **terminal** `ps_sessions` row via
  `ps_sessions_repo.create_prepaid_event` (`is_prepaid=1`,
  `started_at_utc == stopped_at_utc` == the event's timestamp,
  `is_final=1`, `actual_minutes == billed_minutes == exactly the
  minutes this one event bought`), the usual stock-deduction bookkeeping
  (`stock_service.apply_sale_deductions`), and a cash-drawer entry if
  paid in cash — all committed together or rolled back together, so a
  crash partway through can never leave a half-billed timer (verified by
  `tests/test_ps_prepaid.py`'s simulated-failure case). Because each
  money event is its own terminal `ps_sessions` row (not a running
  total updated in place), every *existing* `ps_time` reports/cost query
  (`reports_repo.list_ps_item_rows`, `stock_service`'s `_ps_item_cost`,
  …) already picks up prepaid revenue and "PS hours = minutes sold"
  correctly, summing per row exactly as it always did — **no changes**
  were needed to any of that aggregation logic.

### Countdown

Remaining/overtime time is **always derived**, never an in-memory
counter: `pricing.remaining_and_overtime_seconds(started_at,
planned_minutes, now)` (`pricing.py:50-60`) computes `end_at =
started_at + planned_minutes` and returns `(max(0, remaining),
max(0, -remaining))`, where `started_at` is the timer's persisted
`started_at_utc` and `planned_minutes` is
`ps_sessions_repo.sum_minutes_for_prepaid_timer` — the sum of
`actual_minutes` across *every* linked event (the start plus every
extension) for that timer. This is exact immediately after an app
restart or a PC reboot, including a timer that is already expired. The
device card shows it via `_format_mmss_or_hmmss` (`MM:SS`, or
`H:MM:SS` once past an hour) plus a `QProgressBar` (range 0–1000)
tracking the elapsed fraction of the planned time.

### Pre-warning

Once per timer, when `remaining_seconds <= settings.ps_prewarn_minutes *
60` (default 5 minutes; `0` disables it) **and** the timer has not been
pre-warned yet (`ps_prepaid_timers.prewarned_at_utc IS NULL`): the
app-level scheduler (see below, and `13-background-timers.md`) plays
`ps_alarm_sound.play_prewarn()` once (if
`settings.ps_alarm_sound_enabled`) and marks `prewarned_at_utc`
(`ps_service.mark_prepaid_prewarned`) so it never repeats for that
timer — only an extension (which calls
`ps_prepaid_timers_repo.clear_alarm_state`) can make it eligible to
pre-warn again, since the countdown then has genuinely fresh remaining
time.

### Expiry alarm

Once `remaining_seconds <= 0` and the alarm has not been acknowledged
(`alarm_acknowledged_at_utc IS NULL`, i.e. `prepaid_timer_state`'s
`should_alarm` is true): the app-level 1-second scheduler
(`app.py`'s `AppController._on_prepaid_tick`) replays
`ps_alarm_sound.play_alarm()` every `settings.ps_alarm_repeat_seconds`
(default 10) and drives two visible things at once — a **non-blocking
top-of-window banner** (`PrepaidAlarmBanner`, visible from *any* screen,
not only PlayStation) and, on the device card itself while the
PlayStation screen is open, a **flashing red background**
(`QFrame[variant="card"][prepaidAlarm="true"]`, toggled on/off every
second by `PlaystationScreen._tick` — see `13-background-timers.md`).
Both surfaces offer the same four resolution actions.

### تم / إنهاء الجلسة / تمديد بمبلغ / كمّل بالساعة

The same four actions appear on both the device card (while expired/
alarming or while still counting down, per the visibility rules below)
and the `PrepaidAlarmBanner`:

| Action | Button constant | Service call | Effect |
|---|---|---|---|
| تم | `PS_PREPAID_ACK_BUTTON` | `ps_service.acknowledge_prepaid_alarm` | Silences the sound + flashing (shown only while `should_alarm` is true) — the timer stays expired/overtime until actually resolved by one of the next three actions. |
| إنهاء الجلسة | `PS_PREPAID_STOP_BUTTON` | `ps_service.stop_prepaid_session` | Early/early-or-late stop: what was already paid stays paid (no automatic refund); the reported minutes stay the full planned amount. Only the live countdown stops (`ended_reason='stopped_early'`). Always visible while a timer is running. |
| تمديد بمبلغ | `PS_PREPAID_EXTEND_BUTTON` | opens `PsPrepaidDialog(is_extend=True)` → `ps_service.extend_prepaid_session` | Another full atomic money event on the **same** timer (mode locked to the timer's own mode, no re-asking) — adds its minutes to the countdown and clears any earlier pre-warning/acknowledgement, since there is now genuinely fresh remaining time. Always visible while a timer is running. |
| كمّل بالساعة | `PS_PREPAID_CONVERT_BUTTON` | `ps_service.convert_prepaid_to_hourly` | Stops the timer (`ended_reason='converted'`, its sold minutes/price untouched — nothing is re-billed) and starts a normal, **running** hourly `ps_sessions` row in the same mode on the device's own order, with `minimum_waived=True` so the per-visit minimum is never re-applied on top of a visit the prepaid part already satisfied. Shown **only once the timer has actually expired** (`prepaid["is_expired"]`). |

### Mutual exclusion with hourly sessions

A device cannot run an hourly session and a prepaid timer at the same
time. Since a prepaid timer never creates an `orders`-table "open
order" of its own (its invoice is already `'paid'`), the normal
one-open-order-per-device index cannot catch this cross-table conflict
by itself — so `ps_service` checks `ps_prepaid_timers_repo.
get_running_timer` explicitly, raising the same `SessionRunningError`
(via a shared `_prepaid_running_error` helper, `ps_service.py:83-85`),
in **four** places: `start_session` (can't start hourly while prepaid
is running), `start_prepaid_session` (can't start prepaid while hourly
or another prepaid is running), `set_device_active` (can't deactivate a
device with a running prepaid timer), and `orders_service.move_order`
(can't move a device's order away while its prepaid timer is running,
**and** can't move an order *into* a device whose only "busy" signal is
a prepaid timer with no open order of its own to be caught by the
existing open-order check).

### Voiding a prepaid invoice

Voiding **any** paid prepaid invoice — the initial start or a later
extension — via `orders_service.void()` also stops **the whole timer**
(`ended_reason='voided'`) and, if it was paid in cash, reverses the
original drawer entry with a `TYPE_REFUND` entry, logging a dedicated
`"ps_prepaid_voided"` audit entry (CRITICAL severity) in addition to the
normal `"order_voided"` entry. **There is no partial void**: voiding one
extension's invoice stops the entire timer, not just that one event —
the code explicitly calls this out as out of scope
(`orders_service.py`, comment above the void-time prepaid handling).

### Settings

Four settings govern this feature, all seeded by migration 0019 and
owner-editable on the General settings tab — see `10-settings.md` for
the full field table: `ps_alarm_sound_enabled` (default `"1"`),
`ps_prewarn_minutes` (default `"5"`), `ps_alarm_repeat_seconds` (default
`"10"`), and `ps_prepaid_last_mode` (default `"single"`, set
programmatically by the dialog itself, not exposed as a General-tab
field).

---

## App closed / crashed mid-session

Traced precisely through the code:

- **Elapsed time is never an in-memory counter.** Every place elapsed time
  is computed — `current_state` (for the live card display,
  `ps_service.py:171-173`) and `_stop_session_internal` (for billing,
  `ps_service.py:131-132`) — re-derives it as
  `(now - parse_utc_iso(session["started_at_utc"])).total_seconds()`, where
  `started_at_utc` is the value persisted in the `ps_sessions` row at
  `start_session` time. The module docstring states this explicitly: "Timers
  are always computed from a UTC `started_at` read back from the DB (never a
  running in-memory counter), so elapsed time survives an app restart or a
  PC reboot." (`ps_service.py:1-5`). So if the app is closed (or the PC is
  rebooted) while a session is running, and the app is reopened later, the
  session row is still present in `ps_sessions` with `stopped_at_utc IS
  NULL` (`get_running_session`, `ps_sessions_repo.py:45-48`), the card
  recognizes it as the still-running session, and the elapsed time shown /
  billed on eventual stop is computed from the real wall-clock gap between
  the original `started_at_utc` and whenever it's finally stopped — i.e. the
  customer is billed for the full real-world duration the PlayStation was
  "checked out," not reset to zero and not frozen at shutdown time.
- **There is no special "was the app closed while a session ran" recovery
  step** beyond this — the running session simply stays running in the DB
  indefinitely until a cashier/owner clicks "إيقاف" (stop) on it, whenever
  that happens, even if that's hours or days after the crash. The UI flags
  this via `is_long_session` (elapsed ≥ `ps_long_session_hours`, default 6h)
  and `is_previous_day` (`ps_service.py:181, 183`, surfaced as
  `ar.PS_FLAG_LONG_SESSION` / `ar.PS_FLAG_PREVIOUS_DAY` badges on the card,
  `playstation_screen.py:146-150`), and there's a dashboard "alerts" check
  over `ps_sessions_repo.list_running_sessions` for long-running sessions
  (`ps_sessions_repo.py:121-125`, consumed by
  `derby/features/dashboard/alerts_service.py`) — but these are just
  warnings, not automatic stop/recovery.
- **What `run_startup_consistency_check` actually recovers** is a different,
  narrower failure: a session that was *already stopped* (`stopped_at_utc`
  set) but crashed between creating its `order_items` row and committing
  (`order_item_id IS NULL`) — e.g. the process died inside
  `_stop_session_internal`'s try block right after `ps_sessions_repo.stop_session`
  but before `conn.commit()` reached the order item, or some other
  inconsistency where the stop was recorded but the billable line wasn't.
  This function is called once at every app startup
  (`derby/app.py:272`, comment: "repairs any PlayStation session stopped
  mid-crash; logs each repair") and re-derives the price/line for each
  orphan found by `ps_sessions_repo.list_stopped_sessions_without_order_item`
  (`ps_sessions_repo.py:128-131`), logging one `ps_consistency_repair` audit
  entry per repair (`ps_service.py:273-302`). **It does not touch sessions
  that are still running (`stopped_at_utc IS NULL`)** — those are left alone,
  by design, since their elapsed time is still meaningful and recoverable
  from `started_at_utc` whenever they eventually get stopped.
- Because `_stop_session_internal` writes the order item and session update
  and `orders_service.recompute_totals` all inside one `try` block with an
  explicit `conn.commit()` / `conn.rollback()` on exception
  (`ps_service.py:137-149`), a crash *during* that block either leaves the
  session still fully "running" in effect (nothing committed) or fully
  consistent (everything committed) — except for the specific "stopped but
  no order item" orphan state the startup check targets, implying that
  narrow window is the one gap the code's authors identified and patched
  for.

---

## Flow diagrams

### Starting a session

```mermaid
flowchart TD
    A[Cashier clicks تشغيل فردي/مشترك] --> B[ps_service.start_session]
    B --> C{Rate for mode > 0?}
    C -- No --> D[DeviceRateNotSetError shown inline]
    C -- Yes --> E{Device already has a running session?}
    E -- Yes --> F[SessionRunningError shown inline]
    E -- No --> G[orders_service.get_or_create_device_order]
    G --> H[ps_sessions_repo.create_session: started_at_utc = now, rate snapshot, mode]
    H --> I[audit_repo.log ps_session_started]
    I --> J[bus.notify -> screens refresh]
    J --> K[Card now shows Running state, live timer ticking from started_at_utc]
```

### Stopping / billing a session

```mermaid
flowchart TD
    A[Cashier clicks إيقاف] --> B[ps_service.stop_session, is_final=True]
    B --> C[elapsed_seconds = now - started_at_utc]
    C --> D[actual_minutes = ceil elapsed_seconds/60, min 1]
    D --> E[prior_billed_total = SUM billed_minutes of order's stopped sessions]
    E --> F{prior_billed_total + actual_minutes >= ps_min_minutes?}
    F -- Yes --> G[billed_minutes = actual_minutes]
    F -- No --> H[billed_minutes = ps_min_minutes - prior_billed_total]
    G --> I[price = ps_price rate, billed_minutes, rounding_step -- rounded THIS LINE only]
    H --> I
    I --> J[orders_repo.create_order_item kind=ps_time, price, note]
    J --> K[ps_sessions_repo.stop_session: stopped_at_utc, actual/billed minutes, price, order_item_id]
    K --> L[orders_service.recompute_totals]
    L --> M[conn.commit -- all-or-nothing]
    M --> N[audit_repo.log ps_session_stopped + bus.notify]
```

### Transferring a session (switch mode / move order)

```mermaid
flowchart TD
    subgraph Switch mode on same device
        A1[Cashier clicks تحويل لفردي/مشترك] --> B1[ps_service.switch_mode]
        B1 --> C1[_stop_session_internal is_final=False: bills actual minutes only, no 30-min top-up]
        C1 --> D1[New ps_sessions row created: same order_id, new mode, started_at_utc = now]
        D1 --> E1[audit_repo.log ps_session_mode_changed + bus.notify]
    end
    subgraph Move order to another device or table
        A2[Cashier clicks نقل on a stopped-with-order card] --> B2[MoveOrderDialog lists free tables/devices]
        B2 --> C2[orders_service.move_order]
        C2 --> D2{Device still has a running session?}
        D2 -- Yes --> E2[SessionRunningError -- stop the session first]
        D2 -- No --> F2{Target table/device already has an open order?}
        F2 -- Yes --> G2[TableBusyError / DeviceBusyError -- never merges]
        F2 -- No --> H2[Order's table_id/device_id updated to target]
    end
```

### Prepaid time lifecycle (دفع مقدم)

```mermaid
flowchart TD
    A[Cashier clicks ابدأ بمبلغ مدفوع] --> B[PsPrepaidDialog: mode, amount, payment method]
    B --> C[ps_service.start_prepaid_session]
    C --> D{Rate set, no running hourly/prepaid, amount buys >= 1 minute?}
    D -- No --> E[Error shown inline -- nothing written]
    D -- Yes --> F[_create_prepaid_event: ONE transaction]
    F --> G[ps_prepaid_timers row created, status=running]
    F --> H[orders_repo.create_order_paid -- status='paid' directly]
    F --> I[order_items line kind=ps_time + terminal ps_sessions row, is_prepaid=1]
    F --> J[stock deductions + cash-drawer entry if cash]
    J --> K[conn.commit -- all-or-nothing]
    K --> L[audit_repo.log ps_prepaid_started + bus.notify]
    L --> M[Device card shows live countdown from started_at_utc + planned_minutes]

    M --> N{remaining_seconds <= prewarn_minutes * 60?}
    N -- Yes, once --> O[play_prewarn sound + mark_prepaid_prewarned]
    N -- No --> M
    O --> M

    M --> P{remaining_seconds <= 0?}
    P -- No --> M
    P -- Yes --> Q[should_alarm=true: banner + flashing card + repeating play_alarm sound]

    Q --> R{Cashier/owner action}
    R -- تم --> S[acknowledge_prepaid_alarm -- silences sound/flash, timer stays expired]
    S --> Q
    R -- إنهاء الجلسة --> T[stop_prepaid_session -- countdown stops, amount paid stays paid]
    R -- تمديد بمبلغ --> U[extend_prepaid_session -- another atomic money event on the SAME timer]
    U --> V[clear_alarm_state: prewarn/ack reset] --> M
    R -- كمّل بالساعة --> W[convert_prepaid_to_hourly -- timer stopped, normal running hourly session started, minimum_waived=true]
```

---

## Unconfirmed

- **No devices configured**: the grid tab renders with zero cards and no
  visible placeholder/empty-state message was found in
  `playstation_screen.py`; whether some other screen-level empty state
  exists elsewhere was not confirmed.
- **Crash recovery for a still-running session**: confirmed there is *no*
  explicit "recover/resume" step for a session still marked running at
  startup — it simply stays running and its elapsed time is always
  recomputed live from the stored `started_at_utc`. Whether this is
  intentional product behavior (likely, given the docstring) or a known gap
  for, e.g., a session left running for days by mistake, is not stated
  anywhere beyond the `is_long_session`/`is_previous_day` UI warning flags;
  there's no automatic cutoff.
  `run_startup_consistency_check` only repairs *stopped* sessions missing
  their order item — it was not possible to find, from the code alone, any
  documented rationale for why a running session is never auto-finalized on
  a day boundary or similar. Flagging as unconfirmed rather than guessing a
  policy.
  - Could not find the exact definition of `ar.PS_FLAG_LONG_SESSION` /
    `ar.PS_FLAG_PREVIOUS_DAY` Arabic text — not read as part of this task
    (lives in `derby/core/i18n/ar.py`), so their exact wording is unconfirmed
    here.
- **"Pause" action**: no pause button or service function was found for PS
  sessions — only start, stop (final), and switch mode (single↔multi) exist.
  Confirmed absent rather than assumed.
