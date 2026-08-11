"""CPU stress worker — runs inside a ``multiprocessing.Process``.

Each worker process runs a tight loop mixing floating-point, integer, and
branch-heavy workloads to saturate a single logical core.  It reports
metrics back to the UI via a shared ``multiprocessing.Queue`` at ~4 Hz.
"""

from __future__ import annotations

import math
import time

# Iterations per workload block
BLOCK_SIZE = 5000
# Seconds between metric pushes (~4 Hz)
REPORT_INTERVAL = 0.25


def run(worker_id: int, metrics_queue, stop_event) -> None:
    """Entry point for a CPU stress worker process.

    Parameters
    ----------
    worker_id:
        Zero-based index identifying this worker in the pool.
    metrics_queue:
        Shared ``multiprocessing.Queue`` used to push metric dicts back to
        the UI.
    stop_event:
        ``multiprocessing.Event`` — set by the main process to signal exit.
    """
    ops_count = 0
    last_report = time.monotonic()
    phase = 0  # cycles through 0 (FP), 1 (integer), 2 (branch)

    # Seed with worker_id so each worker follows a different pseudo-random path
    rng_state = worker_id * 1337 + 42

    while not stop_event.is_set():
        if phase == 0:
            # --- FP workload: trig + sqrt ---
            for _ in range(BLOCK_SIZE):
                rng_state = (
                    rng_state * 6364136223846793005 + 1442695040888963407
                ) & 0xFFFFFFFFFFFFFFFF
                x = (rng_state & 0xFFFFFF) / 0xFFFFFF
                _r = math.sin(x) * math.cos(x) + math.sqrt(abs(x) + 1e-9)
                ops_count += 3

        elif phase == 1:
            # --- Integer workload: XOR + shift + multiply ---
            for _ in range(BLOCK_SIZE):
                rng_state = (
                    rng_state * 6364136223846793005 + 1442695040888963407
                ) & 0xFFFFFFFFFFFFFFFF
                a = rng_state & 0xFFFF
                b = (rng_state >> 16) & 0xFFFF
                _r = ((a ^ b) * (a >> 3)) & 0xFFFFFFFF
                ops_count += 4

        else:
            # --- Branch workload: defeats branch predictors ---
            for _ in range(BLOCK_SIZE):
                rng_state = (
                    rng_state * 6364136223846793005 + 1442695040888963407
                ) & 0xFFFFFFFFFFFFFFFF
                v = rng_state & 0xFF
                if v < 64:
                    _r = v * 3 + 1
                elif v < 128:
                    _r = v ^ 0x55
                elif v < 192:
                    _r = (v << 2) & 0xFF
                else:
                    _r = v - 17
                ops_count += 2

        phase = (phase + 1) % 3

        now = time.monotonic()
        elapsed = now - last_report
        if elapsed >= REPORT_INTERVAL:
            ops_per_sec = ops_count / elapsed
            try:
                metrics_queue.put_nowait({"id": worker_id, "ops": ops_per_sec})
            except Exception:  # noqa: BLE001
                pass
            ops_count = 0
            last_report = now
