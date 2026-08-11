"""GPU panel — live stress controls + dual pyqtgraph plots."""

from __future__ import annotations

import queue as stdlib_queue
import threading
import time
from collections import deque

import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QSpinBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from procthumper.ui.styles import COLOR_GPU, make_glow_pen
from procthumper.utils.hardware_detect import HardwareProfile
from procthumper.workers import gpu_worker

# ── Time-axis ring-buffer settings ─────────────────────────────────────────
WINDOW_SECS = 30
MAX_POINTS = WINDOW_SECS * 10  # 10 samples/sec max

# Running indicator frames
_IDLE_FRAMES = ["●  IDLE"]
_RUN_FRAMES = ["◉  RUNNING", "◎  RUNNING", "●  RUNNING"]

# How long to wait before declaring GPU utilization unavailable (seconds)
_UTIL_TIMEOUT = 3.0


def _make_plot_widget() -> pg.PlotWidget:
    """Return a PlotWidget styled for the dark theme."""
    plot = pg.PlotWidget()
    plot.setBackground("#000000")
    plot.showGrid(x=False, y=True, alpha=0.15)
    plot.getPlotItem().getAxis("left").setPen(pg.mkPen("#333333"))
    plot.getPlotItem().getAxis("bottom").setPen(pg.mkPen("#333333"))
    plot.getPlotItem().getAxis("left").setTextPen(pg.mkPen("#666666"))
    plot.getPlotItem().getAxis("bottom").setTextPen(pg.mkPen("#666666"))
    return plot


