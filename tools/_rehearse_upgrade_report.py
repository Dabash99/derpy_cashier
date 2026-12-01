"""Helper invoked by tools\\rehearse_upgrade.bat: prints the schema diff
and integrity checks for upgrading ONE copied database file, then exits
non-zero if anything looks unsafe. Console output is English (dev tool),
per CLAUDE.md -- the app's own UI stays Arabic-only.

Usage: python tools/_rehearse_upgrade_report.py <path-to-copied-derby.db>
"""
from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from derby.core.db.migrations import MIGRATIONS, run_pending_migrations  # noqa: E402


def _tables(conn: sqlite3.Connection):
    return {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


def _columns(conn: sqlite3.Connection, table: str):
    return {row[1] for row in conn.execute("PRAGMA table_info({0})".format(table)).fetchall()}


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python tools/_rehearse_upgrade_report.py <path-to-copied-derby.db>")
        return 1

    db_path = Path(sys.argv[1])
    if not db_path.exists():
        print("ERROR: database not found: {0}".format(db_path))
        return 1

    before_conn = sqlite3.connect(str(db_path))
    before_version = before_conn.execute("PRAGMA user_version").fetchone()[0]
    before_tables = _tables(before_conn)
    before_columns = {table: _columns(before_conn, table) for table in before_tables}
    before_conn.close()

    print("Current schema version in this database: {0}".format(before_version))
    print("Target schema version (this source tree): {0}".format(len(MIGRATIONS)))

    if before_version == len(MIGRATIONS):
        print("Database is already at the current schema version -- nothing to migrate.")
        work_path = db_path
    else:
        with tempfile.TemporaryDirectory(prefix="derby_rehearse_") as tmp_dir:
            work_path = Path(tmp_dir) / "upgrade_check.db"
            shutil.copy2(str(db_path), str(work_path))
            conn = sqlite3.connect(str(work_path))
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                run_pending_migrations(conn)
            except Exception as exc:  # noqa: BLE001 -- report it, don't crash the rehearsal
                print("MIGRATION FAILED: {0}: {1}".format(type(exc).__name__, exc))
                conn.close()
                return 1
            conn.close()
            return _report(before_tables, before_columns, work_path, db_path)

    return _report(before_tables, before_columns, work_path, db_path)


def _report(before_tables, before_columns, after_path: Path, original_path: Path) -> int:
    conn = sqlite3.connect(str(after_path))
    after_tables = _tables(conn)

    new_tables = sorted(after_tables - before_tables)
    print("\nNew tables added by this upgrade: {0}".format(new_tables or "(none)"))

    missing_tables = sorted(before_tables - after_tables)
    if missing_tables:
        print("!! TABLES DROPPED (this should never happen): {0}".format(missing_tables))

    print("New/changed columns per existing table:")
    any_column_issue = False
    for table in sorted(before_tables & after_tables):
        after_cols = _columns(conn, table)
        before_cols = before_columns[table]
        missing_cols = before_cols - after_cols
        new_cols = sorted(after_cols - before_cols)
        if missing_cols:
            any_column_issue = True
            print("  !! {0}: column(s) DROPPED: {1}".format(table, sorted(missing_cols)))
        if new_cols:
            print("  {0}: + {1}".format(table, new_cols))

    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    print("\nPRAGMA integrity_check: {0}".format(integrity))
    print("PRAGMA foreign_key_check: {0}".format("ok" if not fk_violations else fk_violations))

    row_counts_before = None
    counts_after = {table: conn.execute("SELECT COUNT(*) FROM {0}".format(table)).fetchone()[0] for table in before_tables}
    orig_conn = sqlite3.connect("file:{0}?mode=ro".format(Path(original_path).resolve().as_posix()), uri=True)
    counts_before = {table: orig_conn.execute("SELECT COUNT(*) FROM {0}".format(table)).fetchone()[0] for table in before_tables}
    orig_conn.close()
    row_counts_before = counts_before
    dropped_rows = {
        table: (row_counts_before[table], counts_after[table])
        for table in before_tables
        if counts_after[table] < row_counts_before[table]
    }
    if dropped_rows:
        any_column_issue = True
        print("!! ROW COUNTS DECREASED (this should never happen): {0}".format(dropped_rows))
    else:
        print("Row counts: unchanged or grown for every pre-existing table -- OK.")

    conn.close()

    ok = integrity == "ok" and not fk_violations and not missing_tables and not any_column_issue
    print("\nRESULT: {0}".format("SAFE" if ok else "NOT SAFE -- see issues above"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
