# Derby — Full Application Documentation (English)

This is the index for a complete, code-grounded documentation set covering
everything that happens inside the Derby cafe POS application. Because the
full documentation is long, it is split into one file per topic under
[`docs/overview/en/`](overview/en/). Every file carries its own table of
contents, inline `file_path:function_or_class` code references next to
non-trivial claims, Mermaid diagrams for flows, and an "Unconfirmed" section
for anything the code did not make clear.

The Arabic translation is structurally identical, section-for-section and
file-for-file: see [`docs/APP_OVERVIEW.ar.md`](APP_OVERVIEW.ar.md).

## How the 16 required topics map to files

The task's 16 required topics are covered across 16 files below. **Topic 3
("every screen") and topic 4 ("flow diagrams") are not isolated into their
own file** — each screen and its flows are documented together with the
domain they belong to (e.g. the POS screen and the "new invoice" flow live
in the same file), so related UI and behavior stay next to each other. The
table below says exactly where each required topic actually lives.

| # | Required topic | File(s) |
|---|---|---|
| 1 | Overview, tech stack, folder structure, entry point, launch sequence | [`01-overview-and-architecture.md`](overview/en/01-overview-and-architecture.md) |
| 2 | Users and permissions (PIN login, roles, permissions table) | [`02-users-permissions.md`](overview/en/02-users-permissions.md) |
| 3 | Every screen (purpose, elements, every button, empty/error states) | distributed: [`03`](overview/en/03-screens-pos-menu-tables.md) (POS/Menu/Tables), [`04`](overview/en/04-playstation.md) (PlayStation), [`05`](overview/en/05-inventory-supplies.md) (Inventory/Supplies), [`06`](overview/en/06-drawer-expenses.md) (Drawer/Expenses), [`07`](overview/en/07-employees-shifts-audit.md) (Employees/Shifts/Audit), [`08`](overview/en/08-customers-credit.md) (Customers/Credit), [`09`](overview/en/09-closing-backup-reports.md) (Closing/Reports), [`10`](overview/en/10-settings.md) (Settings) |
| 4 | All flows as Mermaid diagrams | distributed across the same files as topic 3, each diagram next to the screen/feature it belongs to |
| 5 | PlayStation billing (Single/Multi, 30-min minimum, rounding, start/stop/transfer, app-closed-mid-session) | [`04-playstation.md`](overview/en/04-playstation.md) |
| 6 | Inventory and profits (stock deduction, item cost, profit, low-stock alerts) | [`05-inventory-supplies.md`](overview/en/05-inventory-supplies.md) |
| 7 | Cash drawer and expenses (every movement, categories, balance) | [`06-drawer-expenses.md`](overview/en/06-drawer-expenses.md) |
| 8 | Employees, shifts, audit log | [`07-employees-shifts-audit.md`](overview/en/07-employees-shifts-audit.md) |
| 9 | Daily close, backup/restore, reports (formulas), WhatsApp send | [`09-closing-backup-reports.md`](overview/en/09-closing-backup-reports.md) |
| 10 | Settings (every setting, default, effect) | [`10-settings.md`](overview/en/10-settings.md) |
| 11 | Network and updates (the one outbound request) | [`11-network-updates.md`](overview/en/11-network-updates.md) |
| 12 | Database (every table, migrations, screens×tables matrix) | [`12-database.md`](overview/en/12-database.md) |
| 13 | Background work, timers, events | [`13-background-timers.md`](overview/en/13-background-timers.md) |
| 14 | Error handling and edge cases | [`14-error-handling.md`](overview/en/14-error-handling.md) |
| 15 | Build and distribution | [`15-build-distribution.md`](overview/en/15-build-distribution.md) |
| 16 | Review notes (gaps, bugs, dead code, hard-coded values) | [`16-review-notes.md`](overview/en/16-review-notes.md) |

Customers/credit sales (part of required flow topic 4) is covered in its own
file, [`08-customers-credit.md`](overview/en/08-customers-credit.md), since
it is a large enough flow with its own screen and ledger model.

## Reading order

For a first read-through, the files are numbered in a sensible order:
start with [`01`](overview/en/01-overview-and-architecture.md) for the big
picture, [`02`](overview/en/02-users-permissions.md) for who can do what,
then [`03`](overview/en/03-screens-pos-menu-tables.md) through
[`11`](overview/en/11-network-updates.md) for the feature areas, then
[`12`](overview/en/12-database.md) for the data model that underlies all of
them, [`13`](overview/en/13-background-timers.md) and
[`14`](overview/en/14-error-handling.md) for how the app behaves outside the
happy path, [`15`](overview/en/15-build-distribution.md) for how it ships,
and [`16`](overview/en/16-review-notes.md) last, since it references
findings from every other file.

## Scope and method

This documentation was produced by reading the actual source tree in full —
not by inference from file names or from prior documentation (`docs/SPEC.md`,
`docs/APP_OVERVIEW.md`, phase reports, etc., which may be stale). Every
non-trivial claim across the 16 files carries a `file_path:function_or_class`
reference. Where the code was ambiguous, incomplete, or a question could not
be answered from the files read, it is listed under that file's own
"Unconfirmed" heading rather than guessed at.

**Files read**: roughly 180 Python source files across `derby/` and
`tools/`, plus `derby.spec`, `installer/derby.iss`, `release/version.json`,
and the relevant files under `docs/` and `tests/`, read by eight parallel
research passes each scoped to one feature area, plus a ninth pass (this
file, `14-error-handling.md`, and `16-review-notes.md`) tracing
cross-cutting startup/error-handling code directly in `derby/app.py` and
`derby/core/utils/`.

**What could not be fully covered**: each file's own "Unconfirmed" section
lists the specific gaps for that topic (for example: the exact internals of
`derby/core/db/migrations.py`'s transaction behavior on a mid-migration
failure, a handful of settings keys with no UI editor found, and a few
functions confirmed to exist via `grep` but not read in full because they
fell outside a given pass's file list). None of these gaps are presented as
fact anywhere in the documentation — they are flagged as open questions.
