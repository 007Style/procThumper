"""Telemetry worker — runs in a ``threading.Thread``.

Polls system sensors at 1 Hz and pushes a dict of all available readings
to a ``queue.Queue``.  The UI timer drains the queue and updates the
TelemetryBar tiles and sparklines.

Platform coverage
-----------------
- **macOS**: ``powermetrics`` subprocess (requires passwordless sudo) + ``psutil``
- **Windows**: ``psutil`` + optional ``wmi``
- **Linux**: ``psutil`` + ``/sys/class/hwmon`` + optional ``pynvml``

Every sensor import is guarded with try/except — missing libraries or
unsupported platforms never cause a crash.

Dict schema (all values ``float | None`` — None means unavailable)::

    {
        "cpu_temp_c":   float | None,  # CPU package temperature in Celsius
        "cpu_power_w":  float | None,  # CPU package power draw in Watts
        "cpu_util_pct": float | None,  # Overall CPU utilization %
        "cpu_freq_mhz": float | None,  # Current CPU frequency in MHz
        "gpu_temp_c":   float | None,  # GPU temperature in Celsius
        "gpu_power_w":  float | None,  # GPU power draw in Watts
        "gpu_util_pct": float | None,  # GPU utilization %
        "ane_power_w":  float | None,  # Apple Neural Engine power (macOS only)
        "mem_used_gb":  float | None,  # System RAM used in GB
        "mem_total_gb": float | None,  # Total system RAM in GB
    }
"""

from __future__ import annotations

import queue
import sys
import threading
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from procthumper.utils.hardware_detect import HardwareProfile


# ---------------------------------------------------------------------------
# Platform-specific polling helpers
# ---------------------------------------------------------------------------

def _poll_psutil() -> dict[str, Any]:
    """Poll data available via psutil on all platforms."""
    result: dict[str, Any] = {
        "cpu_util_pct": None,
        "cpu_freq_mhz": None,
        "cpu_temp_c": None,
        "gpu_temp_c": None,
        "mem_used_gb": None,
        "mem_total_gb": None,
    }
    try:
        import psutil

        # Use a short blocking interval so this measurement is self-contained
        # and does not share the internal psutil timer with cpu_panel's
        # percpu polling (which would cause one of them to always read 0.0).
        result["cpu_util_pct"] = psutil.cpu_percent(interval=0.1)

        freq = psutil.cpu_freq()
        result["cpu_freq_mhz"] = freq.current if freq else None

        mem = psutil.virtual_memory()
        result["mem_used_gb"] = mem.used / (1024 ** 3)
        result["mem_total_gb"] = mem.total / (1024 ** 3)

        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for key in ("coretemp", "k10temp", "cpu_thermal", "acpitz", "cpu-thermal"):
                    if key in temps and temps[key]:
                        result["cpu_temp_c"] = temps[key][0].current
                        break
        except (AttributeError, NotImplementedError):
            pass

    except Exception:  # noqa: BLE001
        pass

    return result


def _poll_powermetrics() -> dict[str, Any]:
    """Parse powermetrics plist output for CPU/GPU/ANE power and temp on macOS.

    Requires passwordless sudo (``sudo -n``).  Falls back gracefully if
    sudo access is not available or powermetrics is missing.
    """
    result: dict[str, Any] = {
        "cpu_power_w": None,
        "gpu_power_w": None,
        "gpu_util_pct": None,
        "cpu_temp_c": None,
        "ane_power_w": None,
    }
    if sys.platform != "darwin":
        return result

    try:
        import plistlib
        import subprocess

        proc = subprocess.run(
            [
                "sudo", "-n", "powermetrics",
                "--samplers", "cpu_power,gpu_power",
                "-n", "1", "-i", "500",
                "-f", "plist",
            ],
            capture_output=True,
            timeout=3.0,
        )
        if proc.returncode != 0:
            return result

        data = plistlib.loads(proc.stdout)

        if "processor" in data:
            proc_data = data["processor"]
            if "combined_power" in proc_data:
                result["cpu_power_w"] = proc_data["combined_power"] / 1000.0  # mW → W
            if "die_temp" in proc_data:
                result["cpu_temp_c"] = float(proc_data["die_temp"])

        if "gpu" in data:
            gpu_data = data["gpu"]
            if "power" in gpu_data:
                result["gpu_power_w"] = gpu_data["power"] / 1000.0
            if "busy_ratio" in gpu_data:
                result["gpu_util_pct"] = float(gpu_data["busy_ratio"]) * 100.0

        if "ane_power" in data:
            result["ane_power_w"] = float(data["ane_power"]) / 1000.0

    except Exception:  # noqa: BLE001
        pass

    return result


def _poll_nvml() -> dict[str, Any]:
    """Poll NVIDIA GPU sensors via pynvml (Windows / Linux)."""
    result: dict[str, Any] = {
        "gpu_temp_c": None,
        "gpu_power_w": None,
        "gpu_util_pct": None,
    }
    try:
        import pynvml  # type: ignore[import-untyped]

        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        result["gpu_temp_c"] = float(
            pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
        )
        result["gpu_power_w"] = pynvml.nvmlDeviceGetPowerUsage(handle) / 1000.0
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        result["gpu_util_pct"] = float(util.gpu)
    except Exception:  # noqa: BLE001
        pass
    return result


def _poll_wmi_temps() -> dict[str, Any]:
    """Poll CPU temperature via WMI / OpenHardwareMonitor on Windows."""
    result: dict[str, Any] = {"cpu_temp_c": None}
    try:
        import wmi  # type: ignore[import-untyped]

        w = wmi.WMI(namespace="root\\OpenHardwareMonitor")
        sensors = w.Sensor()
        for s in sensors:
            if s.SensorType == "Temperature" and "CPU" in s.Name:
                result["cpu_temp_c"] = float(s.Value)
                break
    except Exception:  # noqa: BLE001
        pass
    return result


# ---------------------------------------------------------------------------
# TelemetryWorker
# ---------------------------------------------------------------------------

class TelemetryWorker:
    """Background thread that polls system sensors and fills a queue."""

    def __init__(self, hw: "HardwareProfile", out_queue: "queue.Queue[dict[str, Any]]") -> None:
        self._hw = hw
        self._queue = out_queue
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> None:
        """Start the polling thread."""
        self._thread.start()

    def stop(self) -> None:
        """Signal the polling thread to exit and wait for it to finish."""
        self._stop_event.set()
        self._thread.join(timeout=3.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            t0 = time.monotonic()

            reading: dict[str, Any] = {}

            # Always: psutil (cross-platform)
            reading.update(_poll_psutil())

            # Platform-specific
            if sys.platform == "darwin":
                reading.update(_poll_powermetrics())
            elif self._hw.has_nvml:
                reading.update(_poll_nvml())

            if self._hw.has_wmi:
                reading.update(_poll_wmi_temps())

            try:
                self._queue.put_nowait(reading)
            except Exception:  # noqa: BLE001
                pass

            elapsed = time.monotonic() - t0
            self._stop_event.wait(timeout=max(0.0, 1.0 - elapsed))
