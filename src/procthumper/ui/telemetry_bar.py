"""Telemetry bar — bottom strip widget showing live sensor tiles with sparklines.

Tiles (shown only if data is available):
    CPU TEMP (°C), CPU POWER (W), CPU LOAD (%), CPU FREQ (MHz),
    GPU TEMP (°C), GPU POWER (W), GPU LOAD (%), ANE POWER (W), RAM USED (GB)

Tiles that never receive a non-None reading are hidden after a 5-second
grace period so the bar stays clean on platforms with limited sensor data.
"""

from __future__ import annotations

import queue
from collections import deque
from typing import Any

import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from procthumper.ui.styles import COLOR_GPU, COLOR_NPU, COLOR_TELEMETRY
from procthumper.utils.hardware_detect import HardwareProfile
from procthumper.workers.telemetry_worker import TelemetryWorker

# Sky-blue accent used for CPU / memory tiles
_COLOR_CPU = COLOR_TELEMETRY     # "#38BDF8"
_COLOR_GPU = COLOR_GPU           # "#FF6A00"
_COLOR_ANE = COLOR_NPU           # "#A855F7"
_COLOR_LOAD = "#00FFAA"


class TelemetryTile(QWidget):
    """A single telemetry readout: label + big numeric value + mini sparkline."""

    def __init__(self, label: str, unit: str, color: str = _COLOR_CPU, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(110)
        self.setMaximumWidth(160)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(2)

        # Small muted label
        lbl = QLabel(label)
        lbl.setStyleSheet("color: #555555; font-size: 10px; background: transparent;")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Large coloured value
        self._val_label = QLabel("–")
        self._val_label.setStyleSheet(
            f"color: {color}; font-size: 16px; font-weight: bold;"
            " font-family: monospace; background: transparent;"
        )
        self._val_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Mini sparkline (pyqtgraph)
        self._plot = pg.PlotWidget()
        self._plot.setBackground("#000000")
        self._plot.setMaximumHeight(36)
        self._plot.hideAxis("left")
        self._plot.hideAxis("bottom")
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.setMenuEnabled(False)

        self._buf: deque[float] = deque(maxlen=60)  # 60 seconds @ 1 Hz
        self._curve = self._plot.plot(pen=pg.mkPen(color=color, width=1))

        layout.addWidget(lbl)
        layout.addWidget(self._val_label)
        layout.addWidget(self._plot)

    def update_value(self, value: float | None, fmt: str = "{:.1f}") -> None:
        """Push a new sample.  Does nothing when value is None."""
        if value is None:
            return
        self._val_label.setText(fmt.format(value))
        self._buf.append(value)
        if len(self._buf) > 1:
            self._curve.setData(list(self._buf))

    def has_data(self) -> bool:
        """Return True once at least one non-None sample has been received."""
        return len(self._buf) > 0


class TelemetryBar(QWidget):
    """Bottom fixed-height strip containing all sensor tiles and their sparklines."""

    def __init__(self, hw: HardwareProfile, parent=None):
        super().__init__(parent)
        self.setFixedHeight(120)
        self.setStyleSheet(
            "border-top: 1px solid #1a1a2e; background-color: #000000;"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(4)

        # --- Tile definitions: key → (label, unit, color) ---
        tile_defs: list[tuple[str, str, str, str]] = [
            ("cpu_temp_c",   "CPU TEMP",  "°C",  _COLOR_CPU),
            ("cpu_power_w",  "CPU POWER", "W",   _COLOR_CPU),
            ("cpu_util_pct", "CPU LOAD",  "%",   _COLOR_LOAD),
            ("cpu_freq_mhz", "CPU FREQ",  "MHz", _COLOR_CPU),
            ("gpu_temp_c",   "GPU TEMP",  "°C",  _COLOR_GPU),
            ("gpu_power_w",  "GPU POWER", "W",   _COLOR_GPU),
            ("gpu_util_pct", "GPU LOAD",  "%",   _COLOR_GPU),
            ("ane_power_w",  "ANE POWER", "W",   _COLOR_ANE),
            ("mem_used_gb",  "RAM USED",  "GB",  _COLOR_CPU),
        ]

        # Format strings for tiles that need non-default formatting
        self._fmts: dict[str, str] = {
            "cpu_freq_mhz": "{:.0f}",
            "mem_used_gb":  "{:.1f}",
        }

        self._tiles: dict[str, TelemetryTile] = {}
        # Track each tile's trailing separator so we can hide them together
        self._separators: dict[str, QFrame] = {}

        for key, label, _unit, color in tile_defs:
            tile = TelemetryTile(label, _unit, color)
            self._tiles[key] = tile
            layout.addWidget(tile)

            sep = QFrame()
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setStyleSheet("color: #1a1a2e;")
            self._separators[key] = sep
            layout.addWidget(sep)

        layout.addStretch()

        # --- Telemetry worker + internal queue ---
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._worker = TelemetryWorker(hw, self._queue)
        self._worker.start()

        # Grace-period timer: hide tiles that never got data after 5 s
        self._grace_timer = QTimer(self)
        self._grace_timer.setSingleShot(True)
        self._grace_timer.timeout.connect(self._hide_empty_tiles)
        self._grace_timer.start(5000)

        # UI poll timer at 200 ms
        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll)
        self._poll_timer.start(200)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _poll(self) -> None:
        """Drain the queue and update every tile."""
        while not self._queue.empty():
            try:
                reading: dict[str, Any] = self._queue.get_nowait()
            except Exception:  # noqa: BLE001
                break
            for key, tile in self._tiles.items():
                val = reading.get(key)
                fmt = self._fmts.get(key, "{:.1f}")
                tile.update_value(val, fmt)

    def _hide_empty_tiles(self) -> None:
        """Hide tiles (and their separators) that never received any data."""
        for key, tile in self._tiles.items():
            if not tile.has_data():
                tile.hide()
                sep = self._separators.get(key)
                if sep is not None:
                    sep.hide()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def stop(self) -> None:
        """Stop polling timers and the background worker thread."""
        self._poll_timer.stop()
        self._grace_timer.stop()
        self._worker.stop()

    def get_telemetry_queue(self) -> "queue.Queue[dict[str, Any]]":
        """Return the live readings queue for GPUPanel / AIPanel wiring."""
        return self._queue
