"""Unit tests for the About and Help dialog windows.

These tests run headlessly via QT_QPA_PLATFORM=offscreen.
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


class TestAboutWindow:
    def test_constructs(self, qapp):
        from procthumper.ui.about_window import AboutWindow
        w = AboutWindow()
        assert w is not None
        w.close()

    def test_has_correct_title(self, qapp):
        from procthumper.ui.about_window import AboutWindow
        w = AboutWindow()
        assert "procThumper" in w.windowTitle()
        w.close()

    def test_fixed_size(self, qapp):
        from procthumper.ui.about_window import AboutWindow
        w = AboutWindow()
        # Should be non-zero
        assert w.width() > 0
        assert w.height() > 0
        w.close()

    def test_canvas_widget_present(self, qapp):
        """_Canvas widget must exist inside the dialog layout."""
        from procthumper.ui.about_window import AboutWindow, _Canvas
        w = AboutWindow()
        canvases = w.findChildren(_Canvas)
        assert len(canvases) == 1, "Expected exactly one _Canvas inside AboutWindow"
        w.close()


class TestHelpWindow:
    def test_constructs(self, qapp):
        from procthumper.ui.help_window import HelpWindow
        w = HelpWindow()
        assert w is not None
        w.close()

    def test_has_correct_title(self, qapp):
        from procthumper.ui.help_window import HelpWindow
        w = HelpWindow()
        assert "procThumper" in w.windowTitle()
        w.close()

    def test_help_html_covers_all_sections(self):
        """The HTML string must contain each major section heading."""
        from procthumper.ui.help_window import _HELP_HTML
        for section in ("CPU STRESS", "GPU COMPUTE", "NPU", "TELEMETRY", "EVERYWHERE"):
            assert section in _HELP_HTML, f"Missing section: {section}"

    def test_help_html_mentions_all_platforms(self):
        from procthumper.ui.help_window import _HELP_HTML
        for platform in ("Windows", "macOS", "Linux"):
            assert platform in _HELP_HTML, f"Missing platform: {platform}"

    def test_help_html_contains_email(self):
        from procthumper.ui.help_window import _HELP_HTML
        assert "daneyand@ibm.com" in _HELP_HTML

    def test_resizable(self, qapp):
        from procthumper.ui.help_window import HelpWindow
        w = HelpWindow()
        # Default size must respect minimum
        assert w.width() >= w.minimumWidth()
        assert w.height() >= w.minimumHeight()
        w.close()
