#!/usr/bin/env bash
# build/build_linux.sh
# Builds the procThumper Linux distributable.
#
# Usage (from any directory):
#   bash build/build_linux.sh
#
# Output:
#   dist/linux/procThumper          — self-contained ELF binary directory
#   dist/linux/procThumper.tar.gz   — portable archive for distribution
#
# Requirements on build machine:
#   • Python 3.10+  with a .venv already set up:
#       python3 -m venv .venv && source .venv/bin/activate && pip install -e .
#   • libGL / libEGL:
#       sudo apt install libgl1 libegl1    (Debian/Ubuntu)
#       sudo dnf install mesa-libGL mesa-libEGL   (Fedora)
#   • OpenCL headers (optional — GPU stress panel):
#       sudo apt install ocl-icd-libopencl1

set -euo pipefail
cd "$(dirname "$0")/.."           # always run from project root

echo "=== procThumper Linux Build ==="

# ── Activate venv ───────────────────────────────────────────────────────────
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "ERROR: No virtual environment found."
    echo "Create one with:  python3 -m venv .venv && pip install -e '.[build]'"
    exit 1
fi

echo "Python: $(python --version)"
echo "PyInstaller: $(pyinstaller --version)"

# ── Run PyInstaller ─────────────────────────────────────────────────────────
echo ""
echo "Running PyInstaller..."
pyinstaller build/procThumper.spec \
    --distpath dist/linux \
    --workpath build/.work/linux \
    --noconfirm

echo ""
echo "=== Build complete ==="
echo "Directory: dist/linux/procThumper/"

# ── Create distributable archive ────────────────────────────────────────────
ARCHIVE="dist/linux/procThumper.tar.gz"
echo "Creating archive: ${ARCHIVE}"
tar -czf "${ARCHIVE}" -C dist/linux procThumper
echo "Archive: ${ARCHIVE}"
echo ""
echo "Distribution checklist:"
echo "  • The archive contains a single 'procThumper/' directory"
echo "  • Extract anywhere and run:  ./procThumper/procThumper"
echo "  • glibc requirement: >= $(ldd --version | head -1 | grep -oP '\d+\.\d+' | head -1)"
