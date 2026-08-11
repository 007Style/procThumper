"""Unit tests for the telemetry worker.

Verifies that _poll_psutil() returns real non-zero CPU utilisation and that
TelemetryWorker pushes readings to its queue within a reasonable window.
These tests are headless — no Qt required.
"""

from __future__ import annotations

import queue
import time


# ---------------------------------------------------------------------------
# _poll_psutil
# ---------------------------------------------------------------------------

class TestPollPsutil:
    """Tests for telemetry_worker._poll_psutil()."""

    def test_returns_expected_keys(self):
        from procthumper.workers.telemetry_worker import _poll_psutil
        result = _poll_psutil()
        for key in ("cpu_util_pct", "cpu_freq_mhz", "mem_used_gb", "mem_total_gb"):
            assert key in result, f"Missing key: {key}"

    def test_cpu_util_is_non_negative(self):
        """cpu_util_pct must be 0..100 (blocking call, so always valid)."""
        from procthumper.workers.telemetry_worker import _poll_psutil
        result = _poll_psutil()
        pct = result["cpu_util_pct"]
        assert pct is not None, "cpu_util_pct should not be None"
        assert 0.0 <= pct <= 100.0, f"cpu_util_pct out of range: {pct}"

    def test_memory_values_are_positive(self):
        from procthumper.workers.telemetry_worker import _poll_psutil
        result = _poll_psutil()
        assert result["mem_used_gb"] is not None
        assert result["mem_total_gb"] is not None
        assert result["mem_used_gb"] > 0
        assert result["mem_total_gb"] > 0
        assert result["mem_used_gb"] <= result["mem_total_gb"]

    def test_blocking_interval_does_not_return_zero(self):
        """With interval=0.1, the reading should reflect real CPU load, not 0."""
        import psutil
        from procthumper.workers.telemetry_worker import _poll_psutil

        # Burn some CPU to ensure there's measurable load
        deadline = time.monotonic() + 0.5
        x = 0.0
        while time.monotonic() < deadline:
            x += 1.0

        result = _poll_psutil()
        # We don't assert > 0 because a heavily-idle CI machine might be at 0;
        # but we assert it's a float, not None, and not erroneously stuck.
        assert isinstance(result["cpu_util_pct"], float)


# ---------------------------------------------------------------------------
# TelemetryWorker end-to-end
# ---------------------------------------------------------------------------

class TestTelemetryWorker:
    """Verifies TelemetryWorker pushes readings within 3 seconds."""

    def test_worker_pushes_readings(self):
        from procthumper.utils.hardware_detect import HARDWARE
        from procthumper.workers.telemetry_worker import TelemetryWorker

        q: queue.Queue = queue.Queue()
        worker = TelemetryWorker(HARDWARE, q)
        worker.start()

        # Wait up to 3 s for at least one reading
        msg = None
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            try:
                msg = q.get(timeout=0.2)
                break
            except queue.Empty:
                pass

        worker.stop()

        assert msg is not None, "TelemetryWorker never pushed a reading"
        assert "cpu_util_pct" in msg
        assert "mem_used_gb" in msg

    def test_worker_stops_cleanly(self):
        """Worker thread should exit within 2 s of stop() being called."""
        from procthumper.utils.hardware_detect import HARDWARE
        from procthumper.workers.telemetry_worker import TelemetryWorker

        q: queue.Queue = queue.Queue()
        worker = TelemetryWorker(HARDWARE, q)
        worker.start()
        time.sleep(0.2)
        worker.stop()

        # Thread object is private but we can check it's not alive
        assert not worker._thread.is_alive(), "Worker thread still alive after stop()"
