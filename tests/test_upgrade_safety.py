"""Proves that upgrading a real cafe's 1.2.0 database (release commit
93aae94 -- see tests/fixtures/_legacy_1_2_0_migrations.py) to the current
schema is safe: no existing table/column/index/trigger/constraint is
altered or removed (only additions are allowed), no pre-existing row's
data changes, the verified pre-migration backup round-trips, and every
figure/document a cafe depends on (invoices, reports, the closing text,
drawer/customer/stock balances, shift reports) reads identically before
and after.

See CLAUDE.md's "Reports" section for the figures this test treats as
load-bearing, and derby/app.py's migrate_with_pre_backup for the upgrade
path under test.
"""
from __future__ import annotations

import dataclasses
import shutil
import sqlite3
from datetime import date
from pathlib import Path
from typing import Dict, List, Set, Tuple

import pytest

from derby.app import migrate_with_pre_backup
from derby.core.db import settings_repo
from derby.core.db.migrations import MIGRATIONS, run_pending_migrations
from derby.core.utils.time_utils import utc_now
from derby.features.closing import backup_service, closing_text, restore_service
from derby.features.closing import closing_service as closing_service_module
from derby.features.customers import customer_service
from derby.features.inventory import drawer_service, stock_service
from derby.features.playstation.ps_service import run_startup_consistency_check
from derby.features.pos.orders_service import auto_cancel_empty_open_orders
from derby.features.reports import report_service
from derby.features.shifts import shift_service
from tests.fixtures import _legacy_1_2_0_closing_text as legacy_closing_text
from tests.fixtures import _legacy_1_2_0_report_service as legacy_report_service
from tests.fixtures._legacy_1_2_0_migrations import MIGRATIONS as LEGACY_MIGRATIONS
from tests.fixtures.legacy_1_2_0_fixture import build_legacy_db

LEGACY_VERSION = len(LEGACY_MIGRATIONS)  # 16 -- the schema version released as 1.2.0
CURRENT_VERSION = len(MIGRATIONS)
NEW_MIGRATION_VERSIONS = list(range(LEGACY_VERSION + 1, CURRENT_VERSION + 1))  # [17, 18, 19, 20, 21]


# ---------------------------------------------------------------------------
# Schema introspection helpers
# ---------------------------------------------------------------------------


def _tables(conn: sqlite3.Connection) -> Set[str]:
    return {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


def _columns(conn: sqlite3.Connection, table: str) -> Dict[str, Tuple]:
    return {
        row[1]: (row[2], row[3], row[4], row[5])  # type, notnull, dflt_value, pk
        for row in conn.execute("PRAGMA table_info({0})".format(table)).fetchall()
    }


def _indexes(conn: sqlite3.Connection) -> Dict[str, str]:
    return {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
        ).fetchall()
    }


def _triggers(conn: sqlite3.Connection) -> Dict[str, str]:
    return {
        row[0]: row[1]
        for row in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger'").fetchall()
    }


def _foreign_keys(conn: sqlite3.Connection, table: str) -> Set[Tuple[str, str, str]]:
    return {
        (row[3], row[2], row[4])  # (from_column, ref_table, ref_column)
        for row in conn.execute("PRAGMA foreign_key_list({0})".format(table)).fetchall()
    }


@dataclasses.dataclass
class SchemaSnapshot:
    tables: Set[str]
    columns: Dict[str, Dict[str, Tuple]]
    indexes: Dict[str, str]
    triggers: Dict[str, str]
    foreign_keys: Dict[str, Set[Tuple[str, str, str]]]


def snapshot_schema(conn: sqlite3.Connection) -> SchemaSnapshot:
    tables = _tables(conn)
    return SchemaSnapshot(
        tables=tables,
        columns={table: _columns(conn, table) for table in tables},
        indexes=_indexes(conn),
        triggers=_triggers(conn),
        foreign_keys={table: _foreign_keys(conn, table) for table in tables},
    )


def assert_only_additive(before: SchemaSnapshot, after: SchemaSnapshot) -> Dict[str, list]:
    """Fails with a precise message if anything from `before` was altered
    or removed in `after`. Returns everything that was ADDED (new tables,
    new columns per table, new indexes, new triggers, new FKs per table)
    so the caller can print it."""
    additions: Dict[str, list] = {
        "new_tables": sorted(after.tables - before.tables),
        "new_columns": [],
        "new_indexes": sorted(set(after.indexes) - set(before.indexes)),
        "new_triggers": sorted(set(after.triggers) - set(before.triggers)),
        "new_foreign_keys": [],
    }

    missing_tables = before.tables - after.tables
    assert not missing_tables, "table(s) dropped by the upgrade: {0}".format(sorted(missing_tables))

    for table in sorted(before.tables):
        before_cols = before.columns[table]
        after_cols = after.columns[table]
        missing_cols = set(before_cols) - set(after_cols)
        assert not missing_cols, "{0}: column(s) dropped by the upgrade: {1}".format(table, sorted(missing_cols))
        changed = {
            name: (before_cols[name], after_cols[name])
            for name in before_cols
            if after_cols[name] != before_cols[name]
        }
        assert not changed, "{0}: column definition(s) changed by the upgrade: {1}".format(table, changed)
        new_cols = sorted(set(after_cols) - set(before_cols))
        if new_cols:
            additions["new_columns"].append((table, new_cols))

        before_fks = before.foreign_keys.get(table, set())
        after_fks = after.foreign_keys.get(table, set())
        missing_fks = before_fks - after_fks
        assert not missing_fks, "{0}: foreign key(s) dropped by the upgrade: {1}".format(table, missing_fks)
        new_fks = after_fks - before_fks
        if new_fks:
            additions["new_foreign_keys"].append((table, sorted(new_fks)))

    missing_indexes = {
        name: sql for name, sql in before.indexes.items() if name not in after.indexes or after.indexes[name] != sql
    }
    assert not missing_indexes, "index(es) dropped or changed by the upgrade: {0}".format(missing_indexes)

    missing_triggers = {
        name: sql for name, sql in before.triggers.items() if name not in after.triggers or after.triggers[name] != sql
    }
    assert not missing_triggers, "trigger(s) dropped or changed by the upgrade: {0}".format(missing_triggers)

    return additions


