"""Hardware detection for procThumper.

Probes the local machine for available CPU cores, GPU back-end, and ONNX
Runtime execution provider.  Every probe is wrapped in try/except so a
missing library or unsupported platform never crashes the application.

Exports a singleton ``HARDWARE`` of type ``HardwareProfile`` that is
imported by the UI and worker modules.
"""

from __future__ import annotations

import logging
import platform
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Literal

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class HardwareProfile:
    """Snapshot of what hardware capabilities are available on this machine."""

    # CPU
    cpu_physical_cores: int = 1
    cpu_logical_cores: int = 1
    cpu_name: str = "Unknown CPU"

    # GPU
    gpu_available: bool = False
    gpu_name: str | None = None
    gpu_backend: Literal["opencl", "metal", "none"] = "none"

    # AI / NPU
    ai_ep_available: bool = False
    ai_ep_name: str = "CPU"
    ai_ep_display: str = "CPU Fallback · No NPU"

    # Telemetry capabilities
    has_nvml: bool = False
    has_powermetrics: bool = False
    has_wmi: bool = False

    # Extra metadata
    platform_name: str = field(default_factory=lambda: sys.platform)

    def __str__(self) -> str:
        lines = [
            "── HardwareProfile ──────────────────────────────",
            f"  CPU          : {self.cpu_name}",
            f"  Physical cores: {self.cpu_physical_cores}",
            f"  Logical cores : {self.cpu_logical_cores}",
            f"  GPU available : {self.gpu_available}",
            f"  GPU name      : {self.gpu_name or 'N/A'}",
            f"  GPU backend   : {self.gpu_backend}",
            f"  AI EP avail   : {self.ai_ep_available}",
            f"  AI EP name    : {self.ai_ep_name}",
            f"  AI EP display : {self.ai_ep_display}",
            f"  has_nvml      : {self.has_nvml}",
            f"  has_powermetrics: {self.has_powermetrics}",
            f"  has_wmi       : {self.has_wmi}",
            f"  Platform      : {self.platform_name}",
            "─────────────────────────────────────────────────",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Detection helpers
# ---------------------------------------------------------------------------

def _detect_cpu(profile: HardwareProfile) -> None:
    """Populate CPU core counts and name."""
    # Core counts
    try:
        import psutil

        physical = psutil.cpu_count(logical=False)
        logical = psutil.cpu_count(logical=True)
        profile.cpu_physical_cores = physical or 1
        profile.cpu_logical_cores = logical or 1
        logger.debug("CPU cores: physical=%s logical=%s", profile.cpu_physical_cores, profile.cpu_logical_cores)
    except Exception:  # noqa: BLE001
        pass

    # CPU name — platform-specific
    cpu_name: str | None = None

    if sys.platform == "darwin":
        try:
            cpu_name = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                stderr=subprocess.DEVNULL,
            ).decode().strip()
        except Exception:  # noqa: BLE001
            pass

    elif sys.platform == "win32":
        try:
            import winreg  # type: ignore[import-untyped]

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            cpu_name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            winreg.CloseKey(key)
            cpu_name = cpu_name.strip()
        except Exception:  # noqa: BLE001
            pass

    else:
        # Linux and other POSIX
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as fh:
                for line in fh:
                    if line.lower().startswith("model name"):
                        cpu_name = line.split(":", 1)[1].strip()
                        break
        except Exception:  # noqa: BLE001
            pass

    if not cpu_name:
        try:
            cpu_name = platform.processor() or "Unknown CPU"
        except Exception:  # noqa: BLE001
            cpu_name = "Unknown CPU"

    profile.cpu_name = cpu_name
    logger.debug("CPU name: %s", profile.cpu_name)


