from PyQt6.QtCore import QThread
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QMainWindow, QPushButton, QVBoxLayout, QWidget

from procthumper.ui.about_window import AboutWindow
from procthumper.ui.ai_panel import AIPanel
from procthumper.ui.cpu_panel import CPUPanel
from procthumper.ui.gpu_panel import GPUPanel
from procthumper.ui.help_window import HelpWindow
from procthumper.ui.telemetry_bar import TelemetryBar
from procthumper.utils.hardware_detect import HARDWARE


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("procThumper")
        self.setMinimumSize(1400, 900)

        self._build_menu()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        # TelemetryBar is created first so its queue can be passed to GPU/NPU panels
        self.telemetry_bar = TelemetryBar(HARDWARE)

        self.cpu_panel = CPUPanel(HARDWARE)
        root.addWidget(self.cpu_panel, stretch=2)

        ctrl_bar = self._build_control_bar()
        root.addWidget(ctrl_bar)

        tel_queue = self.telemetry_bar.get_telemetry_queue()
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        self.gpu_panel = GPUPanel(HARDWARE, telemetry_queue=tel_queue)
        self.ai_panel = AIPanel(HARDWARE, telemetry_queue=tel_queue)
        bottom_row.addWidget(self.gpu_panel, stretch=1)
        bottom_row.addWidget(self.ai_panel, stretch=1)
        root.addLayout(bottom_row, stretch=3)

        root.addWidget(self.telemetry_bar)

        QApplication.instance().aboutToQuit.connect(self._on_quit)

    def _build_menu(self) -> None:
        menubar = self.menuBar()
        menubar.setStyleSheet(
            "QMenuBar { background-color: #000000; color: #E0E0E0; }"
            "QMenuBar::item:selected { background-color: #1a1a1a; }"
            "QMenu { background-color: #0a0a0a; color: #E0E0E0; border: 1px solid #333333; }"
            "QMenu::item:selected { background-color: #1a1a2e; }"
        )
        file_menu = menubar.addMenu("File")

        help_action = QAction("Help", self)
        help_action.setShortcut("F1")
        help_action.triggered.connect(self._show_help)
        file_menu.addAction(help_action)

        file_menu.addSeparator()

        about_action = QAction("About", self)
        about_action.triggered.connect(self._show_about)
        file_menu.addAction(about_action)

    def _show_about(self) -> None:
        dlg = AboutWindow(self)
        dlg.exec()

    def _show_help(self) -> None:
        dlg = HelpWindow(self)
        dlg.exec()

    def _build_control_bar(self):
        frame = QFrame()
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(0, 4, 0, 4)

        self.btn_start_all = QPushButton("▶  START ALL")
        self.btn_start_all.setProperty("class", "start-btn")
        self.btn_start_all.setMinimumWidth(140)
        self.btn_start_all.clicked.connect(self.start_all)

        self.btn_stop_all = QPushButton("■  STOP ALL")
        self.btn_stop_all.setProperty("class", "stop-btn")
        self.btn_stop_all.setMinimumWidth(140)
        self.btn_stop_all.clicked.connect(self.stop_all)

        layout.addStretch()
        layout.addWidget(self.btn_start_all)
        layout.addSpacing(16)
        layout.addWidget(self.btn_stop_all)
        layout.addStretch()

        frame.setStyleSheet("border-top: 1px solid #1a1a2e; border-bottom: 1px solid #1a1a2e;")
        return frame

    def start_all(self):
        for panel in [self.cpu_panel, self.gpu_panel, self.ai_panel]:
            if hasattr(panel, "start"):
                panel.start()

    def stop_all(self):
        for panel in [self.cpu_panel, self.gpu_panel, self.ai_panel]:
            if hasattr(panel, "stop"):
                panel.stop()

    def _on_quit(self):
        self.stop_all()
        if hasattr(self.telemetry_bar, "stop"):
            self.telemetry_bar.stop()
        # Give daemon threads a moment to wind down before Qt tears down
        QThread.msleep(200)
