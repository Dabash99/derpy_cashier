"""Pure matches-timer math -- no DB, no Qt, no clock of its own.

Everything is derived from the stored start time, never from an in-memory
tick counter, so the count stays right after an app restart, a PC sleep
or a laggy UI: matches due = 1 + floor(elapsed / interval). Match #1 is
due at the very start (the moment the cashier taps ماتش).
"""
from __future__ import annotations

from datetime import datetime, timedelta


def due_auto_matches(started_at: datetime, interval_minutes: int, now: datetime) -> int:
    interval_seconds = max(1, interval_minutes) * 60
    elapsed = max(0, int((now - started_at).total_seconds()))
    return 1 + elapsed // interval_seconds


def scheduled_time(started_at: datetime, interval_minutes: int, index: int) -> datetime:
    """When the `index`-th (0-based) automatic match fell due."""
    return started_at + timedelta(minutes=interval_minutes * index)


def seconds_to_next_match(started_at: datetime, interval_minutes: int, now: datetime) -> int:
    interval_seconds = max(1, interval_minutes) * 60
    elapsed = max(0, int((now - started_at).total_seconds()))
    return interval_seconds - (elapsed % interval_seconds)


def displayed_match_count(auto_due: int, manual_adjustment: int) -> int:
    """Count shown to the cashier: automatic matches plus the net manual
    corrections (+ adds one, - removes one), never below zero."""
    return max(0, auto_due + manual_adjustment)
