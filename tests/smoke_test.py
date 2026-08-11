"""Smoke test — verifies all modules import cleanly and HardwareProfile is populated.

Run headlessly with:
    QT_QPA_PLATFORM=offscreen python -m pytest tests/smoke_test.py -v
or without pytest:
    QT_QPA_PLATFORM=offscreen python tests/smoke_test.py
"""

from __future__ import annotations

import os
import sys

# Ensure src/ is on the path when running directly (not via pip install -e .)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def test_package_imports() -> None:
    """All sub-packages should import without errors."""
    import procthumper  # noqa: F401
    import procthumper.workers.cpu_worker  # noqa: F401
    import procthumper.workers.gpu_worker  # noqa: F401
    import procthumper.workers.ai_worker  # noqa: F401
    import procthumper.workers.telemetry_worker  # noqa: F401
    import procthumper.utils.hardware_detect  # noqa: F401
    import procthumper.utils.metrics_queue  # noqa: F401


def test_hardware_profile() -> None:
    """HardwareProfile singleton should be populated with valid values."""
    from procthumper.utils.hardware_detect import HARDWARE

    assert HARDWARE.cpu_physical_cores >= 1
    assert HARDWARE.cpu_logical_cores >= 1
    assert HARDWARE.gpu_backend in ("opencl", "metal", "none")
    assert isinstance(HARDWARE.ai_ep_name, str) and HARDWARE.ai_ep_name


def test_ai_worker_constants() -> None:
    """MODEL_MACC and MODEL_TOPS_PER_INF should be consistent."""
    from procthumper.workers.ai_worker import MODEL_MACC, MODEL_TOPS_PER_INF

    assert MODEL_MACC == 300_000_000
    assert abs(MODEL_TOPS_PER_INF - MODEL_MACC / 1e12) < 1e-20


def test_metrics_queue_helpers() -> None:
    """make_mp_queue / make_thread_queue / drain_queue basic behaviour."""
    from procthumper.utils.metrics_queue import drain_queue, make_thread_queue

    q = make_thread_queue()
    assert drain_queue(q) == []
    q.put({"a": 1})
    q.put({"b": 2})
    items = drain_queue(q)
    assert items == [{"a": 1}, {"b": 2}]
    assert drain_queue(q) == []


def test_styles_constants() -> None:
    """Colour constants in styles.py should be non-empty hex strings."""
    from procthumper.ui.styles import (
        COLOR_BG,
        COLOR_CPU,
        COLOR_GPU,
        COLOR_NPU,
        COLOR_TELEMETRY,
        COLOR_START,
        COLOR_STOP,
        COLOR_TOPS,
        GLOBAL_STYLESHEET,
    )

    for name, value in (
        ("COLOR_BG", COLOR_BG),
        ("COLOR_CPU", COLOR_CPU),
        ("COLOR_GPU", COLOR_GPU),
        ("COLOR_NPU", COLOR_NPU),
        ("COLOR_TELEMETRY", COLOR_TELEMETRY),
        ("COLOR_START", COLOR_START),
        ("COLOR_STOP", COLOR_STOP),
        ("COLOR_TOPS", COLOR_TOPS),
    ):
        assert value.startswith("#"), f"{name} should start with '#'"
        assert len(value) == 7, f"{name} should be a 6-digit hex colour"

    assert len(GLOBAL_STYLESHEET) > 0


def test_main_window_creates() -> None:
    """Verify MainWindow and all panels construct without errors (offscreen)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from procthumper.ui.main_window import MainWindow
    w = MainWindow()
    assert w is not None
    assert hasattr(w, "cpu_panel")
    assert hasattr(w, "gpu_panel")
    assert hasattr(w, "ai_panel")
    assert hasattr(w, "telemetry_bar")
    w.close()
    # Clean up telemetry worker
    w.telemetry_bar.stop()


if __name__ == "__main__":
    test_package_imports()
    test_hardware_profile()
    test_ai_worker_constants()
    test_metrics_queue_helpers()
    test_styles_constants()
    test_main_window_creates()
    print("All smoke tests passed.")