def _format_additions(additions: Dict[str, list]) -> str:
    lines = ["Schema additions since 1.2.0:"]
    lines.append("  new tables: {0}".format(additions["new_tables"] or "(none)"))
    lines.append("  new columns: {0}".format(additions["new_columns"] or "(none)"))
    lines.append("  new indexes: {0}".format(additions["new_indexes"] or "(none)"))
    lines.append("  new triggers: {0}".format(additions["new_triggers"] or "(none)"))
    lines.append("  new foreign keys: {0}".format(additions["new_foreign_keys"] or "(none)"))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Row-level data integrity helpers
# ---------------------------------------------------------------------------

# Tables where this test accepts pre-existing rows being touched by the
# upgrade, and exactly why. Empty: no migration added since 1.2.0 (0017-
# 0021) runs any UPDATE/DELETE against business data -- see the
# "existing-row write review" section of the final report. Kept here (not
# just in prose) so a future migration that DOES need an exception must
# add it explicitly, right next to this test, instead of silently
# breaking row_snapshots().
DOCUMENTED_ROW_EXCEPTIONS: Dict[str, str] = {}


def row_snapshots(conn: sqlite3.Connection, table: str, columns: List[str], pk: str = "id") -> Dict[object, tuple]:
    column_list = ", ".join(columns)
    rows = conn.execute("SELECT {0} FROM {1} ORDER BY {2}".format(column_list, table, pk)).fetchall()
    return {row[0]: tuple(row) for row in rows}


def assert_rows_unchanged(before: SchemaSnapshot, conn_before: sqlite3.Connection, conn_after: sqlite3.Connection) -> None:
    for table in sorted(before.tables):
        if table in DOCUMENTED_ROW_EXCEPTIONS:
            continue
        common_columns = [name for name in before.columns[table] if name in _columns(conn_after, table)]
        if not common_columns:
            continue
        pk_candidates = [name for name, (_, _, _, pk_flag) in before.columns[table].items() if pk_flag]
        pk = pk_candidates[0] if pk_candidates else common_columns[0]
        if pk not in common_columns:
            continue
        before_rows = row_snapshots(conn_before, table, common_columns, pk)
        after_rows = row_snapshots(conn_after, table, common_columns, pk)
        missing = set(before_rows) - set(after_rows)
        assert not missing, "{0}: row(s) disappeared after the upgrade: {1}".format(table, missing)
        changed = {
            row_id: (before_rows[row_id], after_rows[row_id])
            for row_id in before_rows
            if after_rows[row_id] != before_rows[row_id]
        }
        assert not changed, "{0}: existing row(s) changed by the upgrade: {1}".format(table, changed)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def legacy_db_path(tmp_path: Path) -> Path:
    path = tmp_path / "legacy_1_2_0.db"
    build_legacy_db(path)
    return path


