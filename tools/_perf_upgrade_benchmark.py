"""Dev-time only: measures how long/how much memory the 1.2.0-to-current
migration chain takes on a cafe-years-scale database (30,000 orders,
~100,000 order_items, matching order_item_addons/ps_sessions). Not part
of the regular test suite -- run it directly:

    .venv\\Scripts\\python.exe tools\\_perf_upgrade_benchmark.py

Prints wall-clock time and peak memory for the default PRAGMA
synchronous setting, then again with synchronous=FULL explicitly set.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sqlite3
import sys
import time
import tracemalloc
from pathlib import Path


def _peak_working_set_bytes() -> int:
    """Windows-only (the shipped target OS -- see CLAUDE.md): the
    process's peak working-set size, via psapi.dll. resource.getrusage
    does not exist on Windows and psutil is not in this venv, so this is
    the actual peak-RSS number for the report; tracemalloc below only
    tracks Python-level allocations, which the migration SQL mostly
    bypasses (the work happens inside the sqlite3 C extension)."""
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        ctypes.c_ulong,
    ]
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    ok = ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
    return counters.PeakWorkingSetSize if ok else -1

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from derby.core.db.migrations import run_pending_migrations  # noqa: E402
from tests.fixtures._perf_stress_fixture import build_stress_db  # noqa: E402


def _run_once(db_path: Path, synchronous: str) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous={0}".format(synchronous))

    tracemalloc.start()
    start = time.perf_counter()
    run_pending_migrations(conn)
    elapsed = time.perf_counter() - start
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    conn.execute("PRAGMA foreign_keys")
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    order_items_count = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
    orders_count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    conn.close()

    peak_working_set = _peak_working_set_bytes()
    print(
        "synchronous={0}: {1:.2f}s, peak process working set {2:.1f} MB, "
        "peak Python-tracked allocation {3:.2f} MB ({4} orders, {5} order_items)".format(
            synchronous,
            elapsed,
            peak_working_set / (1024 * 1024) if peak_working_set >= 0 else float("nan"),
            peak / (1024 * 1024),
            orders_count,
            order_items_count,
        )
    )


def main() -> int:
    work_dir = Path(os.environ.get("TEMP", ".")) / "derby_perf_benchmark"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)

    base_path = work_dir / "base.db"
    print("Building stress fixture (30,000 orders, ~100,000+ order_items)...")
    build_start = time.perf_counter()
    build_stress_db(base_path, order_count=30000, items_per_order=4)
    print("Fixture built in {0:.2f}s".format(time.perf_counter() - build_start))

    for synchronous in ("NORMAL", "FULL"):
        run_path = work_dir / "run_{0}.db".format(synchronous)
        shutil.copy2(str(base_path), str(run_path))
        _run_once(run_path, synchronous)

    shutil.rmtree(work_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
