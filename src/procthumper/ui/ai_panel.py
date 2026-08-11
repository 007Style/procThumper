"""NPU stress panel — live stress controls + dual pyqtgraph plots + TOPS display."""

from __future__ import annotations

import colorsys
import queue as stdlib_queue
import threading
import time
from collections import deque
from typing import Any

import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from procthumper.ui.styles import COLOR_NPU, COLOR_TOPS, make_glow_pen
from procthumper.utils.hardware_detect import HardwareProfile
from procthumper.workers import ai_worker

# ── Time-axis ring-buffer settings ─────────────────────────────────────────
WINDOW_SECS = 30
MAX_POINTS = WINDOW_SECS * 10  # 10 samples/sec max

# Running indicator frames
_IDLE_FRAMES = ["●  IDLE"]
_RUN_FRAMES = ["◉  RUNNING", "◎  RUNNING", "●  RUNNING"]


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


class AIPanel(QGroupBox):
    """Full NPU stress panel with dual live graphs and large TOPS display."""

    def __init__(
        self,
        hw: HardwareProfile,
        telemetry_queue: stdlib_queue.Queue | None = None,
        parent=None,
    ) -> None:
        super().__init__("NPU", parent)
        self._hw = hw
        self._telemetry_queue = telemetry_queue

        self.setStyleSheet(
            "QGroupBox { border-top: 2px solid #A855F7; }"
            f"QGroupBox::title {{ color: {COLOR_NPU}; }}"
        )

        self._running = False
        self._threads: list[threading.Thread] = []
        self._stop_event: threading.Event | None = None
        self._metrics_queue: stdlib_queue.Queue[dict[str, Any]] | None = None

        # Ring buffers for Graph 2 (Throughput + TOPS)
        self._t_buf: deque[float] = deque(maxlen=MAX_POINTS)
        self._infsec_buf: deque[float] = deque(maxlen=MAX_POINTS)
        self._tops_buf: deque[float] = deque(maxlen=MAX_POINTS)

        # Ring buffers for Graph 1 (per-thread latency)
        self._lat_bufs: list[deque[float]] = []

        # Curve handles
        self._lat_curves: list[tuple[pg.PlotDataItem, pg.PlotDataItem]] = []

        # Rolling inferences calculation state
        self._last_counts: dict[int, int] = {}
        self._last_infsec_time = time.monotonic()
        self._pending_infs = 0
        self._recent_runs: deque[tuple[float, int]] = deque()

        # Running indicator animation state
        self._run_frame_idx = 0

        self._build_ui()

        # Stress poll timer (only active while running)
        self._stress_timer = QTimer(self)
        self._stress_timer.setInterval(100)
        self._stress_timer.timeout.connect(self._poll_metrics)

        # Running indicator timer
        self._running_timer = QTimer(self)
        self._running_timer.setInterval(500)
        self._running_timer.timeout.connect(self._tick_running_indicator)

        self._update_button_state()

        if not hw.ai_ep_available:
            self._add_unavailable_overlay(
                "NPU Unavailable — no hardware neural engine detected on this platform"
            )

    # ── UI construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.setContentsMargins(10, 14, 10, 10)

        # Header
        header = QHBoxLayout()
        lbl_section = QLabel("NPU")
        lbl_section.setStyleSheet(
            f"color: {COLOR_NPU}; font-weight: bold; font-size: 15px;"
        )
        lbl_info = QLabel(self._hw.ai_ep_display)
        lbl_info.setStyleSheet("color: #9ca3af;")
        header.addWidget(lbl_section)
        header.addSpacing(12)
        header.addWidget(lbl_info, 1)
        root.addLayout(header)

        # Controls row
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Threads:"))
        self.thread_spin = QSpinBox()
        self.thread_spin.setRange(1, 999999)
        self.thread_spin.setValue(1)
        controls.addWidget(self.thread_spin)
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

        # TOPS Display Widget Frame
        tops_frame = QFrame()
        tops_frame.setStyleSheet(
            "background-color: #0a0010; border: 1px solid #3d1a5c; border-radius: 6px;"
        )
        tops_layout = QHBoxLayout(tops_frame)
        tops_layout.setContentsMargins(16, 8, 16, 8)

        self.tops_label = QLabel("– – TOPS")
        self.tops_label.setStyleSheet(
            f"color: {COLOR_TOPS}; font-size: 28px; font-weight: bold; "
            "font-family: 'JetBrains Mono', 'Consolas', monospace; background: transparent;"
        )
        self.tops_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._tops_sub = QLabel("measured sustained · MobileNetV2")
        self._tops_sub.setStyleSheet("color: #555577; font-size: 10px; background: transparent;")
        self._tops_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        tops_vbox = QVBoxLayout()
        tops_vbox.addWidget(self.tops_label)
        tops_vbox.addWidget(self._tops_sub)
        tops_layout.addStretch()
        tops_layout.addLayout(tops_vbox)
        tops_layout.addStretch()
        root.addWidget(tops_frame)

        # Splitter holding both graphs
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setHandleWidth(4)

        # Graph 1 — Inference Latency (ms)
        g1_container = QWidget()
        g1_layout = QVBoxLayout(g1_container)
        g1_layout.setContentsMargins(0, 0, 0, 0)
        g1_layout.setSpacing(2)
        lbl_g1 = QLabel("Inference Latency (ms) — per thread")
        lbl_g1.setStyleSheet("color: #666666; font-size: 11px;")
        g1_layout.addWidget(lbl_g1)
        self._lat_plot = _make_plot_widget()
        self._lat_plot.setLabel("left", "Latency (ms)", color="#666666")
        self._lat_plot.enableAutoRange(axis="y", enable=True)
        g1_layout.addWidget(self._lat_plot)
        splitter.addWidget(g1_container)

        # Graph 2 — NPU Throughput + TOPS Dual Axis
        g2_container = QWidget()
        g2_layout = QVBoxLayout(g2_container)
        g2_layout.setContentsMargins(0, 0, 0, 0)
        g2_layout.setSpacing(2)
        lbl_g2 = QLabel("NPU Throughput & TOPS")
        lbl_g2.setStyleSheet("color: #666666; font-size: 11px;")
        g2_layout.addWidget(lbl_g2)

        self._thru_plot = _make_plot_widget()
        plot_item = self._thru_plot.getPlotItem()
        plot_item.setLabel("left", "Inferences/sec", color="#A855F7")
        plot_item.getAxis("left").setPen(pg.mkPen("#A855F7", width=1))

        # Secondary ViewBox for TOPS on right axis
        self._tops_vb = pg.ViewBox()
        self._tops_vb.setMouseEnabled(x=False, y=False)
        plot_item.showAxis("right")
        plot_item.scene().addItem(self._tops_vb)
        plot_item.getAxis("right").linkToView(self._tops_vb)
        plot_item.getAxis("right").setLabel("TOPS", color="#E0E0FF")
        plot_item.getAxis("right").setPen(pg.mkPen("#E0E0FF", width=1))
        self._tops_vb.setXLink(plot_item)

        # Throughput Curves
        sharp, glow = make_glow_pen("#A855F7")
        self._infsec_glow = pg.PlotDataItem(pen=glow)
        self._infsec_sharp = pg.PlotDataItem(pen=sharp)
        plot_item.addItem(self._infsec_glow)
        plot_item.addItem(self._infsec_sharp)

        # TOPS Curves
        tops_sharp, tops_glow = make_glow_pen("#E0E0FF", width=1)
        self._tops_curve_glow = pg.PlotDataItem(pen=tops_glow)
        self._tops_curve_sharp = pg.PlotDataItem(pen=tops_sharp)
        self._tops_vb.addItem(self._tops_curve_glow)
        self._tops_vb.addItem(self._tops_curve_sharp)

        # Keep ViewBoxes in sync when plot resizes
        def _update_views():
            self._tops_vb.setGeometry(plot_item.vb.sceneBoundingRect())
            self._tops_vb.linkedViewChanged(plot_item.vb, self._tops_vb.XAxis)

        plot_item.vb.sigResized.connect(_update_views)

        g2_layout.addWidget(self._thru_plot)
        splitter.addWidget(g2_container)

        # 50 / 50 split
        splitter.setSizes([500, 500])
        root.addWidget(splitter, 1)

    # ── Unavailability overlay ─────────────────────────────────────────────

    def _add_unavailable_overlay(self, message: str) -> None:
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
        if hasattr(self, "_tops_vb") and hasattr(self, "_thru_plot"):
            plot_item = self._thru_plot.getPlotItem()
            self._tops_vb.setGeometry(plot_item.vb.sceneBoundingRect())
            self._tops_vb.linkedViewChanged(plot_item.vb, self._tops_vb.XAxis)

    # ── Curve management ───────────────────────────────────────────────────

    def _rebuild_latency_curves(self, n: int) -> None:
        """Remove old latency curves and create *n* new ones."""
        for sharp, glow in self._lat_curves:
            self._lat_plot.removeItem(sharp)
            self._lat_plot.removeItem(glow)
        self._lat_curves.clear()

        self._lat_bufs = [deque(maxlen=MAX_POINTS) for _ in range(n)]

        colors = self._thread_colors(n)
        for color in colors:
            sharp, glow = make_glow_pen(color)
            g_curve = self._lat_plot.plot(pen=glow)
            s_curve = self._lat_plot.plot(pen=sharp)
            self._lat_curves.append((g_curve, s_curve))

    def _thread_colors(self, n: int) -> list[str]:
        """Return *n* hex color strings spread around the purple hue of #A855F7."""
        base_h = 0.78  # hue of #A855F7 (purple)
        colors = []
        for i in range(n):
            h = (base_h + i * 0.06) % 1.0
            r, g, b = colorsys.hsv_to_rgb(h, 0.75, 1.0)
            colors.append(f"#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}")
        return colors

    # ── Polling & metrics ──────────────────────────────────────────────────

    def _poll_metrics(self) -> None:
        """Drain the workers' metrics queue and update graphs & TOPS."""
        if self._metrics_queue is None:
            return

        # Keep track of latencies received in this 100ms tick for averaging
        tick_latencies: dict[int, list[float]] = {i: [] for i in range(len(self._lat_bufs))}

        while not self._metrics_queue.empty():
            try:
                msg = self._metrics_queue.get_nowait()
            except Exception:
                break

            if "error" in msg:
                self._status_label.setText(f"⚠ {msg['error'][:50]}")
                self.stop()
                return

            wid = msg["id"]
            if "latency_ms" in msg and wid < len(self._lat_bufs):
                tick_latencies[wid].append(msg["latency_ms"])

            # Count delta for throughput
            prev = self._last_counts.get(wid, 0)
            delta = msg["count"] - prev
            if delta > 0:
                self._pending_infs += delta
                self._last_counts[wid] = msg["count"]

        # For each thread, append a latency value (average of this tick, or repeat last)
        for wid in range(len(self._lat_bufs)):
            lats = tick_latencies[wid]
            if lats:
                avg_lat = sum(lats) / len(lats)
                self._lat_bufs[wid].append(avg_lat)
            else:
                last_val = self._lat_bufs[wid][-1] if self._lat_bufs[wid] else 0.0
                self._lat_bufs[wid].append(last_val)

        # Append rolling window data for throughput and TOPS
        now = time.monotonic()
        self._recent_runs.append((now, self._pending_infs))
        self._pending_infs = 0

        # Maintain 1-second rolling sum window
        while self._recent_runs and now - self._recent_runs[0][0] > 1.0:
            self._recent_runs.popleft()

        total_delta = sum(item[1] for item in self._recent_runs)
        if self._recent_runs:
            t_start = self._recent_runs[0][0]
            t_end = self._recent_runs[-1][0]
            elapsed = t_end - t_start
            if elapsed > 0.1:
                infsec = total_delta / elapsed
            else:
                infsec = float(total_delta)
        else:
            infsec = 0.0

        tops = infsec * ai_worker.MODEL_TOPS_PER_INF

        self._t_buf.append(now)
        self._infsec_buf.append(infsec)
        self._tops_buf.append(tops)

        # Update labels & charts
        self.tops_label.setText(f"{tops:.3f} TOPS")
        self._refresh_graphs()

    def _refresh_graphs(self) -> None:
        """Update both latency and throughput graph curves."""
        x = self._x_axis()
        if not x:
            return

        # 1. Update Latency Graph (Graph 1)
        for i, (glow, sharp) in enumerate(self._lat_curves):
            if i >= len(self._lat_bufs):
                break
            y = list(self._lat_bufs[i])
            xi = x[-len(y):] if len(x) >= len(y) else x
            yi = y[-len(xi):]
            glow.setData(xi, yi)
            sharp.setData(xi, yi)

        # 2. Update Throughput & TOPS Graph (Graph 2)
        y_infsec = list(self._infsec_buf)
        xi = x[-len(y_infsec):] if len(x) >= len(y_infsec) else x
        yi_infsec = y_infsec[-len(xi):]

        self._infsec_glow.setData(xi, yi_infsec)
        self._infsec_sharp.setData(xi, yi_infsec)

        y_tops = list(self._tops_buf)
        yi_tops = y_tops[-len(xi):]
        self._tops_curve_glow.setData(xi, yi_tops)
        self._tops_curve_sharp.setData(xi, yi_tops)

        self._tops_vb.autoRange()

    def _x_axis(self) -> list[float]:
        """Return the normalised time values from the buffer."""
        buf = self._t_buf
        if not buf:
            return []
        t0 = buf[0]
        return [t - t0 for t in buf]

    def _tick_running_indicator(self) -> None:
        self._run_frame_idx = (self._run_frame_idx + 1) % len(_RUN_FRAMES)
        self._status_label.setText(_RUN_FRAMES[self._run_frame_idx])

    # ── Button state ───────────────────────────────────────────────────────

    def _update_button_state(self) -> None:
        self.btn_start.setEnabled(not self._running)
        self.btn_stop.setEnabled(self._running)
        self.thread_spin.setEnabled(not self._running)

    # ── Worker thread management ───────────────────────────────────────────

    def _start_workers(self, n: int) -> None:
        self._metrics_queue = stdlib_queue.Queue()
        self._stop_event = threading.Event()
        self._threads = []
        self._last_counts = {}
        self._pending_infs = 0
        self._recent_runs.clear()
        self._last_infsec_time = time.monotonic()

        for i in range(n):
            t = threading.Thread(
                target=ai_worker.run,
                args=(i, self._hw.ai_ep_name, self._metrics_queue, self._stop_event),
                daemon=True,
            )
            t.start()
            self._threads.append(t)

    def _stop_workers(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        for t in self._threads:
            t.join(timeout=5.0)
        self._threads = []
        self._stop_event = None
        self._metrics_queue = None
        self._last_counts = {}

    # ── Public API ─────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            return
        n = self.thread_spin.value()
        self._running = True
        self._update_button_state()
        self._rebuild_latency_curves(n)
        self._start_workers(n)
        self._stress_timer.start(100)
        self._run_frame_idx = 0
        self._status_label.setText(_RUN_FRAMES[0])
        self._status_label.setStyleSheet(f"color: {COLOR_NPU}; font-weight: bold;")
        self._running_timer.start(500)

    def stop(self) -> None:
        if not self._running:
            return
        self._stress_timer.stop()
        self._running_timer.stop()
        self._stop_workers()
        self._running = False
        self._update_button_state()
        self.tops_label.setText("– – TOPS")
        self._status_label.setText("●  IDLE")
        self._status_label.setStyleSheet("color: #444444; font-weight: bold;")
