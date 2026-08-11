"""About window — animated credits for procThumper."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, QPointF
from PyQt6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPen,
    QRadialGradient,
    QLinearGradient,
)
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton, QHBoxLayout


# ── Animated canvas ────────────────────────────────────────────────────────

class _AnimCanvas(object.__class__.__mro__[0]):
    """We subclass QLabel so we can paint on top of it."""
    pass


# Use a proper import so PyQt6 can do its metaclass magic
from PyQt6.QtWidgets import QWidget  # noqa: E402


class _Canvas(QWidget):
    """Draws animated orbiting particles + pulsing ring."""

    _ORBS = [
        ("#00FFAA", 0.0,   72, 8),
        ("#FF6A00", 1.2,   90, 6),
        ("#A855F7", 2.5,  110, 7),
        ("#38BDF8", 0.7,   58, 5),
        ("#FFDD00", 3.8,   80, 6),
        ("#FF4488", 2.1,   96, 5),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(480, 240)
        self._tick = 0.0
        timer = QTimer(self)
        timer.timeout.connect(self._step)
        timer.start(30)

    def _step(self):
        self._tick += 0.04
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#000000"))

        cx, cy = self.width() / 2, self.height() / 2

        # Pulsing background glow
        import math
        pulse = 0.5 + 0.5 * math.sin(self._tick * 1.3)
        for radius, alpha in [(80, int(30 * pulse)), (50, int(55 * pulse))]:
            grad = QRadialGradient(cx, cy, radius)
            c = QColor("#00FFAA")
            c.setAlpha(alpha)
            grad.setColorAt(0.0, c)
            grad.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), float(radius), float(radius))

        # Orbiting particles
        for color_hex, phase, orbit_r, dot_r in self._ORBS:
            angle = self._tick + phase
            x = cx + orbit_r * math.cos(angle)
            y = cy + orbit_r * 0.45 * math.sin(angle)  # flatten to ellipse
            c = QColor(color_hex)
            # glow
            gc = QColor(c)
            gc.setAlpha(60)
            grad2 = QRadialGradient(x, y, dot_r * 2.5)
            grad2.setColorAt(0.0, gc)
            grad2.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setBrush(grad2)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(x, y), float(dot_r * 2.5), float(dot_r * 2.5))
            # sharp dot
            p.setBrush(QColor(color_hex))
            p.drawEllipse(QPointF(x, y), float(dot_r), float(dot_r))

        # Title text
        font = QFont("JetBrains Mono, Consolas, Courier New", 22, QFont.Weight.Bold)
        p.setFont(font)

        # Text gradient (green → orange)
        tg = QLinearGradient(cx - 120, 0, cx + 120, 0)
        tg.setColorAt(0.0, QColor("#00FFAA"))
        tg.setColorAt(1.0, QColor("#FF6A00"))
        p.setPen(QPen(tg, 1))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "procThumper")

        p.end()


# ── About dialog ───────────────────────────────────────────────────────────

class AboutWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About procThumper")
        self.setFixedSize(500, 460)
        self.setStyleSheet("""
            QDialog {
                background-color: #000000;
                color: #E0E0E0;
                font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;
            }
            QLabel { background: transparent; }
            QPushButton {
                background-color: #111111;
                border: 1px solid #333333;
                border-radius: 4px;
                padding: 6px 24px;
                color: #E0E0E0;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1a1a1a; border-color: #555555; }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        # Animated canvas
        canvas = _Canvas(self)
        layout.addWidget(canvas, alignment=Qt.AlignmentFlag.AlignHCenter)

        # Version badge row — gold "v1.0.0" + "First Release" tag
        ver_row = QHBoxLayout()
        ver_row.addStretch()

        ver_badge = QLabel("v 1.0.0")
        ver_badge.setStyleSheet(
            "color: #FFD700; font-size: 15px; font-weight: bold;"
            "border: 1px solid #7a5c00; border-radius: 5px;"
            "padding: 2px 12px; background-color: #1a1200;"
        )
        ver_row.addWidget(ver_badge)
        ver_row.addSpacing(10)

        rel_badge = QLabel("🚀  First Release")
        rel_badge.setStyleSheet(
            "color: #00FFAA; font-size: 11px; font-weight: bold;"
            "border: 1px solid #005533; border-radius: 5px;"
            "padding: 2px 10px; background-color: #001a0d;"
        )
        ver_row.addWidget(rel_badge)
        ver_row.addStretch()
        layout.addLayout(ver_row)

        # Tagline
        tagline = QLabel("Cross-platform CPU · GPU · AI stress-test tool")
        tagline.setStyleSheet("color: #9ca3af; font-size: 13px;")
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(tagline)

        # Divider
        divider = QLabel()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #1a1a2e;")
        layout.addWidget(divider)

        # Credits
        credits = QLabel(
            "From the minds of\n"
            "<span style='color:#00FFAA; font-size:16px; font-weight:bold;'>Daneyand</span>"
            "  &amp;  "
            "<span style='color:#FF6A00; font-size:16px; font-weight:bold;'>IBM's Bob</span>"
        )
        credits.setTextFormat(Qt.TextFormat.RichText)
        credits.setAlignment(Qt.AlignmentFlag.AlignCenter)
        credits.setStyleSheet("color: #cccccc; font-size: 14px; line-height: 1.6;")
        layout.addWidget(credits)

        # Email
        email = QLabel(
            '<a href="mailto:daneyand@ibm.com" style="color:#38BDF8; text-decoration:none;">'
            "daneyand@ibm.com</a>"
        )
        email.setTextFormat(Qt.TextFormat.RichText)
        email.setOpenExternalLinks(True)
        email.setAlignment(Qt.AlignmentFlag.AlignCenter)
        email.setStyleSheet("font-size: 12px;")
        layout.addWidget(email)

        # Platform badges
        badges_row = QHBoxLayout()
        badges_row.addStretch()
        for label_text, color in [
            ("🐧 Linux", "#38BDF8"),
            ("🪟 Windows", "#00FFAA"),
            ("🍎 macOS", "#FF6A00"),
        ]:
            badge = QLabel(label_text)
            badge.setStyleSheet(
                f"color: {color}; font-size: 11px; border: 1px solid {color};"
                "border-radius: 4px; padding: 2px 8px;"
            )
            badges_row.addWidget(badge)
            badges_row.addSpacing(8)
        badges_row.addStretch()
        layout.addLayout(badges_row)

        layout.addStretch()

        # Close button
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)
