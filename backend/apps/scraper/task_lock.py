"""Kept so older imports keep working: the single-instance lock now lives in `apps.core.task_locks` (a decorator;
use `acquire` and `release` there to hold a lock by hand)."""
from apps.core.task_locks import single_instance  # noqa: F401
