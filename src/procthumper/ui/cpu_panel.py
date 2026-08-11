"""CPU panel — live stress controls + dual pyqtgraph plots."""

from __future__ import annotations

import colorsys
import time
from collections import deque

import psutil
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

from procthumper.ui.styles import COLOR_CPU, make_glow_pen
from procthumper.utils.hardware_detect import HardwareProfile
from procthumper.workers import cpu_worker

# ── Time-axis ring-buffer settings ─────────────────────────────────────────
WINDOW_SECS = 30
MAX_POINTS = WINDOW_SECS * 10  # 10 samples/sec max

# ── Ops/sec auto-scaling ────────────────────────────────────────────────────
_OPS_SCALES = [
    (1e12, "TOPS"),
    (1e9,  "GOPS"),
    (1e6,  "MOPS"),
    (1e3,  "KOPS"),
    (1,    "OPS"),
]


def _scale_ops(ops_per_sec: float) -> tuple[float, str]:
    """Return (scaled_value, unit_label) for a raw ops/sec figure."""
    for divisor, label in _OPS_SCALES:
        if ops_per_sec >= divisor:
            return ops_per_sec / divisor, label
    return ops_per_sec, "OPS"

# Running indicator frames
_IDLE_FRAMES = ["●  IDLE"]
_RUN_FRAMES = ["◉  RUNNING", "◎  RUNNING", "●  RUNNING"]


def _worker_colors(n: int) -> list[str]:
    """Return *n* hex color strings spread around the green-cyan hue of #00FFAA."""
    base_h, base_s, base_v = 0.45, 0.85, 1.0
    colors: list[str] = []
    for i in range(n):
        h = (base_h + i * 0.08) % 1.0
        r, g, b = colorsys.hsv_to_rgb(h, base_s, base_v)
        colors.append(f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}")
    return colors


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


