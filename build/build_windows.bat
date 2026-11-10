@echo off
:: build\build_windows.bat
:: Builds the procThumper Windows distributable.
::
:: Usage (from any directory):
::   build\build_windows.bat
::
:: Output:
::   dist\windows\procThumper\procThumper.exe   — self-contained directory
::   dist\windows\procThumper.zip               — portable archive for distribution
::
:: Requirements on build machine:
::   • Python 3.10+  with a .venv already set up:
::       python -m venv .venv
::       .venv\Scripts\activate
::       pip install -e .[windows,build]
::       pip install wmi          (optional — Windows sensor data)
::   • Visual C++ Redistributable (required by PyQt6 / onnxruntime)
::   • OpenCL driver for GPU stress (any GPU vendor)
::   • PowerShell 5+ available for zip packaging

setlocal enabledelayedexpansion
cd /d "%~dp0\.."

echo === procThumper Windows Build ===

:: ── Activate venv ────────────────────────────────────────────────────────────
if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
) else (
    echo ERROR: No virtual environment found.
    echo Create one with:  python -m venv .venv ^&^& pip install -e .[windows,build]
    exit /b 1
)

for /f "tokens=*" %%v in ('python --version') do echo Python: %%v
for /f "tokens=*" %%v in ('pyinstaller --version') do echo PyInstaller: %%v

:: ── Run PyInstaller ──────────────────────────────────────────────────────────
echo.
echo Running PyInstaller...
pyinstaller build\procThumper.spec ^
    --distpath dist\windows ^
    --workpath build\.work\windows ^
    --noconfirm

if errorlevel 1 (
    echo ERROR: PyInstaller failed with exit code %errorlevel%
    exit /b %errorlevel%
)

echo.
echo === Build complete ===
echo Directory: dist\windows\procThumper\

:: ── Create distributable zip ─────────────────────────────────────────────────
set ARCHIVE=dist\windows\procThumper.zip
echo Creating archive: %ARCHIVE%

if exist "%ARCHIVE%" del /f /q "%ARCHIVE%"

powershell -NoProfile -Command ^
    "Compress-Archive -Path 'dist\windows\procThumper' -DestinationPath '%ARCHIVE%' -Force"

if errorlevel 1 (
    echo WARNING: Could not create zip archive. PowerShell may be unavailable.
) else (
    echo Archive: %ARCHIVE%
)

echo.
echo Distribution checklist:
echo   * Extract the zip anywhere and run:  procThumper\procThumper.exe
echo   * If Windows Defender flags the exe, add a folder exclusion in
echo     Windows Security -^> Virus ^& threat protection -^> Exclusions
echo   * For first-run SmartScreen: click "More info" -^> "Run anyway"
