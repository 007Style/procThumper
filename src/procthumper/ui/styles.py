"""procThumper global stylesheet constants and Qt style helpers."""

from __future__ import annotations

COLOR_BG = "#000000"
COLOR_CPU = "#00FFAA"
COLOR_GPU = "#FF6A00"
COLOR_NPU = "#A855F7"
COLOR_TELEMETRY = "#38BDF8"
COLOR_START = "#00FFAA"
COLOR_STOP = "#FF4444"
COLOR_TOPS = "#E0E0FF"

GLOBAL_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #000000;
    color: #E0E0E0;
    font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;
    font-size: 13px;
}
QGroupBox {
    border: 1px solid #1a1a2e;
    border-radius: 6px;
    margin-top: 8px;
    padding: 8px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}
QPushButton {
    background-color: #111111;
    border: 1px solid #333333;
    border-radius: 4px;
    padding: 6px 16px;
    color: #E0E0E0;
    font-weight: bold;
    min-width: 80px;
}
QPushButton:hover { background-color: #1a1a1a; border-color: #555555; }
QPushButton:disabled { color: #444444; border-color: #222222; }
QPushButton[class="start-btn"] { border-color: #00FFAA; color: #00FFAA; }
QPushButton[class="start-btn"]:hover { background-color: #001a0d; }
QPushButton[class="stop-btn"] { border-color: #FF4444; color: #FF4444; }
QPushButton[class="stop-btn"]:hover { background-color: #1a0000; }
QSpinBox {
    background-color: #111111;
    border: 1px solid #333333;
    border-radius: 4px;
    padding: 4px 8px;
    color: #E0E0E0;
    min-width: 60px;
}
QSpinBox::up-button, QSpinBox::down-button { width: 16px; }
QLabel { background-color: transparent; }
QFrame[frameShape="4"], QFrame[frameShape="5"] {
    color: #1a1a2e;
}
"""


def make_glow_pen(color: str, width: int = 2) -> tuple:
    """Returns (sharp_pen, glow_pen) for dual-layer pyqtgraph line rendering."""
    from PyQt6.QtGui import QColor
    import pyqtgraph as pg

    c = QColor(color)
    glow = QColor(c)
    glow.setAlpha(60)
    sharp = pg.mkPen(color=c, width=width)
    soft = pg.mkPen(color=glow, width=width * 4)
    return sharp, soft