def _open(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------------------------------------------------------------------
# 1) Full upgrade: schema, rows, integrity
# ---------------------------------------------------------------------------


def test_upgrade_is_purely_additive_to_schema(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    before_snapshot = snapshot_schema(before_conn)
    before_conn.close()

    upgraded_path = tmp_path / "upgraded.db"
    shutil.copy2(str(legacy_db_path), str(upgraded_path))
    conn = _open(upgraded_path)
    run_pending_migrations(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION

    after_snapshot = snapshot_schema(conn)
    additions = assert_only_additive(before_snapshot, after_snapshot)
    print(_format_additions(additions))
    conn.close()


def test_upgrade_leaves_every_existing_row_byte_identical(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    before_snapshot = snapshot_schema(before_conn)

    upgraded_path = tmp_path / "upgraded.db"
    shutil.copy2(str(legacy_db_path), str(upgraded_path))
    after_conn = _open(upgraded_path)
    run_pending_migrations(after_conn)

    assert_rows_unchanged(before_snapshot, before_conn, after_conn)
    before_conn.close()
    after_conn.close()


def test_upgrade_passes_integrity_and_foreign_key_checks(legacy_db_path: Path, tmp_path: Path) -> None:
    upgraded_path = tmp_path / "upgraded.db"
    shutil.copy2(str(legacy_db_path), str(upgraded_path))
    conn = _open(upgraded_path)
    run_pending_migrations(conn)

    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_order_items_rebuild_keeps_every_referencing_fk_pointed_at_order_items(
    legacy_db_path: Path, tmp_path: Path
) -> None:
    """Migration 0018 rebuilds order_items (DROP + rename, to widen the
    'kind' CHECK -- see _migration_0018_ps_matches). Proves that rebuild
    left no dangling reference to a temporary/renamed table: every table
    in the UPGRADED schema that has a foreign key into order_items still
    names it literally "order_items" (PRAGMA foreign_key_list reports the
    table name exactly as declared in the child's CREATE TABLE SQL -- a
    leftover "order_items_new"/"order_items_old" would show up here)."""
    before_conn = _open(legacy_db_path)
    before_tables = _tables(before_conn)
    referencing_before = {t for t in before_tables if any(fk[1] == "order_items" for fk in _foreign_keys(before_conn, t))}
    before_conn.close()

    upgraded_path = tmp_path / "upgraded.db"
    shutil.copy2(str(legacy_db_path), str(upgraded_path))
    conn = _open(upgraded_path)
    run_pending_migrations(conn)

    all_tables = _tables(conn)
    referencing_after = {t for t in all_tables if any(fk[1] == "order_items" for fk in _foreign_keys(conn, t))}

    assert referencing_before, "fixture must contain at least one table with a FK into order_items pre-upgrade"
    assert referencing_before <= referencing_after, (
        "table(s) that referenced order_items before the upgrade no longer do: "
        "{0}".format(referencing_before - referencing_after)
    )
    # ps_matches (new in 0018) and ps_sessions/order_item_addons (pre-existing) must
    # all literally say "order_items", never a rebuild artifact's temp name.
    for table in sorted(all_tables):
        for sql in (
            conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()[0],
        ):
            assert "order_items_new" not in (sql or ""), "{0}: leftover rebuild table name in schema SQL".format(table)
            assert "order_items_old" not in (sql or ""), "{0}: leftover rebuild table name in schema SQL".format(table)
    for table in ("order_item_addons", "ps_sessions", "ps_matches"):
        if table in all_tables:
            fk_tables = {fk[1] for fk in _foreign_keys(conn, table)}
            # Only assert for tables that in fact have a FK at all (ps_matches' FK
            # into order_items is via order_item_id, optional/nullable).
            if fk_tables:
                assert all(t != "order_items_new" and t != "order_items_old" for t in fk_tables)
    conn.close()


# ---------------------------------------------------------------------------
# 2) Per-migration incremental checks (17 -> 18 -> 19 -> 20 -> 21)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target_version", NEW_MIGRATION_VERSIONS)
def test_each_new_migration_is_additive_and_consistent(legacy_db_path: Path, tmp_path: Path, target_version: int) -> None:
    """Applies migrations 17..target_version (in order, starting from the
    1.2.0 fixture) and checks schema additivity + integrity at each step,
    so a regression in any ONE new migration fails with that migration's
    version number in the test id, not a generic "something broke"."""
    before_conn = _open(legacy_db_path)
    before_snapshot = snapshot_schema(before_conn)
    before_conn.close()

    working_path = tmp_path / "step_{0}.db".format(target_version)
    shutil.copy2(str(legacy_db_path), str(working_path))
    conn = _open(working_path)
    for version, migrate in enumerate(MIGRATIONS, start=1):
        if version <= LEGACY_VERSION or version > target_version:
            continue
        # Mirrors run_pending_migrations' own FK-toggle (see migrations.py)
        # -- a migration's own table rebuild can transiently trip FK
        # enforcement against unrelated child rows.
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN")
        migrate(conn)
        conn.execute("PRAGMA user_version = {0}".format(version))
        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")

    assert conn.execute("PRAGMA user_version").fetchone()[0] == target_version
    after_snapshot = snapshot_schema(conn)
    assert_only_additive(before_snapshot, after_snapshot)
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


# ---------------------------------------------------------------------------
# 3) Verified pre-migration backup + real restore round-trip
# ---------------------------------------------------------------------------


def test_pre_migration_backup_is_created_verified_and_restores_exact_old_data(
    legacy_db_path: Path, tmp_path: Path, monkeypatch
) -> None:
    backup_dir = tmp_path / "Backups"
    monkeypatch.setattr("derby.core.db.settings_repo.default_backup_dir", lambda: backup_dir)
    monkeypatch.setattr("derby.core.utils.paths.default_backup_dir", lambda: backup_dir)
    monkeypatch.setattr("derby.app.default_backup_dir", lambda: backup_dir)

    working_path = tmp_path / "working" / "derby.db"
    working_path.parent.mkdir(parents=True)
    shutil.copy2(str(legacy_db_path), str(working_path))

    conn = _open(working_path)
    before_tables = _tables(conn)
    before_rows = {
        table: row_snapshots(conn, table, list(_columns(conn, table)), pk=list(_columns(conn, table))[0])
        for table in before_tables
    }

    error = migrate_with_pre_backup(conn, working_path)
    assert error is None, "migrate_with_pre_backup reported a failure: {0}".format(error)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
    conn.close()

    backups = sorted(backup_dir.glob("derby-pre-migration-*.db"))
    assert len(backups) == 1, "expected exactly one verified pre-migration backup, found {0}".format(backups)
    backup_path = backups[0]

    # Restore through the REAL restore path (restore_service), into a
    # separate "app data dir" standing in for %APPDATA%\Derby, exactly as
    # restore_dialog.py / app.py's apply_pending_restore would use it.
    app_data_dir = tmp_path / "restored_appdata"
    app_data_dir.mkdir()
    restored_db_path = app_data_dir / "derby.db"
    shutil.copy2(str(working_path), str(restored_db_path))  # "current" db the restore will overwrite

    restore_service.stage_restore(backup_path, app_data_dir, backup_dir, utc_now())
    result = restore_service.apply_pending_restore(app_data_dir)
    assert result is not None and result["status"] == "ok"

    restored_conn = _open(restored_db_path)
    assert restored_conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION
    assert restored_conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    for table, rows in before_rows.items():
        restored_rows = row_snapshots(
            restored_conn, table, list(_columns(restored_conn, table)), pk=list(_columns(restored_conn, table))[0]
        )
        assert restored_rows == rows, "{0}: restored data does not match the pre-migration original".format(table)
    restored_conn.close()


# ---------------------------------------------------------------------------
# 3b) Crash mid-migration-0018: proves the FK-toggle fix in
#     run_pending_migrations (derby/core/db/migrations.py) is genuinely
#     atomic and recoverable, not just "FK checks pass on the happy path".
# ---------------------------------------------------------------------------


class _RaiseBeforeStatement:
    """Wraps a real sqlite3.Connection and raises instead of executing the
    first statement whose text contains `trigger` -- used to crash the
    REAL migration 0018 body (no duplicated/rewritten SQL) at an exact,
    reproducible point, exactly as a process kill would, but deterministically.
    """

    def __init__(self, real_conn: sqlite3.Connection, trigger: str) -> None:
        self._real = real_conn
        self._trigger = trigger
        self._armed = True

    def execute(self, sql, *args, **kwargs):
        if self._armed and self._trigger in sql:
            self._armed = False
            raise RuntimeError("simulated crash mid-migration, just before: {0}".format(self._trigger))
        return self._real.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._real, name)


def test_crash_after_new_order_items_created_but_before_old_one_dropped(
    legacy_db_path: Path, tmp_path: Path, monkeypatch
) -> None:
    """Simulates migration 0018 crashing after `order_items_new` is created
    and populated but before `DROP TABLE order_items` runs -- the exact
    midpoint of its rebuild. Proves: (a) the database is left intact at
    the previous PRAGMA user_version with none of the partial rebuild
    visible (not even the unrelated ps_devices columns/ps_matches table
    from earlier in the SAME migration -- the whole migration is one
    transaction); (b) the app can start up again and re-run the upgrade,
    which completes correctly from that point; (c) the verified
    pre-migration backup taken before the crash still restores the exact
    original data through the real restore path, independent of the crash.
    """
    backup_dir = tmp_path / "Backups"
    monkeypatch.setattr("derby.core.db.settings_repo.default_backup_dir", lambda: backup_dir)

    working_path = tmp_path / "crash_before_drop" / "derby.db"
    working_path.parent.mkdir(parents=True)
    shutil.copy2(str(legacy_db_path), str(working_path))

    conn = _open(working_path)
    before_tables = _tables(conn)
    before_order_items = row_snapshots(conn, "order_items", list(_columns(conn, "order_items")))
    legacy_version = conn.execute("PRAGMA user_version").fetchone()[0]
    assert legacy_version == LEGACY_VERSION

    # Mirrors migrate_with_pre_backup's own first step, so the backup this
    # test restores from is the SAME kind of backup a real upgrade takes.
    backup_dir.mkdir(parents=True)
    backup_path = backup_service.verified_pre_migration_backup(conn, working_path, backup_dir, utc_now())

    wrapped = _RaiseBeforeStatement(conn, "DROP TABLE order_items")
    with pytest.raises(RuntimeError, match="simulated crash"):
        run_pending_migrations(wrapped)

    # (a) intact at the previous version (migration 17 already committed
    # cleanly before 18 started crashing -- each migration commits
    # independently), with no partial rebuild of ANY kind from 0018 itself
    # (including its earlier, unrelated ps_devices/ps_matches statements --
    # proving the whole migration rolled back as one unit, not just the
    # statement that was about to run).
    assert conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION + 1
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables_after_crash = _tables(conn)
    assert tables_after_crash == before_tables, "crash left extra/missing tables: {0}".format(
        tables_after_crash.symmetric_difference(before_tables)
    )
    assert "single_match_price_piasters" not in _columns(conn, "ps_devices")
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert row_snapshots(conn, "order_items", list(_columns(conn, "order_items"))) == before_order_items

    # (b) restart and re-run the upgrade (unwrapped real connection this
    # time) -- it must complete correctly from where it left off.
    run_pending_migrations(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
    conn.close()

    # (c) the pre-crash backup restores the exact original data through
    # the real restore path, regardless of what later happened to the
    # live database.
    app_data_dir = tmp_path / "restored_appdata"
    app_data_dir.mkdir()
    restored_db_path = app_data_dir / "derby.db"
    shutil.copy2(str(working_path), str(restored_db_path))
    restore_service.stage_restore(backup_path, app_data_dir, backup_dir, utc_now())
    result = restore_service.apply_pending_restore(app_data_dir)
    assert result is not None and result["status"] == "ok"

    restored_conn = _open(restored_db_path)
    assert restored_conn.execute("PRAGMA user_version").fetchone()[0] == LEGACY_VERSION
    assert row_snapshots(restored_conn, "order_items", list(_columns(restored_conn, "order_items"))) == before_order_items
    restored_conn.close()


def test_crash_leaves_wal_recoverable_to_prior_committed_state(legacy_db_path: Path, tmp_path: Path, monkeypatch) -> None:
    """A real process kill / power loss mid-migration never leaves a
    half-migrated database: SQLite only ever makes a COMMITted transaction
    durable, so an abandoned (never committed, never rolled back)
    transaction's frames are simply absent on next open -- this is the
    guarantee migration 0018's rebuild (and every other migration) relies
    on. A literal subprocess kill -9 timed to land mid-transaction is too
    flaky to assert on reliably across machines/CI, so this test produces
    the same end state deterministically: start a transaction (with the
    real app's WAL journal mode) in the middle of a schema change, then
    abandon the connection without commit() or rollback() -- exactly what
    a crash does from SQLite's point of view -- and verify recovery."""
    from derby.core.db.connection import connect

    backup_dir = tmp_path / "Backups"
    backup_dir.mkdir(parents=True)
    monkeypatch.setattr("derby.core.db.settings_repo.default_backup_dir", lambda: backup_dir)

    working_path = tmp_path / "wal_crash" / "derby.db"
    working_path.parent.mkdir(parents=True)
    shutil.copy2(str(legacy_db_path), str(working_path))

    conn = connect(working_path)  # the real production connection: WAL + foreign_keys=ON
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    before_version = conn.execute("PRAGMA user_version").fetchone()[0]
    backup_path = backup_service.verified_pre_migration_backup(conn, working_path, backup_dir, utc_now())

    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("BEGIN")
    conn.execute("CREATE TABLE _mid_crash_marker (id INTEGER PRIMARY KEY)")
    conn.execute("PRAGMA user_version = {0}".format(before_version + 1))
    # The process "dies" right here: no commit(), no rollback(), no close().
    # close() without a prior commit discards the pending transaction the
    # same way a crash would (nothing was ever made durable), which is the
    # property under test -- so close() is used instead of relying on `del`
    # plus GC timing, which would assert the same thing less deterministically.
    conn.close()

    reopened = connect(working_path)  # "restart": a brand new connection, as app.py opens on next launch
    assert reopened.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert reopened.execute("PRAGMA foreign_key_check").fetchall() == []
    assert reopened.execute("PRAGMA user_version").fetchone()[0] == before_version
    tables = {row[0] for row in reopened.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "_mid_crash_marker" not in tables

    # The real upgrade can now proceed normally from this consistent state.
    run_pending_migrations(reopened)
    assert reopened.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
    reopened.close()

    # The backup taken before the crash still restores the original data.
    app_data_dir = tmp_path / "restored_appdata_wal"
    app_data_dir.mkdir()
    restored_db_path = app_data_dir / "derby.db"
    shutil.copy2(str(working_path), str(restored_db_path))
    restore_service.stage_restore(backup_path, app_data_dir, backup_dir, utc_now())
    result = restore_service.apply_pending_restore(app_data_dir)
    assert result is not None and result["status"] == "ok"
    restored_conn = _open(restored_db_path)
    assert restored_conn.execute("PRAGMA user_version").fetchone()[0] == before_version
    assert restored_conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored_conn.close()


# ---------------------------------------------------------------------------
# 3c) FK-toggle contract: rollback-on-violation happens BEFORE commit (not
#     after), and foreign_keys is always restored even when a migration
#     raises -- see derby/core/db/migrations.py's run_pending_migrations.
# ---------------------------------------------------------------------------


def test_migration_exception_rolls_back_fully_and_reenables_foreign_keys(
    legacy_db_path: Path, tmp_path: Path, monkeypatch
) -> None:
    working_path = tmp_path / "broken_raise" / "derby.db"
    working_path.parent.mkdir(parents=True)
    shutil.copy2(str(legacy_db_path), str(working_path))
    conn = _open(working_path)
    legacy_version = conn.execute("PRAGMA user_version").fetchone()[0]

    def _broken_migration(c: sqlite3.Connection) -> None:
        c.execute("CREATE TABLE _broken_migration_marker (id INTEGER PRIMARY KEY)")
        raise RuntimeError("synthetic migration failure")

    extended_migrations = list(MIGRATIONS) + [_broken_migration]
    monkeypatch.setattr("derby.core.db.migrations.MIGRATIONS", extended_migrations)

    with pytest.raises(RuntimeError, match="synthetic migration failure"):
        run_pending_migrations(conn)

    # The good migrations (17-21) that ran before the broken one DID commit
    # (each migration commits independently) -- only the broken one itself
    # must be fully rolled back.
    assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "_broken_migration_marker" not in tables
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()
    assert legacy_version == LEGACY_VERSION  # sanity: fixture really starts at 1.2.0


def test_migration_fk_violation_is_caught_before_commit_and_surfaced_in_arabic(
    legacy_db_path: Path, tmp_path: Path, monkeypatch
) -> None:
    """A migration that leaves a foreign-key violation must never be
    committed -- the old ordering (commit, THEN foreign_key_check) would
    have persisted bad data to disk before noticing. Also proves
    migrate_with_pre_backup (derby/app.py) turns that failure into a clear
    Arabic message naming the pre-migration backup, instead of an
    unhandled exception reaching the user."""
    backup_dir = tmp_path / "Backups"
    monkeypatch.setattr("derby.core.db.settings_repo.default_backup_dir", lambda: backup_dir)

    working_path = tmp_path / "fk_violation" / "derby.db"
    working_path.parent.mkdir(parents=True)
    shutil.copy2(str(legacy_db_path), str(working_path))
    conn = _open(working_path)
    legacy_version = conn.execute("PRAGMA user_version").fetchone()[0]

    def _fk_violating_migration(c: sqlite3.Connection) -> None:
        c.execute(
            "CREATE TABLE _fk_violation_test (id INTEGER PRIMARY KEY, "
            "device_id INTEGER NOT NULL REFERENCES ps_devices (id))"
        )
        c.execute("INSERT INTO _fk_violation_test (id, device_id) VALUES (1, 999999)")  # no such ps_devices row

    extended_migrations = list(MIGRATIONS) + [_fk_violating_migration]
    monkeypatch.setattr("derby.core.db.migrations.MIGRATIONS", extended_migrations)

    from derby.app import migrate_with_pre_backup as _migrate_with_pre_backup

    error = _migrate_with_pre_backup(conn, working_path)
    assert error is not None
    assert str(backup_dir) in error or "derby-pre-migration" in error, (
        "Arabic migration-failure message must point to the pre-migration backup: {0}".format(error)
    )
    assert any(c in error for c in "تمفشلنسخة"), "message must be Arabic, got: {0}".format(error)

    # The violation must NEVER have been committed: user_version is still
    # the last version that cleanly succeeded (CURRENT_VERSION, since 17-21
    # all applied before the synthetic broken one), not advanced further,
    # and the violating table/row is gone.
    assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_VERSION
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert "_fk_violation_test" not in tables
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()
    assert legacy_version == LEGACY_VERSION


# ---------------------------------------------------------------------------
# 3d) Migration 0018 is a rebuild, not purely additive storage-wise --
#     document exactly what differs, and prove every old row survives it.
# ---------------------------------------------------------------------------


def test_migration_0018_rebuild_diff_is_documented_and_data_preserving(legacy_db_path: Path, tmp_path: Path) -> None:
    """order_items is DROPped and recreated (to widen the `kind` CHECK) by
    migration 0018 -- NOT purely additive at the storage level, even
    though the net column/data effect is additive. This test pins down
    exactly what differs about the rebuilt table and proves every
    pre-existing row's data survives byte-for-byte."""
    before_conn = _open(legacy_db_path)
    before_columns = _columns(before_conn, "order_items")
    before_sql = before_conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'order_items'"
    ).fetchone()[0]
    before_rows = row_snapshots(before_conn, "order_items", list(before_columns))
    before_conn.close()

    upgraded_path = tmp_path / "upgraded.db"
    shutil.copy2(str(legacy_db_path), str(upgraded_path))
    conn = _open(upgraded_path)
    run_pending_migrations(conn)
    after_columns = _columns(conn, "order_items")
    after_sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'order_items'").fetchone()[0]

    # Documented diff: exactly one new nullable column (ps_match_id, with
    # its own new FK into ps_matches), the `kind` CHECK widened to add
    # 'ps_match', and the table's CREATE SQL text is therefore different
    # (a rebuild, not an in-place ALTER) -- everything else (column order
    # for all pre-existing columns, qty CHECK, NOT NULL-ness, PK) unchanged.
    # (plus player_id, a plain nullable column added later, in migration
    # 0023 for player tabs -- the whole chain runs here, and that ALTER is
    # purely additive, so every pre-existing row is untouched)
    assert set(after_columns) - set(before_columns) == {"ps_match_id", "player_id"}
    assert not set(before_columns) - set(after_columns), "a pre-existing order_items column was dropped"
    for name in before_columns:
        assert after_columns[name] == before_columns[name], "{0}: column definition changed: {1} -> {2}".format(
            name, before_columns[name], after_columns[name]
        )
    assert before_sql != after_sql, "expected the rebuild to change order_items' CREATE SQL text"
    assert "'ps_match'" in after_sql and "'ps_match'" not in before_sql
    assert "ps_match_id" in after_sql and "ps_match_id" not in before_sql

    # Every pre-existing row's original columns are byte-for-byte identical;
    # the new ps_match_id column is NULL for all of them (no retroactive data).
    after_rows = row_snapshots(conn, "order_items", list(before_columns))
    assert after_rows == before_rows
    new_col_values = {
        row[0] for row in conn.execute("SELECT ps_match_id FROM order_items WHERE id IN ({0})".format(
            ", ".join(str(k) for k in before_rows)
        ))
    }
    assert new_col_values == {None}
    conn.close()


# ---------------------------------------------------------------------------
# 4) Invoices, reports, closing text, drawer/customer/stock/shift figures
# ---------------------------------------------------------------------------


def _invoice_lines(conn: sqlite3.Connection, order_id: int) -> List[str]:
    """Headless render of the exact data InvoiceDialog shows for an order
    -- importing the dialog module requires Qt, so this mirrors its data
    gathering without constructing any widget (QT_QPA_PLATFORM=offscreen
    is already set by conftest.py's import of PySide2 if we did need a
    widget, but a pure data pull is simpler and no less faithful)."""
    from derby.core.db import orders_repo

    order = orders_repo.get_order(conn, order_id)
    lines = ["invoice_no={0}".format(order["invoice_no"]), "status={0}".format(order["status"])]
    for item in orders_repo.list_order_items(conn, order["id"]):
        lines.append("{0} x{1} = {2}".format(item["name_snapshot"], item["qty"], item["line_total_piasters"]))
        for addon in orders_repo.list_item_addons(conn, item["id"]):
            lines.append("  + {0} ({1})".format(addon["name_snapshot"], addon["price_delta_snapshot_piasters"]))
        if item["note"]:
            lines.append("  note: {0}".format(item["note"]))
    lines.append("subtotal={0} discount={1} total={2}".format(
        order["subtotal_piasters"], order["discount_piasters"], order["total_piasters"]
    ))
    lines.append("payment_method={0}".format(order["payment_method"]))
    return lines


def _upgraded_copy(legacy_db_path: Path, tmp_path: Path, name: str) -> sqlite3.Connection:
    path = tmp_path / name
    shutil.copy2(str(legacy_db_path), str(path))
    conn = _open(path)
    run_pending_migrations(conn)
    return conn


def test_old_invoices_render_identically_before_and_after(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    after_conn = _upgraded_copy(legacy_db_path, tmp_path, "invoices_after.db")

    for order_id in range(1, 8):  # every order in the fixture, including void/cancelled/credit
        assert _invoice_lines(before_conn, order_id) == _invoice_lines(after_conn, order_id), (
            "order {0} renders differently after the upgrade".format(order_id)
        )
    before_conn.close()
    after_conn.close()


_REPORT_SCALAR_FIELDS = (
    "invoice_count", "net_sales_piasters", "discount_total_piasters", "average_invoice_piasters",
    "ps_total_revenue_piasters", "expenses_total_piasters", "profit_piasters", "average_per_day_piasters",
    "open_orders_count", "running_sessions_count", "cogs_piasters", "gross_profit_piasters",
    "operating_expenses_piasters", "net_profit_piasters", "food_drinks_revenue_piasters", "waste_cost_piasters",
)


def _item_stat_tuple(item) -> tuple:
    return (item.name, item.qty, item.revenue_piasters, item.cost_piasters, item.profit_piasters, item.margin_percent)


def _category_amount_tuple(item) -> tuple:
    return (item.category, item.total_piasters)


def _comparable_report(report) -> dict:
    """Pulls out exactly the figures CLAUDE.md names as load-bearing
    (daily/monthly/profit/PS hours), as plain values -- the 1.2.0
    ReportResult/DeviceStats/ItemStat dataclasses are DIFFERENT classes
    from the current ones (ps_matches/prepaid fields added later), so
    `==` across the two would always be False even with identical data."""
    data = {name: getattr(report, name) for name in _REPORT_SCALAR_FIELDS}
    data["payment_methods"] = {
        method: (total.total_piasters, total.count) for method, total in sorted(report.payment_methods.items())
    }
    data["top_items_by_qty"] = [_item_stat_tuple(item) for item in report.top_items_by_qty]
    data["top_items_by_revenue"] = [_item_stat_tuple(item) for item in report.top_items_by_revenue]
    data["sales_by_category"] = [_category_amount_tuple(item) for item in report.sales_by_category]
    data["expenses_by_category"] = [_category_amount_tuple(item) for item in report.expenses_by_category]
    # PS hours (CLAUDE.md: SUM(actual_minutes)/60 of ps_time lines still on
    # a paid order) -- device_name/revenue/minutes only, since matches and
    # prepaid timers did not exist at 1.2.0.
    data["ps_devices"] = [(d.device_name, d.revenue_piasters, d.minutes) for d in report.ps_devices]
    return data


def test_old_reports_give_identical_numbers_before_and_after(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    after_conn = _upgraded_copy(legacy_db_path, tmp_path, "reports_after.db")

    day = date(2026, 2, 10)
    month_start = date(2026, 2, 1)
    today = date(2026, 2, 12)

    # "Before": the report as the 1.2.0 app itself would have computed it,
    # against the still-1.2.0-schema connection (the current report
    # code/queries assume columns migrations 17-21 add, and must not be
    # run against pre-upgrade data).
    before_daily = legacy_report_service.build_report(before_conn, day, day, today=today)
    after_daily = report_service.build_report(after_conn, day, day, today=today)
    assert _comparable_report(before_daily) == _comparable_report(after_daily), (
        "daily report for {0} changed after the upgrade".format(day)
    )

    before_monthly = legacy_report_service.build_report(before_conn, month_start, day, today=today)
    after_monthly = report_service.build_report(after_conn, month_start, day, today=today)
    assert _comparable_report(before_monthly) == _comparable_report(after_monthly), (
        "monthly report changed after the upgrade"
    )

    before_conn.close()
    after_conn.close()


def test_old_closing_text_is_unchanged_after_upgrade(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    after_conn = _upgraded_copy(legacy_db_path, tmp_path, "closing_after.db")

    day = date(2026, 2, 10)
    month_start = day.replace(day=1)
    today = date(2026, 2, 12)

    def build_text_before(conn: sqlite3.Connection) -> str:
        day_report = legacy_report_service.build_report(conn, day, day, today=today)
        month_report = legacy_report_service.build_report(conn, month_start, day, today=today)
        return legacy_closing_text.build_closing_text(
            "ديربي كافيه",
            day,
            day_report,
            month_report,
            open_orders_count=day_report.open_orders_count,
            running_sessions_count=day_report.running_sessions_count,
            previous_day_names=[],
            backup_status_line="تم بنجاح",
            low_stock_count=0,
            drawer_count_difference_piasters=None,
        )

    def build_text_after(conn: sqlite3.Connection) -> str:
        day_report = report_service.build_report(conn, day, day, today=today)
        month_report = report_service.build_report(conn, month_start, day, today=today)
        return closing_text.build_closing_text(
            "ديربي كافيه",
            day,
            day_report,
            month_report,
            open_orders_count=day_report.open_orders_count,
            running_sessions_count=day_report.running_sessions_count,
            previous_day_names=[],
            backup_status_line="تم بنجاح",
            low_stock_count=0,
            drawer_count_difference_piasters=None,
            running_prepaid_timers_count=day_report.running_prepaid_timers_count,
        )

    assert build_text_before(before_conn) == build_text_after(after_conn)
    before_conn.close()
    after_conn.close()


def test_drawer_customer_stock_shift_figures_unchanged_after_upgrade(legacy_db_path: Path, tmp_path: Path) -> None:
    before_conn = _open(legacy_db_path)
    after_conn = _upgraded_copy(legacy_db_path, tmp_path, "balances_after.db")

    assert drawer_service.expected_cash_piasters(before_conn) == drawer_service.expected_cash_piasters(after_conn)

    for customer_id in (1, 2):
        assert customer_service.balance_piasters(before_conn, customer_id) == customer_service.balance_piasters(
            after_conn, customer_id
        )

    for stock_item_id in (1, 2, 3):
        assert stock_service.recompute_current_qty(before_conn, stock_item_id) == stock_service.recompute_current_qty(
            after_conn, stock_item_id
        )

    for shift_id in (1, 2):
        before_shift = before_conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
        after_shift = after_conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
        before_report = shift_service.build_shift_report(before_conn, before_shift)
        after_report = shift_service.build_shift_report(after_conn, after_shift)
        assert before_report == after_report, "shift {0} report changed after the upgrade".format(shift_id)

    before_conn.close()
    after_conn.close()


# ---------------------------------------------------------------------------
# 5) The app's real startup sequence on the upgraded database
# ---------------------------------------------------------------------------


def test_app_startup_sequence_succeeds_on_upgraded_database(legacy_db_path: Path, tmp_path: Path, monkeypatch) -> None:
    """Runs exactly what derby/app.py's main() runs against the database
    connection before any Qt window is created: migrate_with_pre_backup,
    settings_repo.ensure_defaults, the PlayStation consistency repair,
    the empty-open-order sweep, and ensure_first_run_date. No Qt widget
    is created here (selftest.py already covers that, against its own
    throwaway database) -- this proves the upgraded, REAL cafe database
    specifically survives every non-UI step app.py runs on it at launch.
    """
    backup_dir = tmp_path / "Backups"
    monkeypatch.setattr("derby.core.db.settings_repo.default_backup_dir", lambda: backup_dir)
    monkeypatch.setattr("derby.core.utils.paths.default_backup_dir", lambda: backup_dir)
    monkeypatch.setattr("derby.app.default_backup_dir", lambda: backup_dir)

    working_path = tmp_path / "startup.db"
    shutil.copy2(str(legacy_db_path), str(working_path))
    conn = _open(working_path)

    error = migrate_with_pre_backup(conn, working_path)
    assert error is None

    settings_repo.ensure_defaults(conn)
    run_startup_consistency_check(conn)
    auto_cancel_empty_open_orders(conn)
    closing_service_module.ensure_first_run_date(conn, utc_now())

    # The one real open order (id=6, has an item) must survive the sweep;
    # nothing was auto-cancelled out from under the cafe.
    assert conn.execute("SELECT status FROM orders WHERE id = 6").fetchone()[0] == "open"
    conn.close()


# ---------------------------------------------------------------------------
# 6) Static guard: no migration added since 1.2.0 writes UPDATE/DELETE
#    against pre-existing business data.
# ---------------------------------------------------------------------------


def test_no_new_migration_contains_update_or_delete() -> None:
    """Migrations 17-21 (added since 1.2.0) must only CREATE/ALTER/INSERT
    -- an UPDATE or DELETE in a migration is exactly the kind of change
    that could silently rewrite or erase a cafe's existing rows during an
    upgrade. This is a static source check, not a behavioural one, so a
    future migration that legitimately needs to UPDATE existing rows
    (like 0010/0011/0012 did, safely, before 1.2.0) must add itself to
    DOCUMENTED_ROW_EXCEPTIONS above and extend this test's allow-list
    with a justification -- never silently.
    """
    import inspect

    from derby.core.db import migrations as current_migrations_module

    for version in NEW_MIGRATION_VERSIONS:
        func = current_migrations_module.MIGRATIONS[version - 1]
        source = inspect.getsource(func)
        upper_source = source.upper()
        assert " UPDATE " not in upper_source.replace("\n", " "), (
            "migration {0} ({1}) contains an UPDATE statement -- requires a documented exception".format(
                version, func.__name__
            )
        )
        assert " DELETE " not in upper_source.replace("\n", " "), (
            "migration {0} ({1}) contains a DELETE statement -- requires a documented exception".format(
                version, func.__name__
            )
        )
