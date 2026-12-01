# Derby — Background Timers, Schedulers, and Cross-Screen Signals

## Table of Contents

1. [Summary table](#summary-table)
2. [Timer details](#timer-details)
3. [The central "data changed" event bus](#the-central-data-changed-event-bus)
4. [Other cross-screen signals worth knowing](#other-cross-screen-signals-worth-knowing)
5. [Unconfirmed](#unconfirmed)

## Summary table

| Owner (file:class/function) | Interval | Trigger | What it does |
|---|---|---|---|
| `derby/app.py:AppController.__init__` (`_scheduler_timer`) | 30,000 ms (`SCHEDULER_INTERVAL_MS`) | app-wide, runs for the app's whole lifetime | Calls `_on_scheduler_tick` → runs due closings (`_run_closing(trigger="auto")`) and the optional N-hourly extra backup (`_maybe_run_auto_hours_backup`). |
| `derby/app.py:AppController._on_about_to_quit` (`timeout_timer`) | 15,000 ms, single-shot (`EXIT_BACKUP_TIMEOUT_MS`) | `app.aboutToQuit` | Caps how long the app will block on the exit-time backup safety net before quitting anyway. |
| `derby/core/events.py:_DataEventBus` (`_timer`) | 200 ms, single-shot (`_DEBOUNCE_MS`) | any `bus.notify()` call | Debounces bursts of data-change notifications into one `changed` signal emission. |
| `derby/features/shell/idle_filter.py:IdleTimer` (`_check_timer`) | 1,000 ms | app-wide event filter sees no mouse/keyboard/touch activity | Counts elapsed idle seconds; once `elapsed >= timeout_minutes * 60`, stops itself and emits `idle_timeout` (auto-lock). |
| `derby/features/auth/login_screen.py:LoginScreen` (`_lock_timer`) | 1,000 ms, started only while locked out | a failed PIN attempt trips the lockout | Calls `_refresh_lock_state` every second to count down the PIN-lockout message and re-enable the login button once the lockout expires. |
| `derby/features/dashboard/daily_stats_screen.py:DailyStatsScreen` (`_timer`) | 30,000 ms (`_REFRESH_INTERVAL_MS`) | always running while the screen exists | Calls `self.reload()` — keeps the "إحصائيات اليوم" dashboard numbers fresh even with no data-change event. |
| `derby/features/dashboard/open_orders_panel.py:OpenOrdersPanel` (`_refresh_timer`) | 5,000 ms (`_REFRESH_INTERVAL_MS`) | always running while the panel exists | Calls `self.reload()` — re-queries open orders/PlayStation sessions. |
| `derby/features/dashboard/open_orders_panel.py:OpenOrdersPanel` (`_tick_timer`) | 1,000 ms (`_TICK_INTERVAL_MS`) | always running while the panel exists | Calls `self._tick()` — updates each open order card's live elapsed-time label without a full reload. |
| `derby/features/playstation/playstation_screen.py:PlaystationScreen` (`_timer`) | 1,000 ms | started/stopped based on whether any PS session is running | A single shared timer drives every device card's live elapsed-time label; per the module docstring it is deliberately kept off when nothing is running, "kept light for a weak PC". |
| `derby/features/pos/cart_panel.py:CartPanel` (`_provisional_timer`) | 1,000 ms | started when the cart's order has a running PlayStation session, stopped otherwise (`cart_panel.py:145-154`) | Calls `_update_provisional_label` — live-updates the provisional (not-yet-billed) PS session price shown in the cart. |
| `derby/features/menu/products_table.py` | `QTimer.singleShot(0, ...)` | after the table is populated | Defers `_load_visible_thumbnails` to the next event-loop iteration (lets the table lay out before loading images). |
| `derby/features/pos/product_grid.py` | `QTimer.singleShot(0, ...)` | after the grid is populated | Defers `_reveal_visible_cards` the same way, for the product grid. |

## Timer details

### App-wide scheduler — `derby/app.py:AppController`

- `_scheduler_timer` (`QTimer(app)`, 30 s) is created once in
  `AppController.__init__` and parented to `app`, so it lives for the whole
  process. Each tick calls `_on_scheduler_tick`, which:
  1. Calls `_run_closing(trigger="auto")` — checks `settings_repo` for
     `closing_enabled` and due closures; if a closing worker
     (`ClosingWorker`, a `QThread` — `derby/features/closing/closing_worker.py`)
     is already running, the tick is skipped rather than queued.
  2. Calls `_maybe_run_auto_hours_backup` — an owner-configurable
     "نسخة إضافية كل N ساعات" extra backup between daily closings
     (`settings.backup_auto_hours`, `0` = disabled); silent either way (no
     dialog), retried on the next tick if it fails.
- On construction, `AppController` also runs one immediate closing check
  with `trigger="catchup"` (`derby/app.py:85`), so a closing that was due
  while the app was closed still happens promptly after launch.
- `_on_about_to_quit` (`derby/app.py:178-207`) runs on `app.aboutToQuit`: if
  no restore is staged and an exit-time backup is due
  (`closing_service.exit_backup_is_due`) and enabled
  (`backup_on_exit_enabled` setting), it shows a progress dialog, starts a
  `ClosingWorker`, and blocks on a local `QEventLoop` until the worker
  finishes or a 15-second single-shot `timeout_timer` fires — whichever
  comes first — so a stuck backup can never hang app shutdown indefinitely.

### Idle/auto-lock — `derby/features/shell/idle_filter.py:IdleTimer`

Installed once as an application-wide `QObject` event filter
(`app.installEventFilter(self._idle_timer)` in `derby/app.py:60`), so it
observes `QEvent.MouseMove`, `MouseButtonPress`, `KeyPress`, `Wheel`, and
`TouchBegin` anywhere in the app, not just on one widget. A 1-second
`_check_timer` increments `_elapsed_seconds`; any matching activity event
resets it to 0. Once elapsed seconds reach `timeout_minutes * 60`, the timer
stops itself and emits `idle_timeout`, which `MainWindow` connects to
`_on_lock_requested` (`derby/features/shell/main_window.py:106`) — the same
path as the header's manual lock button. The timeout itself is read from
`settings_repo.get(conn, "auto_lock_minutes", "10")` when `MainWindow` is
built, and the timer is (re)started there.

### Login lockout countdown — `derby/features/auth/login_screen.py:LoginScreen`

`_lock_timer` only runs while a PIN lockout is active. `_show_lock_message`
starts it if not already active; `_refresh_lock_state` (called every second,
and also on `showEvent`) asks `lockout.get_lock_remaining(conn)` and stops
itself once the lockout has expired, re-enabling the login button.

### Dashboard polling — `derby/features/dashboard/`

- `DailyStatsScreen._timer` (30 s) exists purely as a periodic
  `self.reload()` safety net/freshness guarantee, independent of the
  `events.bus` signal described below.
- `OpenOrdersPanel` runs two separate timers: a 5-second `_refresh_timer`
  that fully reloads the open-orders list, and a 1-second `_tick_timer`
  that only updates the already-built cards' live elapsed-time labels
  (`_OpenOrderCardWidget`), so the expensive reload doesn't have to run
  every second just to keep clocks ticking.

### PlayStation live clocks — `derby/features/playstation/playstation_screen.py:PlaystationScreen`

One shared 1-second `_timer` drives every device card's elapsed-time label.
Per the module's own docstring, it is only started while at least one
session is actually running, and stopped otherwise — a deliberate
performance choice for the "weak PC" the cafe actually runs on.

### Provisional PlayStation price in the cart — `derby/features/pos/cart_panel.py:CartPanel`

`_provisional_timer` (1 s) is started in `reload()`/order-state refresh
whenever the current order has a running PS session (so the cashier sees
the live, not-yet-billed charge tick up) and stopped as soon as there is no
running session (`cart_panel.py:144-154`).

### Deferred first-paint work — `singleShot(0, ...)`

`derby/features/menu/products_table.py` and
`derby/features/pos/product_grid.py` both use `QTimer.singleShot(0, fn)`
right after populating a table/grid, to push thumbnail loading /
visibility-reveal work to the next iteration of the Qt event loop rather
than doing it synchronously during construction.

## The central "data changed" event bus

`derby/core/events.py` defines a single module-level singleton, `bus`
(`_DataEventBus`), with one signal, `changed`, and one method, `notify()`.

- **Who emits it indirectly**: feature services call `bus.notify()` once a
  write has actually committed — e.g. an order being paid or voided, a
  PlayStation session starting/stopping, a stock movement, a drawer entry,
  or an expense being recorded (per the module docstring).
- **Debouncing**: `notify()` just (re)starts a 200 ms single-shot `_timer`;
  the `changed` signal itself only fires when that timer actually elapses.
  This means a single user action that calls `notify()` several times in a
  row (the docstring's example: `pay()` touching orders, stock, and the
  drawer) collapses into one `changed` emission, so a listening screen's
  `reload()` runs once rather than three times.
- **Who listens**: screens connect to `bus.changed` and either refresh
  immediately if currently visible, or mark themselves dirty and refresh on
  their next `showEvent` — this pattern is implemented by
  `derby/core/utils/screen_refresh.py`'s `RefreshOnChangeMixin` (used by,
  among others, `PlaystationScreen`).
- **Why it exists**: it lets, for example, a payment made on the POS screen
  immediately update the Tables screen, the PlayStation screen, and the
  Dashboard's "open orders" tiles, without each feature needing to know
  about every other feature directly.
- **Belt-and-suspenders reload**: `MainWindow._on_navigate`
  (`derby/features/shell/main_window.py:189-215`) also calls `widget.reload()`
  on every screen switch if the widget defines a `reload()` method, as a
  cheap safety net on top of the bus for anything it might have missed.

## Other cross-screen signals worth knowing

| Signal | Emitter | Listener(s) | Why |
|---|---|---|---|
| `MainWindow.lock_requested` | Header's lock button, or `IdleTimer.idle_timeout` | `AppController._on_lock_requested` | Tears down the main window and shows the auth stack again. |
| `TablesScreen.order_opened` / `table_selected` / `takeaway_requested`; `PlaystationScreen.order_opened`; `DailyStatsScreen.order_opened` / `takeaway_requested` / `navigate_requested` | Tables/PlayStation/Dashboard screens | `MainWindow._on_order_opened_from_tables` etc. | Lets any of these three entry points hand an order off to the POS screen and switch the sidebar to it, with identical behavior regardless of origin. |
| `CartPanel.changed` / `pay_allowed_changed` | `CartPanel`, after any cart mutation | the POS screen's top bar ("دفع" button state) | Keeps the pay button's enabled state in sync with cart contents without polling. |
| `ClosingWorker.finished_ok` / `finished_error` | `ClosingWorker` (a `QThread`) | `AppController._on_closing_done`, and the exit-backup `QEventLoop` | Carries a closing/backup operation's result back to the UI thread; the worker runs on its own `sqlite3` connection off the UI thread. |

## Unconfirmed

- The full list of call sites that invoke `events.bus.notify()` was not
  individually enumerated (would require reading every `*_service.py`); the
  module's own docstring names orders/stock/drawer/PlayStation/expenses as
  examples.
- `derby/core/utils/screen_refresh.py` (`RefreshOnChangeMixin`) was referenced
  but not read in full in this pass; its exact dirty/refresh mechanics are
  taken from `derby/features/shell/main_window.py`'s comment about it.