class CPUPanel(QGroupBox):
    """Full CPU stress panel with dual live graphs."""

    def __init__(self, hw: HardwareProfile, parent=None) -> None:
        super().__init__("CPU", parent)
        self.hw = hw
        self.setStyleSheet(
            "QGroupBox { border-top: 2px solid #00FFAA; }"
            f"QGroupBox::title {{ color: {COLOR_CPU}; }}"
        )

        self._running = False
        self._processes: list = []
        self._stop_event = None
        self._mp_queue = None

        # Ring buffers
        self._t_buf: deque[float] = deque(maxlen=MAX_POINTS)
        n_cores = hw.cpu_logical_cores
        self._ops_bufs: list[deque[float]] = []   # rebuilt at start()
        self._util_bufs: list[deque[float]] = [
            deque(maxlen=MAX_POINTS) for _ in range(n_cores)
        ]

        # Graph 1 curve handles (rebuilt at start)
        self._ops_sharp_curves: list[pg.PlotDataItem] = []
        self._ops_glow_curves: list[pg.PlotDataItem] = []
        self._ops_unit: str = "OPS"   # current y-axis unit label

        # Graph 2 curve handles (built once for all logical cores)
        self._util_curves: list[pg.PlotDataItem] = []

        # Running indicator animation state
        self._run_frame_idx = 0

        self._build_ui()
        self._build_util_curves()

        # Stress metrics timer (only active while running)
        self._stress_timer = QTimer(self)
        self._stress_timer.setInterval(100)
        self._stress_timer.timeout.connect(self._poll_stress_metrics)

        # Utilization timer — always active
        self._util_timer = QTimer(self)
        self._util_timer.setInterval(200)
        self._util_timer.timeout.connect(self._poll_util)
        self._util_timer.start()

        # Running indicator timer
        self._running_timer = QTimer(self)
        self._running_timer.setInterval(500)
        self._running_timer.timeout.connect(self._tick_running_indicator)

        self._update_button_state()

    # ── UI construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(10, 14, 10, 10)

        # Header
        header = QHBoxLayout()
        lbl_section = QLabel("CPU")
        lbl_section.setStyleSheet(
            f"color: {COLOR_CPU}; font-weight: bold; font-size: 15px;"
        )
        lbl_info = QLabel(
            f"Physical: {self.hw.cpu_physical_cores} cores  ·  "
            f"Logical: {self.hw.cpu_logical_cores} threads  ·  "
            f"{self.hw.cpu_name}"
        )
        lbl_info.setStyleSheet("color: #9ca3af;")
        header.addWidget(lbl_section)
        header.addSpacing(12)
        header.addWidget(lbl_info, 1)
        root.addLayout(header)

        # Controls row
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Threads:"))
        self.spinbox = QSpinBox()
        self.spinbox.setRange(1, max(1, self.hw.cpu_logical_cores))
        self.spinbox.setValue(max(1, self.hw.cpu_logical_cores))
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

        # Graph 1 — Thread Activity
        g1_container = QWidget()
        g1_layout = QVBoxLayout(g1_container)
        g1_layout.setContentsMargins(0, 0, 0, 0)
        g1_layout.setSpacing(2)
        lbl_g1 = QLabel("Thread Activity")
        lbl_g1.setStyleSheet("color: #666666; font-size: 11px;")
        g1_layout.addWidget(lbl_g1)
        self._plot_ops = _make_plot_widget()
        self._plot_ops.setLabel("left", "Ops/sec", color="#666666")
        self._plot_ops.enableAutoRange(axis="y", enable=True)
        g1_layout.addWidget(self._plot_ops)
        splitter.addWidget(g1_container)

        # Graph 2 — Core Utilization
        g2_container = QWidget()
        g2_layout = QVBoxLayout(g2_container)
        g2_layout.setContentsMargins(0, 0, 0, 0)
        g2_layout.setSpacing(2)
        lbl_g2 = QLabel("Core Utilization %")
        lbl_g2.setStyleSheet("color: #666666; font-size: 11px;")
        g2_layout.addWidget(lbl_g2)
        self._plot_util = _make_plot_widget()
        self._plot_util.setLabel("left", "Core Util %", color="#666666")
        self._plot_util.setYRange(0, 100, padding=0)
        g2_layout.addWidget(self._plot_util)
        splitter.addWidget(g2_container)

        # 55 / 45 ratio
        splitter.setSizes([550, 450])

        root.addWidget(splitter, 1)

    def _build_util_curves(self) -> None:
        """Create one curve per logical core for Graph 2."""
        n = self.hw.cpu_logical_cores
        colors = _worker_colors(n)
        for i, color in enumerate(colors):
            from PyQt6.QtGui import QColor
            c = QColor(color)
            c.setAlpha(153)  # ~60%
            pen = pg.mkPen(color=c, width=1)
            curve = self._plot_util.plot(pen=pen)
            self._util_curves.append(curve)

    # ── Graph 1 curve management ───────────────────────────────────────────

    def _rebuild_ops_curves(self, n: int) -> None:
        """Remove old Graph 1 curves and create *n* new ones."""
        for c in self._ops_sharp_curves + self._ops_glow_curves:
            self._plot_ops.removeItem(c)
        self._ops_sharp_curves.clear()
        self._ops_glow_curves.clear()
        self._ops_bufs = [deque(maxlen=MAX_POINTS) for _ in range(n)]

        colors = _worker_colors(n)
        for color in colors:
            sharp_pen, glow_pen = make_glow_pen(color, width=2)
            glow_curve = self._plot_ops.plot(pen=glow_pen)
            sharp_curve = self._plot_ops.plot(pen=sharp_pen)
            self._ops_glow_curves.append(glow_curve)
            self._ops_sharp_curves.append(sharp_curve)

    # ── Timer callbacks ────────────────────────────────────────────────────

    def _poll_stress_metrics(self) -> None:
        """Drain the multiprocessing queue and update Graph 1."""
        if self._mp_queue is None:
            return
        while True:
            try:
                msg = self._mp_queue.get_nowait()
            except Exception:
                break
            wid = msg.get("id", 0)
            ops = msg.get("ops", 0.0)
            if 0 <= wid < len(self._ops_bufs):
                self._ops_bufs[wid].append(ops)

        self._refresh_ops_graph()

    def _poll_util(self) -> None:
        """Sample per-core utilization via psutil and update Graph 2."""
        t_now = time.monotonic()
        self._t_buf.append(t_now)

        percents = psutil.cpu_percent(percpu=True, interval=None)
        for i, pct in enumerate(percents):
            if i < len(self._util_bufs):
                self._util_bufs[i].append(pct)

        self._refresh_util_graph()

    def _tick_running_indicator(self) -> None:
        """Advance the running animation label."""
        self._run_frame_idx = (self._run_frame_idx + 1) % len(_RUN_FRAMES)
        self._status_label.setText(_RUN_FRAMES[self._run_frame_idx])

    # ── Graph refresh helpers ──────────────────────────────────────────────

    def _x_axis(self) -> list[float]:
        """Return the normalised (0..30) X-axis values from the time ring buffer."""
        buf = self._t_buf
        if not buf:
            return []
        t0 = buf[0]
        return [t - t0 for t in buf]

    def _refresh_ops_graph(self) -> None:
        x = self._x_axis()
        # Determine the best unit from the peak value across all worker buffers
        peak = max(
            (v for buf in self._ops_bufs for v in buf),
            default=0.0,
        )
        _, unit = _scale_ops(peak) if peak > 0 else (0.0, self._ops_unit)
        if unit != self._ops_unit:
            self._ops_unit = unit
            self._plot_ops.setLabel("left", unit, color="#666666")

        for i, (sharp, glow) in enumerate(
            zip(self._ops_sharp_curves, self._ops_glow_curves)
        ):
            raw = list(self._ops_bufs[i])
            divisor = next(d for d, lbl in _OPS_SCALES if lbl == self._ops_unit)
            y = [v / divisor for v in raw]
            # Align lengths: use the tail of x matching len(y)
            xi = x[-len(y):] if len(x) >= len(y) else x
            yi = y[-len(xi):]
            sharp.setData(xi, yi)
            glow.setData(xi, yi)

    def _refresh_util_graph(self) -> None:
        x = self._x_axis()
        for i, curve in enumerate(self._util_curves):
            y = list(self._util_bufs[i])
            xi = x[-len(y):] if len(x) >= len(y) else x
            yi = y[-len(xi):]
            curve.setData(xi, yi)

    # ── Button state ───────────────────────────────────────────────────────

    def _update_button_state(self) -> None:
        self.btn_start.setEnabled(not self._running)
        self.btn_stop.setEnabled(self._running)
        self.spinbox.setEnabled(not self._running)

    # ── Worker management ──────────────────────────────────────────────────

    def _start_workers(self, n: int) -> None:
        import multiprocessing as mp
        self._stop_event = mp.Event()
        self._mp_queue = mp.Queue()
        self._processes = []
        for i in range(n):
            p = mp.Process(
                target=cpu_worker.run,
                args=(i, self._mp_queue, self._stop_event),
                daemon=True,
            )
            p.start()
            self._processes.append(p)

    def _stop_workers(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        for p in self._processes:
            p.join(timeout=2.0)
            if p.is_alive():
                p.kill()
        self._processes = []
        self._mp_queue = None
        self._stop_event = None

    # ── Public API ─────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            return
        n = self.spinbox.value()
        self._running = True
        self._ops_unit = "OPS"
        self._plot_ops.setLabel("left", "OPS", color="#666666")
        self._update_button_state()
        self._rebuild_ops_curves(n)
        self._start_workers(n)
        self._stress_timer.start(100)
        self._run_frame_idx = 0
        self._status_label.setText(_RUN_FRAMES[0])
        self._status_label.setStyleSheet(f"color: {COLOR_CPU}; font-weight: bold;")
        self._running_timer.start(500)

    def stop(self) -> None:
        if not self._running:
            return
        self._stress_timer.stop()
        self._running_timer.stop()
        self._stop_workers()
        self._running = False
        self._update_button_state()
        self._status_label.setText("●  IDLE")
        self._status_label.setStyleSheet("color: #444444; font-weight: bold;")
