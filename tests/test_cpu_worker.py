"""Unit tests for the CPU stress worker and the ops/sec auto-scaler.

These tests are fully headless — no Qt or GPU required.
"""

from __future__ import annotations

import math
import multiprocessing
import queue as stdlib_queue
import time

import pytest


# ---------------------------------------------------------------------------
# _scale_ops / _OPS_SCALES
# ---------------------------------------------------------------------------

class TestOpsScaler:
    """Tests for cpu_panel._scale_ops()."""

    @pytest.fixture(autouse=True)
    def _import(self):
        from procthumper.ui.cpu_panel import _scale_ops, _OPS_SCALES
        self._scale_ops = _scale_ops
        self._OPS_SCALES = _OPS_SCALES

    def test_zero(self):
        val, unit = self._scale_ops(0.0)
        assert val == 0.0
        assert unit == "OPS"

    def test_sub_kilo(self):
        val, unit = self._scale_ops(999.9)
        assert unit == "OPS"
        assert math.isclose(val, 999.9)

    def test_kops_boundary(self):
        val, unit = self._scale_ops(1_000.0)
        assert unit == "KOPS"
        assert math.isclose(val, 1.0)

    def test_mops(self):
        val, unit = self._scale_ops(15_000_000.0)   # the original bug value
        assert unit == "MOPS"
        assert math.isclose(val, 15.0)

    def test_gops(self):
        val, unit = self._scale_ops(1_500_000_000.0)
        assert unit == "GOPS"
        assert math.isclose(val, 1.5)

    def test_tops(self):
        val, unit = self._scale_ops(3_200_000_000_000.0)
        assert unit == "TOPS"
        assert math.isclose(val, 3.2)

    def test_scales_table_is_descending(self):
        """Each tier must be strictly larger than the next."""
        divisors = [d for d, _ in self._OPS_SCALES]
        for i in range(len(divisors) - 1):
            assert divisors[i] > divisors[i + 1], (
                f"_OPS_SCALES not descending at index {i}"
            )

    def test_labels_are_unique(self):
        labels = [lbl for _, lbl in self._OPS_SCALES]
        assert len(labels) == len(set(labels))


# ---------------------------------------------------------------------------
# cpu_worker.run — process execution
# ---------------------------------------------------------------------------

class TestCpuWorkerRun:
    """Verifies the worker process reports real metrics."""

    def test_worker_reports_ops(self):
        """Worker should push at least one metric within 2 seconds."""
        ctx = multiprocessing.get_context("spawn")
        q = ctx.Queue()
        stop = ctx.Event()

        from procthumper.workers import cpu_worker

        p = ctx.Process(target=cpu_worker.run, args=(0, q, stop), daemon=True)
        p.start()

        # Wait up to 2 s for the first metric
        deadline = time.monotonic() + 2.0
        msg = None
        while time.monotonic() < deadline:
            try:
                msg = q.get(timeout=0.1)
                break
            except Exception:
                pass

        stop.set()
        p.join(timeout=3.0)
        if p.is_alive():
            p.kill()

        assert msg is not None, "Worker never pushed a metric"
        assert "id" in msg
        assert "ops" in msg
        assert msg["id"] == 0
        assert msg["ops"] > 0, "Reported ops/sec should be positive"

    def test_worker_respects_stop_event(self):
        """Worker should exit promptly when stop_event is set."""
        ctx = multiprocessing.get_context("spawn")
        q = ctx.Queue()
        stop = ctx.Event()

        from procthumper.workers import cpu_worker

        p = ctx.Process(target=cpu_worker.run, args=(0, q, stop), daemon=True)
        p.start()
        time.sleep(0.3)   # let it get going
        stop.set()
        p.join(timeout=3.0)

        assert not p.is_alive(), "Worker process did not exit after stop_event was set"
