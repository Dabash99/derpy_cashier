"""Runs an export function on a background QThread so a slow CSV/Excel
write never freezes the UI. Shared by the Reports, Expenses, Inventory,
Drawer, and Payroll screens (PDF is NOT run here -- see export_panel.py's
_export_pdf_on_gui_thread -- QTextDocument/QPdfWriter/QFont are Qt GUI
classes PySide2 5.15.2 does not promise are safe off the main thread, so
PDF rendering stays on the GUI thread).

Every export_fn given to this worker must only touch plain in-memory
Python data (lists/dicts/dataclasses already fetched on the UI thread),
never a sqlite3 connection/cursor -- a Python sqlite3 connection object
can only be used on the thread that created it (see ClosingWorker in
derby/features/closing/closing_worker.py for the alternative pattern,
used when a background job genuinely needs its own database access: it
opens its OWN connection inside run()). Each screen's `_build_ui`/
`set_exporters` docstring call this out at the call site.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

from PySide2.QtCore import QThread, Signal

from derby.core.i18n import ar
from derby.core.utils import error_log


class ExportWorker(QThread):
    finished_ok = Signal(str)  # the written file's path
    finished_error = Signal(str)  # a friendly Arabic message to show the owner

    def __init__(self, export_fn: Callable[[], Path], parent=None) -> None:
        super().__init__(parent)
        self._export_fn = export_fn

    def run(self) -> None:
        try:
            result_path = self._export_fn()
        except Exception:  # noqa: BLE001 -- the real detail goes to the log, not the UI
            error_log.log_exception(*sys.exc_info())
            self.finished_error.emit(ar.EXPORT_FAILED)
            return
        self.finished_ok.emit(str(result_path))
