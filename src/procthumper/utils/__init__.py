"""procThumper utils sub-package.

Provides hardware detection, shared-queue helpers, and PyInstaller
resource-path resolution used across the rest of the package.
"""
import os
import sys

def resource_path(relative: str) -> str:
    """Resolve path for both source tree and PyInstaller frozen bundle."""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, relative)
    # From source: relative to the project root (three levels above this utils/ dir)
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(here, relative)
