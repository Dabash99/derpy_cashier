# Users & Permissions

## Table of contents

1. [PIN login flow](#pin-login-flow)
2. [Lockout behavior](#lockout-behavior)
3. [Roles](#roles)
4. [Permissions table](#permissions-table)
5. [Screens/actions with no permission check](#screensactions-with-no-permission-check)
6. [First-run / setup flow](#first-run--setup-flow)
7. [Audit coverage for auth actions](#audit-coverage-for-auth-actions)
8. [Unconfirmed](#unconfirmed)

## PIN login flow

Derby has **no usernames**. A PIN alone (4–6 digits) identifies the user:
`users_repo.find_active_user_by_pin` iterates every active user and checks
the PIN against each one's PBKDF2 hash (`derby/core/db/users_repo.py:48`).

```mermaid
sequenceDiagram
    participant UI as LoginScreen
    participant Lock as lockout.py
    participant Repo as users_repo.py
    participant Hash as pin_hash.py
    participant Audit as audit_service.py
    participant Sess as Session

    UI->>Lock: get_lock_remaining(conn)
    alt locked
        Lock-->>UI: remaining > 0
        UI->>UI: show countdown, disable login button
    else not locked
        UI->>Repo: has_any_users(conn)
        alt no users
            Repo-->>UI: False
            UI->>UI: show LOGIN_ERROR_NO_ACTIVE_USERS
        else has users
            UI->>Repo: find_active_user_by_pin(conn, pin)
            Repo->>Hash: verify_pin(pin, salt, hash) per active user
            alt no match
                Repo-->>UI: None
                UI->>Audit: log("login_failed", severity=WARNING)
                UI->>Lock: record_failed_attempt(conn)
                UI->>UI: clear PIN field, show error or lock message
            else match
                Repo-->>UI: user row
                UI->>Lock: reset_failed_attempts(conn)
                UI->>Audit: log("login", user=user)
                UI->>Sess: emit login_succeeded(user)
            end
        end
    end
```

Steps, in code order (`derby/features/auth/login_screen.py`):

1. **Keypad / keyboard input** — `LoginScreen._append_digit` builds up to
   `MAX_PIN_LENGTH = 6` digits in a password-masked `QLineEdit`; a
   `QRegExpValidator` also restricts the field to digits
   (`login_screen.py:62`). Pressing Return or the login button both call
   `_on_login_clicked`.
2. **Lock check first** — `_on_login_clicked` calls
   `lockout.get_lock_remaining(conn)` before touching the PIN at all
   (`login_screen.py:102`). If still locked, it shows the countdown and
   returns without checking the PIN.
3. **Empty-DB guard** — if `users_repo.has_any_users(conn)` is false, it
   shows `LOGIN_ERROR_NO_ACTIVE_USERS` (this path should not normally be
   reachable once setup has run — see [First-run flow](#first-run--setup-flow)).
4. **PIN check** — `users_repo.find_active_user_by_pin(conn, pin)` loops
   `list_users(conn, active_only=True)` and calls
   `pin_hash.verify_pin(pin, user["pin_salt"], user["pin_hash"])`
   (`users_repo.py:48-52`) for each, using `hmac.compare_digest` for a
   constant-time comparison (`derby/core/utils/pin_hash.py:26-28`).
   Hashing is PBKDF2-HMAC-SHA256, 150,000 iterations, 16-byte random salt
   per user (`pin_hash.py:14-15`).
5. **On failure**: `audit_service.log("login_failed", ...)` with
   `SEVERITY_WARNING`, then `lockout.record_failed_attempt(conn)`, PIN
   field cleared, and either the lock message (if the attempt just
   tripped the lock) or `LOGIN_ERROR_WRONG_PIN` is shown.
6. **On success**: `lockout.reset_failed_attempts(conn)`, then
   `audit_service.log("login", user=user, entity_type="user",
   entity_id=user["id"])`, PIN field cleared, and the
   `login_succeeded(user)` Qt signal fires with the full `sqlite3.Row`
   for the shell (`app.py`/`main_window.py`) to build a `Session` from
   (`derby/features/auth/session.py`) and route into the shell.

The PIN itself is never transmitted anywhere — it is hashed in-process and
compared in-process; there is no username field, so the whole app is a
single shared PIN pad that resolves identity from the PIN alone, with no
information disclosed if the PIN is wrong (same generic error regardless
of which part was wrong).

## Lockout behavior

All state lives in the `settings` table (`login_failed_attempts`,
`login_locked_until_utc`), not in memory, so a restart does not reset an
in-progress lockout (`derby/features/auth/lockout.py:1-7`, settings
defaults in `derby/core/db/settings_repo.py:38-39`).

| Constant | Value | Code |
|---|---|---|
| `MAX_FAILED_ATTEMPTS` | 5 | `lockout.py:17` |
| `LOCKOUT_MINUTES` | 5 | `lockout.py:18` |

- `record_failed_attempt` increments `login_failed_attempts`; once it
  reaches 5, it sets `login_locked_until_utc = now + 5 minutes` and logs
  `audit_repo.log(conn, "login_lockout", ...)` directly via `audit_repo`
  (not `audit_service`) — note this bypasses the user-name snapshot that
  `audit_service.log` provides, since there is no successfully-identified
  user at this point (`lockout.py:21-29`).
- `get_lock_remaining` returns `None` once `locked_until` is in the past
  (self-expiring; nothing needs to proactively "unlock") (`lockout.py:37-46`).
- `reset_failed_attempts` clears both keys back to `"0"` / `""` on any
  successful login (`lockout.py:32-34`).
- The login screen polls every second with a `QTimer` while locked
  (`login_screen.py:38-41`, `_refresh_lock_state`) to count down the
  displayed `mm:ss` and re-enable the login button the moment the lock
  expires (`_show_lock_message`, `login_screen.py:130-146`).
- The lockout is **global**, not per-user or per-PIN — any 5 consecutive
  wrong PINs from anyone lock the login screen for everyone for 5 minutes,
  since the counters are app-wide settings rows, not per-user columns.
- A separate, structurally similar but **independent** lockout exists for
  owner-PIN *approval* prompts inside the app (e.g. discount approval,
  go-live cleanup) — see `derby/features/pos/owner_approval.py`
  (`ApprovalLockedOutError` / `WrongApprovalPinError`,
  `derby/features/pos/exceptions.py`). This is a different mechanism from
  login lockout; the go-live cleanup dialog reuses `LOGIN_ERROR_LOCKED`
  just for its string template (`go_live_cleanup_dialog.py:72-73`).

## Roles

Exactly two roles, defined as string constants in
`derby/core/db/users_repo.py:15-16`:

| Role constant | Value | Arabic label |
|---|---|---|
| `ROLE_OWNER` | `"owner"` | `ar.USERS_ROLE_OWNER` |
| `ROLE_CASHIER` | `"cashier"` | `ar.USERS_ROLE_CASHIER` |

There is no roles table — `users.role` is a plain text column checked
against these two constants everywhere. `derby/features/auth/permissions.py`
is the single, deliberately flat module of `role -> bool` functions (no
bitmask/enum cleverness, per its own docstring) that every gate in the app
is supposed to call.

## Permissions table

Built from every `permissions.<fn>` call found via
`grep -rn "permissions\." derby/` (see also
[the no-check section](#screensactions-with-no-permission-check) for
functions defined but never called).

| Capability (`permissions.py` function) | Owner | Cashier | Called from |
|---|---|---|---|
| `can_manage_menu` | ✅ | ❌ | `shell/sidebar.py:24` (nav item only) |
| `use_pos` | ✅ | ✅ | `shell/sidebar.py:25` |
| `view_tables` | ✅ | ✅ | `shell/sidebar.py:26` |
| `manage_tables` | ✅ | ❌ | `tables/tables_screen.py:69` |
| `apply_discount_direct` | ✅ | ❌ | **not called anywhere** (see below) |
| `void_paid_order` | ✅ | ❌ | `pos/sales_log_screen.py:123` |
| `view_sales_today` | ✅ | ✅ | `shell/sidebar.py:27` |
| `view_sales_all_dates` | ✅ | ❌ | `pos/sales_log_screen.py:56` |
| `use_ps` | ✅ | ✅ | `shell/sidebar.py:28` |
| `manage_ps_devices` | ✅ | ❌ | `playstation/playstation_screen.py:283` |
| `can_access_expenses` | ✅ | ❌ | `shell/sidebar.py:35` (nav item only) |
| `manage_expenses` | ✅ | ❌ | **not called anywhere** (same gate as `can_access_expenses` by design, per its own docstring) |
| `can_access_reports` | ✅ | ❌ | `shell/sidebar.py:41` (nav item only) |
| `view_reports` | ✅ | ❌ | `dashboard/daily_stats_screen.py:147`, `shell/main_window.py:82` |
| `export_data` | ✅ | ❌ | **not called anywhere** |
| `can_access_settings` | ✅ | ❌ | `shell/sidebar.py:45` (nav item only) |
| `view_supplies` | ✅ | ✅ | `shell/sidebar.py:40` |
| `view_daily_stats` | ✅ | ✅ | **not called anywhere** (daily stats screen has its own internal `_is_owner` check via `view_reports` instead) |
| `manage_supplies_costs` | ✅ | ❌ | `supplies/supplies_screen.py:196`, `supplies/supplies_service.py:106` |
| `manage_inventory` | ✅ | ❌ | `shell/sidebar.py:33` (nav item only) |
| `view_drawer` | ✅ | ✅ | `shell/sidebar.py:34`, `inventory/drawer_screen.py:58` (as `view_goods_review` — see note) |
| `manage_drawer` | ✅ | ✅ | **not called anywhere** |
| `view_goods_review` | ✅ | ❌ | `inventory/drawer_screen.py:58` |
| `view_profit_report` | ✅ | ❌ | **not called anywhere** (referenced only in a comment, `reports/report_service.py:113`) |
| `view_cost_data` | ✅ | ❌ | **not called anywhere** |
| `view_audit_log` | ✅ | ❌ | `shell/sidebar.py:44` (nav item only) |
| `manage_backups` | ✅ | ❌ | **not called anywhere** |
| `manage_employees` | ✅ | ❌ | `shifts/shifts_employees_screen.py:44` |
| `view_shift_report` | ✅ | ✅ | `shell/sidebar.py:43` |
| `manage_shifts_all` | ✅ | ❌ | `shifts/shifts_employees_screen.py:37` |
| `clock_in_out` | ✅ | ✅ | **not called anywhere** |
| `manage_attendance_corrections` | ✅ | ❌ | `employees/attendance_panel.py:36` |
| `manage_customers` | ✅ | ❌ | **not called anywhere** |
| `sell_on_credit(role, cashiers_may_sell_on_credit)` | ✅ always | conditional | **not called anywhere** — `customers/customer_service.py:130` re-implements the same rule inline (`role == ROLE_CASHIER and settings_repo.get(..., "cashiers_may_sell_on_credit", "1") != "1"`) instead of calling this function |
| `record_customer_payment` | ✅ | ✅ | **not called anywhere** |
| `view_customers` | ✅ | ✅ | `shell/sidebar.py:42` (nav item only) |
| `manage_discount_presets` | ✅ | ❌ | **not called anywhere** |
| `manage_alerts_settings` | ✅ | ❌ | **not called anywhere** |

✅/❌ reflect each function's own `role ==`/`in (...)` logic in
`derby/features/auth/permissions.py`.

## Screens/actions with no permission check

Found by cross-referencing every function defined in `permissions.py`
against the full `grep -rn "permissions\." derby/` result above. A
majority of `permissions.py`'s 38 functions — **25 of 38, confirmed by a
per-function grep** — are **defined but never called**, including (not
exhaustive): `apply_discount_direct`, `export_data`, `manage_expenses`,
`view_daily_stats`, `manage_drawer`, `view_profit_report`,
`view_cost_data`, `manage_backups`, `clock_in_out`, `manage_customers`,
`sell_on_credit`, `record_customer_payment`, `manage_discount_presets`,
`manage_alerts_settings`. For most of these the screen is still
effectively owner-gated because the sidebar never shows the cashier a nav
entry to reach it (e.g. Settings, Customers, Expenses, Reports screens have
**no internal permission check of their own** — they rely entirely on
`shell/sidebar.py`'s `SECTIONS` list hiding the button). This means:

- **Settings screen** (`SettingsScreen`, all of its tabs: General, Users,
  Updates, Closing/Backup, Extras — discount presets + alerts, About,
  Advanced tools) has no `permissions.*` call inside it at all. It is
  reachable only if something routes to it directly, bypassing the
  sidebar — `shell/main_window.py` routes by sidebar key, so in the
  shipped UI this is not exploitable through the UI itself, but it means
  the settings screens are not defensively gated the way, say,
  `tables_screen.py` or `supplies_service.py` are (gated again at the
  service layer, not just the UI).
- **`customers/customer_service.py`** bypasses `permissions.sell_on_credit`
  entirely and duplicates its logic — a maintenance risk if the rule in
  `permissions.py` is ever changed without updating the duplicate, since
  nothing enforces they stay identical.
- **`expenses` screens** have no `permissions.*` call; the whole feature
  is gated purely by the sidebar hiding the nav entry
  (`can_access_expenses`/`manage_expenses`).

## First-run / setup flow

`SetupScreen` (`derby/features/auth/setup_screen.py`) is shown only when
`users` is empty (the empty-DB check lives in whatever routes to it in
`app.py`, using the same `users_repo.has_any_users` the login screen uses).
It collects:

1. **Cafe name** — required, stripped, saved via
   `settings_repo.set_value(conn, "cafe_name", cafe_name)`
   (`setup_screen.py:101`).
2. **Owner name** — required.
3. **PIN + confirm PIN** — validated with
   `pin_hash.is_valid_pin_format(pin)` (4–6 digits,
   `pin_hash.py:31-32`) and must match the confirm field.

On submit, `users_repo.create_user(conn, owner_name, users_repo.ROLE_OWNER,
pin)` creates the **first user, always as `ROLE_OWNER`**
(`setup_screen.py:102`) — there is no way to create the first user as a
cashier. `create_user` generates a fresh salt, PBKDF2-hashes the PIN, and
inserts with `is_active = 1` (`users_repo.py:19-30`). No audit-log entry is
written for this very first user (the setup screen does not call
`audit_service.log`/`audit_repo.log` at all) — see
[Unconfirmed](#unconfirmed).

## Audit coverage for auth actions

Through `derby/core/audit_service.py` (service-layer only; UI widgets must
not call this directly per its own docstring) and the lower-level
`derby/core/db/audit_repo.py` it wraps:

| Action string | Where logged | Severity | Notes |
|---|---|---|---|
| `"login"` | `login_screen.py:125` | INFO (default) | includes `entity_type="user"`, `entity_id=user["id"]` |
| `"login_failed"` | `login_screen.py:114` | WARNING | no entity id (PIN didn't resolve to a user) |
| `"login_lockout"` | `lockout.py:28`, via `audit_repo.log` directly (not `audit_service`) | default (INFO, since `audit_repo.log`'s own default is used) | logged only on the attempt that trips the lock (`attempts >= MAX_FAILED_ATTEMPTS`), with `details="{n} failed attempts"` |
| `"user_created"` | `users_management.py:167` | INFO | `details={"name", "role"}` |
| `"user_renamed"` | `users_management.py:189` | INFO | `details={"before", "after"}` name |
| `"user_pin_changed"` | `users_management.py:213` | WARNING | no `details` (PIN itself never logged) |
| `"user_deactivated"` | `users_management.py:235` | WARNING | blocked (with no log entry) if self or last active owner |
| `"user_reactivated"` | `users_management.py:242` | INFO | |
| `"settings_changed"` | `general_settings_form.py:125` | INFO | only for the 5 keys in `_AUDITED_KEYS`; logs before/after per changed key |
| `"go_live_cleanup"` | `go_live_cleanup_service.py:83`, via `audit_repo.log` directly | default | includes backup path + per-table row counts; this entry itself survives the cleanup since `audit_log` is append-only (Phase 11 DB trigger) |

`audit_service.log` never raises — any `audit_repo.record` failure is
swallowed, the already-staged business transaction is still committed, and
the failure is reported via `audit_repo._report_failure` (see
`audit_service.py:42-61`), so a broken audit write can never block a login
or a settings save.

## Unconfirmed

- The very first owner user created by `SetupScreen` produces **no audit
  log entry** — unconfirmed whether this is intentional (there is no prior
  audit trail to append to anyway) or an oversight relative to
  `"user_created"` being logged for every subsequent user.
- `permissions.py` defines 25 of its 38 functions that are never called
  anywhere in `derby/` (14 of the most notable listed above). Unconfirmed whether these are forward-looking
  stubs for not-yet-wired screens/actions (e.g. `apply_discount_direct`,
  `export_data`, `manage_backups`) or genuinely dead code; several have
  docstrings describing intended call sites (e.g. `apply_discount_direct`
  references `orders_service.apply_discount`) that this audit did not find
  calling them.
- Settings screen and its tabs, Customers screen, and Expenses screens have
  no internal `permissions.*` check — access control for them is sidebar
  visibility only. Unconfirmed whether this is accepted as sufficient
  (nothing in the shipped UI routes to them except via the sidebar) or is
  considered a gap to close with defense-in-depth checks like
  `supplies_service.py`'s.
- Resolved, asymmetrically: `login_lockout` and `go_live_cleanup` are both
  logged via `audit_repo.log` directly rather than `audit_service.log`.
  For `login_lockout` (`lockout.py:28`) this is **justified** — no
  authenticated `user` row exists yet at that point in the login flow.
  For `go_live_cleanup_service.py:83-86` it is **not** — a
  `requesting_user` row *is* already available there, so bypassing
  `audit_service.log` only means this entry (the single most destructive
  action in the app) is missing `user_name`, a non-default `severity`,
  and `summary_ar` that every other audited action gets. See
  `16-review-notes.md`.