class GPUPanel(QGroupBox):
    """Full GPU stress panel with dual live graphs."""

    def __init__(
        self,
        hw: HardwareProfile,
        telemetry_queue: "stdlib_queue.Queue | None" = None,
        parent=None,
    ) -> None:
        super().__init__("GPU", parent)
        self._hw = hw
        self._telemetry_queue = telemetry_queue

        self.setStyleSheet(
            "QGroupBox { border-top: 2px solid #FF6A00; }"
            f"QGroupBox::title {{ color: {COLOR_GPU}; }}"
        )

        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        self._metrics_queue: stdlib_queue.Queue | None = None

        # Ring buffers for Graph 1 (GFLOPS)
        self._t_buf: deque[float] = deque(maxlen=MAX_POINTS)
        self._gflops_buf: deque[float] = deque(maxlen=MAX_POINTS)

        # Ring buffer for Graph 2 (GPU Util %)
        self._gpu_util_buf: deque[float] = deque(maxlen=MAX_POINTS)

        # Glow curve handles for Graph 1
        self._gflops_sharp: pg.PlotDataItem | None = None
        self._gflops_glow: pg.PlotDataItem | None = None

        # Util curve handles for Graph 2 (glow + sharp)
        self._util_glow_curve: pg.PlotDataItem | None = None
        self._util_curve: pg.PlotDataItem | None = None

        # Running indicator animation state
        self._run_frame_idx = 0

        # GPU util availability tracking
        self._util_first_data_t: float | None = None
        self._util_available: bool | None = None   # None = not yet determined

        self._build_ui()

        # Stress poll timer (only active while running)
        self._stress_timer = QTimer(self)
        self._stress_timer.setInterval(100)
        self._stress_timer.timeout.connect(self._poll_stress_metrics)

        # Telemetry poll timer (always active when a queue is present)
        self._telem_timer = QTimer(self)
        self._telem_timer.setInterval(200)
        self._telem_timer.timeout.connect(self._poll_telemetry)
        if self._telemetry_queue is not None:
            self._telem_timer.start()

        # Running indicator timer
        self._running_timer = QTimer(self)
        self._running_timer.setInterval(500)
        self._running_timer.timeout.connect(self._tick_running_indicator)

        self._update_button_state()

        if not hw.gpu_available:
            self._add_unavailable_overlay(
                "GPU Unavailable — no compatible GPU detected on this platform"
            )

    # ── UI construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(10, 14, 10, 10)

        # Header
        header = QHBoxLayout()
        lbl_section = QLabel("GPU")
        lbl_section.setStyleSheet(
            f"color: {COLOR_GPU}; font-weight: bold; font-size: 15px;"
        )
        backend_str = self._hw.gpu_backend.upper() if self._hw.gpu_backend != "none" else "NONE"
        lbl_info = QLabel(f"{self._hw.gpu_name or 'No GPU detected'}  ·  {backend_str}")
        lbl_info.setStyleSheet("color: #9ca3af;")
        header.addWidget(lbl_section)
        header.addSpacing(12)
        header.addWidget(lbl_info, 1)
        root.addLayout(header)

        # Controls row
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Dispatches:"))
        self.spinbox = QSpinBox()
        self.spinbox.setRange(1, 32)
        self.spinbox.setValue(4)
        controls.addWidget(self.spinbox)
        controls.addSpacing(12)

        self.btn_start = QPushButton("▶  Start")
        self.btn_start.setProperty("class", "start-btn")
        self.btn_start.clicked.connect(self.start)
        controls.addWidget(self.btn_start)

        self.btn_stop = QPushButton("■  Stop")
        self.btn_stop.setProperty("class", "stop-btn")
        self.btn_stop.clicked.connect(self.stop)
        controls.addWidget(self.btn_stop)

        controls.addSpacing(16)
        self._status_label = QLabel("●  IDLE")
        self._status_label.setStyleSheet("color: #444444; font-weight: bold;")
        controls.addWidget(self._status_label)
        controls.addStretch()
        root.addLayout(controls)

        # Splitter holding both graphs
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setHandleWidth(4)

        # Graph 1 — GPU Throughput (GFLOPS)
        g1_container = QWidget()
        g1_layout = QVBoxLayout(g1_container)
        g1_layout.setContentsMargins(0, 0, 0, 0)
        g1_layout.setSpacing(2)
        lbl_g1 = QLabel("GPU Throughput")
        lbl_g1.setStyleSheet("color: #666666; font-size: 11px;")
        g1_layout.addWidget(lbl_g1)
        self._plot_gflops = _make_plot_widget()
        self._plot_gflops.setLabel("left", "GFLOPS", color="#666666")
        self._plot_gflops.enableAutoRange(axis="y", enable=True)
        # Create glow + sharp curves for Graph 1
        sharp_pen, glow_pen = make_glow_pen(COLOR_GPU, width=2)
        self._gflops_glow = self._plot_gflops.plot(pen=glow_pen)
        self._gflops_sharp = self._plot_gflops.plot(pen=sharp_pen)
        g1_layout.addWidget(self._plot_gflops)
        splitter.addWidget(g1_container)

        # Graph 2 — GPU Utilization % (container holds either graph or unavailable label)
        g2_container = QWidget()
        g2_layout = QVBoxLayout(g2_container)
        g2_layout.setContentsMargins(0, 0, 0, 0)
        g2_layout.setSpacing(2)
        lbl_g2 = QLabel("GPU Utilization %")
        lbl_g2.setStyleSheet("color: #666666; font-size: 11px;")
        g2_layout.addWidget(lbl_g2)

        self._plot_util = _make_plot_widget()
        self._plot_util.setLabel("left", "GPU Util %", color="#666666")
        self._plot_util.setYRange(0, 100, padding=0)
        util_sharp, util_glow = make_glow_pen(COLOR_GPU, width=2)
        self._util_glow_curve = self._plot_util.plot(pen=util_glow)
        self._util_curve = self._plot_util.plot(pen=util_sharp)
        g2_layout.addWidget(self._plot_util)

        self._util_unavail_label = QLabel(
            "GPU utilization data unavailable on this platform"
        )
        self._util_unavail_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._util_unavail_label.setStyleSheet("color: #555555; font-size: 12px;")
        self._util_unavail_label.hide()
        g2_layout.addWidget(self._util_unavail_label)

        splitter.addWidget(g2_container)

        # 55 / 45 split
        splitter.setSizes([550, 450])
        root.addWidget(splitter, 1)

    # ── Unavailability overlay ─────────────────────────────────────────────

    def _add_unavailable_overlay(self, message: str) -> None:
        from PyQt6.QtWidgets import QFrame
        overlay = QFrame(self)
        overlay.setStyleSheet("background-color: rgba(0,0,0,210); border-radius: 6px;")
        overlay.setGeometry(self.rect())
        label = QLabel(message, overlay)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("color: #666666; font-size: 14px;")
        ov_layout = QVBoxLayout(overlay)
        ov_layout.addWidget(label)
        overlay.show()
        self._overlay = overlay

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_overlay"):
            self._overlay.setGeometry(self.rect())

    # ── Timer callbacks ────────────────────────────────────────────────────

    def _poll_stress_metrics(self) -> None:
        """Drain the worker queue and update Graph 1."""
        if self._metrics_queue is None:
            return
        while True:
            try:
                msg = self._metrics_queue.get_nowait()
            except stdlib_queue.Empty:
                break
            except Exception:
                break

            if "error" in msg:
                err_text = str(msg["error"])[:50]
                self._status_label.setText(f"⚠ {err_text}")
                self.stop()
                return

            if "gflops" in msg:
                self._gflops_buf.append(float(msg["gflops"]))
                self._t_buf.append(time.monotonic())

        self._refresh_gflops_graph()

    def _poll_telemetry(self) -> None:
        """Read GPU utilization % from the shared telemetry queue."""
        if self._telemetry_queue is None:
            return

        latest_util: float | None = None
        while True:
            try:
                msg = self._telemetry_queue.get_nowait()
            except stdlib_queue.Empty:
                break
            except Exception:
                break
            if "gpu_util_pct" in msg:
                latest_util = float(msg["gpu_util_pct"])

        if latest_util is not None:
            if self._util_first_data_t is None:
                self._util_first_data_t = time.monotonic()
            self._util_available = True
            self._gpu_util_buf.append(latest_util)
            self._refresh_util_graph()
            return

        # No utilization data received yet — check timeout
        if self._util_available is None and self._util_first_data_t is None:
            self._util_first_data_t = time.monotonic()  # start the clock

        if (
            self._util_available is None
            and self._util_first_data_t is not None
            and (time.monotonic() - self._util_first_data_t) > _UTIL_TIMEOUT
        ):
            self._mark_util_unavailable()

    def _mark_util_unavailable(self) -> None:
        self._util_available = False
        self._plot_util.hide()
        self._util_unavail_label.show()

    def _tick_running_indicator(self) -> None:
        self._run_frame_idx = (self._run_frame_idx + 1) % len(_RUN_FRAMES)
        self._status_label.setText(_RUN_FRAMES[self._run_frame_idx])

    # ── Graph refresh helpers ──────────────────────────────────────────────

    def _x_axis(self) -> list[float]:
        buf = self._t_buf
        if not buf:
            return []
        t0 = buf[0]
        return [t - t0 for t in buf]

    def _refresh_gflops_graph(self) -> None:
        x = self._x_axis()
        y = list(self._gflops_buf)
        xi = x[-len(y):] if len(x) >= len(y) else x
        yi = y[-len(xi):]
        if self._gflops_sharp:
            self._gflops_sharp.setData(xi, yi)
        if self._gflops_glow:
            self._gflops_glow.setData(xi, yi)

    def _refresh_util_graph(self) -> None:
        x = self._x_axis()
        y = list(self._gpu_util_buf)
        xi = x[-len(y):] if len(x) >= len(y) else x
        yi = y[-len(xi):]
        if self._util_curve:
            self._util_curve.setData(xi, yi)
        if self._util_glow_curve:
            self._util_glow_curve.setData(xi, yi)

    # ── Button state ───────────────────────────────────────────────────────

    def _update_button_state(self) -> None:
        self.btn_start.setEnabled(not self._running)
        self.btn_stop.setEnabled(self._running)
        self.spinbox.setEnabled(not self._running)

    # ── Worker management ──────────────────────────────────────────────────

    def _start_worker(self, n: int) -> None:
        self._metrics_queue = stdlib_queue.Queue()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(
            target=gpu_worker.run,
            args=(self._hw.gpu_backend, n, self._metrics_queue, self._stop_event),
            daemon=True,
        )
        self._thread.start()

    def _stop_worker(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        self._thread = None
        self._stop_event = None
        self._metrics_queue = None

    # ── Public API ─────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            return
        n = self.spinbox.value()
        self._running = True
        self._update_button_state()
        self._start_worker(n)
        self._stress_timer.start(100)
        self._run_frame_idx = 0
        self._status_label.setText(_RUN_FRAMES[0])
        self._status_label.setStyleSheet(f"color: {COLOR_GPU}; font-weight: bold;")
        self._running_timer.start(500)

    def stop(self) -> None:
        if not self._running:
            return
        self._stress_timer.stop()
        self._running_timer.stop()
        self._stop_worker()
        self._running = False
        self._update_button_state()
        self._status_label.setText("●  IDLE")
        self._status_label.setStyleSheet("color: #444444; font-weight: bold;")
