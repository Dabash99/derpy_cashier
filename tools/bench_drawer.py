"""Dev-time benchmark for the الخزنة (cash drawer) screen.

Builds a throwaway database holding several months of generated cafe
data (paid orders, their cash drawer entries, expenses, counts), then
times how long DrawerScreen takes to construct and to reload, and prints
the slowest functions from cProfile. Never touches the real %APPDATA%
database -- everything lives in a temp folder.

Usage:  .venv\\Scripts\\python.exe tools\\bench_drawer.py [--months 6] [--per-day 60]
"""
from __future__ import annotations

import argparse
import cProfile
import io
import os
import pstats
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from derby.core.db import users_repo  # noqa: E402
from derby.core.db.connection import connect  # noqa: E402
from derby.core.db.migrations import run_pending_migrations  # noqa: E402
from derby.core.utils.time_utils import to_utc_iso, utc_now  # noqa: E402


def build_database(db_path: Path, months: int, per_day: int):
    conn = connect(db_path)
    run_pending_migrations(conn)
    owner_id = users_repo.create_user(conn, "owner", users_repo.ROLE_OWNER, "1234")
    cashier_id = users_repo.create_user(conn, "cashier", users_repo.ROLE_CASHIER, "5678")
    start = utc_now() - timedelta(days=30 * months)
    conn.execute(
        "INSERT INTO drawer_entries (entry_type, amount_delta_piasters, user_id, is_historical, created_at_utc) "
        "VALUES ('opening', 50000, ?, 0, ?)",
        (owner_id, to_utc_iso(start)),
    )
    entry_rows = []
    order_rows = []
    invoice_no = 1
    for day in range(30 * months):
        day_start = start + timedelta(days=day, hours=1)
        business_date = (start + timedelta(days=day)).strftime("%Y-%m-%d")
        for n in range(per_day):
            when = to_utc_iso(day_start + timedelta(minutes=n * 7))
            amount = 2000 + (n % 9) * 500
            order_rows.append((invoice_no, "paid", when, owner_id, when, cashier_id, business_date, amount, amount, "cash"))
            entry_rows.append(("sale_cash", amount, "order", invoice_no, cashier_id, 0, when))
            invoice_no += 1
        if day % 7 == 0:
            when = to_utc_iso(day_start + timedelta(hours=12))
            entry_rows.append(("withdrawal", -10000, None, None, owner_id, 0, when))
    conn.executemany(
        "INSERT INTO orders (invoice_no, status, opened_at_utc, opened_by, paid_at_utc, paid_by, business_date, "
        "subtotal_piasters, total_piasters, payment_method) VALUES (?,?,?,?,?,?,?,?,?,?)",
        order_rows,
    )
    conn.executemany(
        "INSERT INTO drawer_entries (entry_type, amount_delta_piasters, ref_type, ref_id, user_id, is_historical, created_at_utc, note) "
        "VALUES (?,?,?,?,?,?,?,'bench')",
        entry_rows,
    )
    for day in range(0, 30 * months, 3):
        when = to_utc_iso(start + timedelta(days=day, hours=20))
        conn.execute(
            "INSERT INTO drawer_counts (expected_piasters, counted_piasters, difference_piasters, user_id, created_at_utc) "
            "VALUES (100000, 100000, 0, ?, ?)",
            (cashier_id, when),
        )
    conn.commit()
    return conn, owner_id


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--months", type=int, default=6)
    parser.add_argument("--per-day", type=int, default=60)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()

    from PySide2.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    with tempfile.TemporaryDirectory() as folder:
        os.environ["DERBY_DATA_DIR"] = folder
        t0 = time.perf_counter()
        conn, owner_id = build_database(Path(folder) / "bench.db", args.months, args.per_day)
        n_entries = conn.execute("SELECT COUNT(*) FROM drawer_entries").fetchone()[0]
        print("generated {0} drawer entries in {1:.1f}s".format(n_entries, time.perf_counter() - t0))
        owner = users_repo.get_user(conn, owner_id)

        from derby.features.inventory.drawer_screen import DrawerScreen

        profiler = cProfile.Profile() if args.profile else None
        if profiler:
            profiler.enable()
        t1 = time.perf_counter()
        screen = DrawerScreen(conn, owner)
        build_seconds = time.perf_counter() - t1
        screen.show()
        app.processEvents()
        shown_seconds = time.perf_counter() - t1
        if profiler:
            profiler.disable()
        print("DrawerScreen build:        {0:.3f}s".format(build_seconds))
        print("DrawerScreen build + show: {0:.3f}s".format(shown_seconds))

        # Wait for any background loader the screen starts, if present.
        wait = getattr(screen, "wait_for_load", None)
        t2 = time.perf_counter()
        if wait is not None:
            wait()
        app.processEvents()
        print("until data on screen:      {0:.3f}s".format(shown_seconds + time.perf_counter() - t2))

        t3 = time.perf_counter()
        screen.reload()
        if wait is not None:
            wait()
        app.processEvents()
        print("second reload:             {0:.3f}s".format(time.perf_counter() - t3))

        if profiler:
            out = io.StringIO()
            pstats.Stats(profiler, stream=out).sort_stats("cumulative").print_stats(14)
            print(out.getvalue())
        conn.close()


if __name__ == "__main__":
    main()