def _detect_gpu(profile: HardwareProfile) -> None:
    """Detect GPU availability and back-end."""
    if sys.platform == "darwin":
        try:
            import metalcompute as mc  # type: ignore[import-untyped]

            devices = mc.get_devices()
            if devices:
                profile.gpu_available = True
                profile.gpu_backend = "metal"
                profile.gpu_name = getattr(devices[0], "name", "Apple GPU")
                logger.debug("GPU (Metal): %s", profile.gpu_name)
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            import pyopencl as cl  # type: ignore[import-untyped]

            platforms = cl.get_platforms()
            for p in platforms:
                devices = p.get_devices(device_type=cl.device_type.GPU)
                if devices:
                    profile.gpu_available = True
                    profile.gpu_backend = "opencl"
                    profile.gpu_name = devices[0].name.strip()
                    logger.debug("GPU (OpenCL): %s", profile.gpu_name)
                    return
        except Exception:  # noqa: BLE001
            pass

    if not profile.gpu_available:
        logger.debug("No GPU detected")


def _detect_ai_ep(profile: HardwareProfile) -> None:
    """Detect the best available ONNX Runtime execution provider."""
    _PRIORITY = [
        "CoreMLExecutionProvider",
        "DirectMLExecutionProvider",
        "CUDAExecutionProvider",
        "ROCMExecutionProvider",
        "CPUExecutionProvider",
    ]
    _NAME_MAP = {
        "CoreMLExecutionProvider": "CoreML",
        "DirectMLExecutionProvider": "DirectML",
        "CUDAExecutionProvider": "CUDA",
        "ROCMExecutionProvider": "ROCM",
        "CPUExecutionProvider": "CPU",
    }
    _DISPLAY_MAP = {
        "CoreML": "Apple Neural Engine · CoreML",
        "DirectML": "Intel/AMD NPU · DirectML",
        "CUDA": "NVIDIA GPU · CUDA",
        "ROCM": "AMD GPU · ROCm",
        "CPU": "CPU Fallback · No NPU",
    }
    try:
        import onnxruntime as ort  # type: ignore[import-untyped]

        available = ort.get_available_providers()
        for ep in _PRIORITY:
            if ep in available:
                short = _NAME_MAP[ep]
                profile.ai_ep_name = short
                profile.ai_ep_display = _DISPLAY_MAP[short]
                profile.ai_ep_available = ep != "CPUExecutionProvider"
                logger.debug("AI EP: %s (available=%s)", short, profile.ai_ep_available)
                return
        # No providers at all — leave defaults
        logger.debug("No ONNX Runtime providers found; using defaults")
    except Exception:  # noqa: BLE001
        profile.ai_ep_available = False
        profile.ai_ep_name = "CPU"
        profile.ai_ep_display = "Detection Failed"
        logger.debug("ONNX Runtime detection failed", exc_info=True)


def _detect_telemetry(profile: HardwareProfile) -> None:
    """Detect which telemetry back-ends are accessible."""
    # NVML (NVIDIA GPU power/temp)
    try:
        import pynvml  # type: ignore[import-untyped]

        pynvml.nvmlInit()
        pynvml.nvmlDeviceGetHandleByIndex(0)
        profile.has_nvml = True
        logger.debug("pynvml: available")
    except Exception:  # noqa: BLE001
        logger.debug("pynvml: not available")

    # powermetrics (macOS — requires passwordless sudo)
    if sys.platform == "darwin":
        try:
            result = subprocess.run(
                ["sudo", "-n", "powermetrics", "--help"],
                capture_output=True,
                timeout=2,
            )
            profile.has_powermetrics = result.returncode == 0
            logger.debug("powermetrics: available=%s", profile.has_powermetrics)
        except Exception:  # noqa: BLE001
            logger.debug("powermetrics: not available")

    # WMI (Windows sensor data)
    if sys.platform == "win32":
        try:
            import wmi  # type: ignore[import-untyped]  # noqa: F401

            profile.has_wmi = True
            logger.debug("wmi: available")
        except Exception:  # noqa: BLE001
            logger.debug("wmi: not available")


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

def detect() -> HardwareProfile:
    """Run all detection probes and return a populated ``HardwareProfile``."""
    profile = HardwareProfile()
    _detect_cpu(profile)
    _detect_gpu(profile)
    _detect_ai_ep(profile)
    _detect_telemetry(profile)
    return profile


#: Module-level singleton — import this everywhere instead of calling detect().
HARDWARE: HardwareProfile = detect()
