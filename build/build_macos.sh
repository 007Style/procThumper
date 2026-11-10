#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."  # Change to project root

echo "=== procThumper macOS Build ==="
echo "Activating venv..."

if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
else
    echo "ERROR: No virtual environment found."
    echo "Create one with: python3 -m venv .venv && pip install -e '.[macos,build]'"
    exit 1
fi

echo "Running PyInstaller..."
pyinstaller build/procThumper.spec \
    --distpath dist/macos \
    --workpath build/.work/macos \
    --noconfirm

echo ""
echo "=== Build complete ==="
echo "App bundle: dist/macos/procThumper.app"

# Optional: Create DMG (requires hdiutil — present on all macOS installations)
if command -v hdiutil &> /dev/null; then
    echo "Creating DMG..."
    hdiutil create -volname procThumper \
        -srcfolder dist/macos/procThumper.app \
        -ov -format UDZO \
        dist/macos/procThumper.dmg
    echo "DMG: dist/macos/procThumper.dmg"
fi
