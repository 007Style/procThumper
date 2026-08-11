"""Unit tests for MainWindow menu wiring and panel structure.

Headless — runs with QT_QPA_PLATFORM=offscreen.
"""

from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    yield app


@pytest.fixture
def main_window(qapp):
    from procthumper.ui.main_window import MainWindow
    w = MainWindow()
    yield w
    w.telemetry_bar.stop()
    w.close()


class TestMainWindowMenu:
    def test_file_menu_exists(self, main_window):
        menubar = main_window.menuBar()
        titles = [menubar.actions()[i].text() for i in range(len(menubar.actions()))]
        assert "File" in titles, f"File menu not found; menus: {titles}"

    def test_file_menu_has_help(self, main_window):
        menubar = main_window.menuBar()
        file_menu = next(a.menu() for a in menubar.actions() if a.text() == "File")
        action_names = [a.text() for a in file_menu.actions() if not a.isSeparator()]
        assert "Help" in action_names, f"Help action missing; actions: {action_names}"

    def test_file_menu_has_about(self, main_window):
        menubar = main_window.menuBar()
        file_menu = next(a.menu() for a in menubar.actions() if a.text() == "File")
        action_names = [a.text() for a in file_menu.actions() if not a.isSeparator()]
        assert "About" in action_names, f"About action missing; actions: {action_names}"

    def test_help_shortcut_is_f1(self, main_window):
        from PyQt6.QtGui import QKeySequence
        menubar = main_window.menuBar()
        file_menu = next(a.menu() for a in menubar.actions() if a.text() == "File")
        help_action = next(a for a in file_menu.actions() if a.text() == "Help")
        assert help_action.shortcut() == QKeySequence("F1")

    def test_separator_between_help_and_about(self, main_window):
        menubar = main_window.menuBar()
        file_menu = next(a.menu() for a in menubar.actions() if a.text() == "File")
        actions = file_menu.actions()
        # Find Help position
        help_idx = next(i for i, a in enumerate(actions) if a.text() == "Help")
        # The item right after Help must be a separator
        assert actions[help_idx + 1].isSeparator(), "Expected a separator between Help and About"


class TestMainWindowPanels:
    def test_all_panels_present(self, main_window):
        assert hasattr(main_window, "cpu_panel")
        assert hasattr(main_window, "gpu_panel")
        assert hasattr(main_window, "ai_panel")
        assert hasattr(main_window, "telemetry_bar")

    def test_start_all_does_not_raise(self, main_window):
        """start_all() should be callable without errors (panels may no-op)."""
        try:
            main_window.start_all()
        finally:
            main_window.stop_all()

    def test_stop_all_is_idempotent(self, main_window):
        main_window.stop_all()
        main_window.stop_all()  # second call must not raise

    def test_window_title(self, main_window):
        assert main_window.windowTitle() == "procThumper"

    def test_minimum_size(self, main_window):
        assert main_window.minimumWidth() >= 1400
        assert main_window.minimumHeight() >= 900
