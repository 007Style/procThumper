"""Shared queue / pipe helpers for procThumper workers.

Provides thin wrappers that abstract over ``multiprocessing.Queue``
(used for CPU workers, which run in separate *processes*) and
``queue.Queue`` (used for GPU / AI / telemetry workers, which run in
*threads* within the main process).

Usage
-----
    from procthumper.utils.metrics_queue import make_mp_queue, make_thread_queue
"""

from __future__ import annotations

import multiprocessing
import queue
from typing import Any


def make_mp_queue(maxsize: int = 0) -> multiprocessing.Queue:  # type: ignore[type-arg]
    """Return a new ``multiprocessing.Queue`` for cross-process communication.

    Parameters
    ----------
    maxsize:
        Maximum number of items in the queue (0 = unlimited).
    """
    return multiprocessing.Queue(maxsize=maxsize)


def make_thread_queue(maxsize: int = 0) -> queue.Queue[Any]:
    """Return a new ``queue.Queue`` for intra-process thread communication.

    Parameters
    ----------
    maxsize:
        Maximum number of items in the queue (0 = unlimited).
    """
    return queue.Queue(maxsize=maxsize)


def drain_queue(q: "queue.Queue[Any] | multiprocessing.Queue") -> list[Any]:  # type: ignore[type-arg]
    """Drain *q* without blocking and return all available items as a list."""
    items: list[Any] = []
    while True:
        try:
            items.append(q.get_nowait())
        except Exception:  # noqa: BLE001  (Queue.Empty or multiprocessing equivalent)
            break
    return items
