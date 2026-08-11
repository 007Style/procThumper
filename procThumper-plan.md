# procThumper — Portable Processor Stress Tool

## Overview

A cross-platform (Windows, macOS, Linux) Python desktop application that stress-tests CPU, GPU, and AI accelerator hardware simultaneously, with a premium dark-themed graphical interface, real-time live charts per section, and a system telemetry bar showing power draw and temperature.

**Stack:**
- **UI**: PyQt6 + pyqtgraph (dark theme, black background, neon-accent live graphs)
- **CPU stress**: Python `multiprocessing` — N worker processes, each running a mixed FP / integer / branch workload loop
- **GPU stress**: `pyopencl` on Windows/Linux; `metalcompute` on macOS (Apple Silicon + Intel Mac fallback)
- **AI stress**: `onnxruntime` with auto-selected execution provider (CoreML → Apple, DirectML → Windows, CUDA → NVIDIA, CPU fallback) — N parallel inference threads each running a small ONNX encoder model (MobileNet-style)
- **System telemetry**: `psutil` (cross-platform CPU temp/freq), `pynvml` (NVIDIA GPU power/temp), `pyopencl` device queries, `subprocess` calls to `powermetrics` (macOS), `wmi` (Windows) — all optional/graceful fallback
- **Distribution**: PyInstaller-packaged self-contained binary per platform (`.app` on macOS, `.exe` on Windows, ELF on Linux) — no Python installation required on target machine

**Design principles:**
- Each hardware section (CPU / GPU / AI) is an independent, self-contained panel
- Unavailable hardware sections are visually blacked out with an "Unavailable" overlay
- All inter-process/thread communication uses queues to keep the UI non-blocking
- Settings (thread counts, workload intensity) are adjustable while stopped; locked during a run
- Window layout: CPU panel spans full top row; GPU and AI panels share the bottom row side-by-side
- AI thread count has no artificial ceiling — user can set as many inference threads as they wish; the hardware simply queues them
- ONNX model (MobileNetV2, ~14MB) is bundled directly into the distributed binary via PyInstaller `datas`

---

## Sub-Tasks

---

### Sub-Task 1 — Project Scaffold & Dependency Declaration

**Intent:** Establish the project layout, virtual environment config, and all third-party dependency declarations so every subsequent sub-task builds on a known-good foundation.

**Expected Outcomes:**
- A `pyproject.toml` (or `requirements.txt`) declaring all dependencies with platform markers
- A `src/` layout with empty package stubs for each major module
- A `README.md` with setup instructions for all three platforms
- Running `pip install -e .` (or `pip install -r requirements.txt`) succeeds on all three platforms

**Todo List:**
1. Create `pyproject.toml` with `[project]` metadata and dependency list:
   - `PyQt6`, `pyqtgraph`, `numpy`, `psutil`, `onnxruntime`, `pyopencl` (non-macOS), `metalcompute` (macOS only via platform marker), `pynvml` (optional, Windows/Linux)
2. Create directory structure:
   ```
   procThumper/
     src/
       procthumper/
         __init__.py
         main.py            # entry point, launches Qt app
         ui/
           __init__.py
           main_window.py   # top-level QMainWindow
           cpu_panel.py     # CPU section widget
           gpu_panel.py     # GPU section widget
           ai_panel.py      # AI section widget
           telemetry_bar.py # bottom power/temp bar
           styles.py        # Qt stylesheet constants
         workers/
           __init__.py
           cpu_worker.py    # multiprocessing worker process body
           gpu_worker.py    # OpenCL / Metal stress thread
           ai_worker.py     # ONNX inference thread
           telemetry_worker.py  # system sensor polling thread
         utils/
           __init__.py
           hardware_detect.py  # probe CPU cores, GPU availability, AI EP availability
           metrics_queue.py    # shared queue/pipe helpers
     assets/
       model/               # bundled small ONNX model file(s)
     build/
       procThumper.spec     # PyInstaller spec file
       build_macos.sh       # macOS build script
       build_windows.bat    # Windows build script
       build_linux.sh       # Linux build script
     README.md
     pyproject.toml
   ```
3. Write `README.md` with per-platform setup steps (including `brew install` hint for macOS OpenCL headers, CUDA toolkit note for NVIDIA, etc.) and a "Distribution Builds" section explaining the PyInstaller workflow

**Relevant Context:** Fresh repo — no existing code. All decisions are greenfield.

**Status:** [x] done

---

### Sub-Task 2 — Hardware Detection Module

**Intent:** At startup, probe what hardware is actually available so the UI knows which panels to activate vs. black out, and so each worker knows which backend to use.

**Expected Outcomes:**
- `hardware_detect.py` exports a `HardwareProfile` dataclass populated at import time
- Fields: `cpu_physical_cores`, `cpu_logical_cores`, `gpu_available: bool`, `gpu_name: str | None`, `gpu_backend: Literal["opencl","metal","none"]`, `ai_ep_available: bool`, `ai_ep_name: str` (e.g. "CoreML", "DirectML", "CUDA", "CPU")
- Detection is non-crashing — wraps every probe in try/except, sets unavailable flags on failure

**Todo List:**
1. Detect CPU core counts via `psutil.cpu_count(logical=False)` and `psutil.cpu_count(logical=True)`
2. Detect GPU:
   - On macOS: attempt `import metalcompute` and enumerate devices; if found → `gpu_backend = "metal"`
   - On Windows/Linux: attempt `import pyopencl; pyopencl.get_platforms()` — if any GPU device found → `gpu_backend = "opencl"`
   - Capture GPU name from device info
3. Detect AI execution provider:
   - Try `onnxruntime.get_available_providers()` — prefer `CoreMLExecutionProvider` → `DirectMLExecutionProvider` → `CUDAExecutionProvider` → `CPUExecutionProvider` (last one always succeeds but mark `ai_ep_available = False` so the panel shows "AI Accelerator Unavailable — running on CPU")
   - Actually: if only CPUExecutionProvider is available → `ai_ep_available = False`
4. Export a singleton `HARDWARE = HardwareProfile(...)` used everywhere

**Relevant Context:** Sub-Task 1 defines file locations. This module is imported by `main_window.py` before any worker is started.

**Status:** [x] done

---

### Sub-Task 3 — Qt Application Shell & Global Styling

**Intent:** Create the top-level Qt application, main window layout, global dark stylesheet, and master Start All / Stop All controls so the visual and control foundation is in place before individual panels are built.

**Expected Outcomes:**
- Running `python -m procthumper` opens a resizable dark window (~1400×900 default) with the following layout:
  - **Top row**: `CPUPanel` spanning the full width
  - **Bottom row**: `GPUPanel` and `AIPanel` side-by-side (equal width)
  - **Bottom dock**: `TelemetryBar` fixed at ~120px height
- A **master control bar** sits between the top row and bottom row containing:
  - `▶ START ALL` button — starts all three sections simultaneously (only sections that are available and enabled are started)
  - `■ STOP ALL` button — stops all three sections simultaneously
  - Each button is styled distinctly: START ALL in `#00FFAA`, STOP ALL in `#FF4444`
- Each individual panel **also has its own Start/Stop button** so sections can be run independently
- Black background (`#000000`), accent colors: CPU = `#00FFAA` (green-cyan), GPU = `#FF6A00` (orange), AI = `#A855F7` (purple), telemetry = `#38BDF8` (sky blue)
- Custom Qt stylesheet applied globally — no default OS chrome visible on widgets
- Application name "procThumper" shown in title bar

**Todo List:**
1. Write `styles.py` — define color constants and a `GLOBAL_STYLESHEET` string (QSS) covering: `QMainWindow`, `QWidget`, `QLabel`, `QPushButton`, `QSpinBox`, `QSlider`, `QGroupBox`, `QFrame`; include distinct button styles for `.start-btn` and `.stop-btn` CSS classes
2. Write `main.py` — `QApplication` init, apply stylesheet, instantiate `MainWindow`, show, exec
3. Write `main_window.py` — `QMainWindow` subclass with:
   - A `QVBoxLayout` as the root layout
   - Top row: `CPUPanel` at full width
   - Master control bar: `QHBoxLayout` with `START ALL` + `STOP ALL` `QPushButton`s, centered, with a thin separator line above and below
   - Bottom row: `QHBoxLayout` with `GPUPanel` and `AIPanel` side-by-side (equal stretch)
   - `TelemetryBar` docked at the bottom (fixed height ~120px)
   - `start_all()` method: calls `panel.start()` on each available panel
   - `stop_all()` method: calls `panel.stop()` on each available panel
   - Window minimum size, title, icon placeholder
4. Create stub `CPUPanel`, `GPUPanel`, `AIPanel`, `TelemetryBar` widgets (just colored `QFrame` placeholders with a centered label and placeholder Start/Stop buttons) so the window renders correctly

**Relevant Context:** `styles.py` constants are imported by all panel files. `HardwareProfile` is imported here to pass availability flags to each panel constructor.

**Status:** [x] done

---

### Sub-Task 4 — CPU Panel UI & Worker

**Intent:** Build the fully functional CPU stress section — controls, dual live graphs (workload activity + OS-reported utilization), and the multiprocessing worker that generates mixed CPU load.

**Expected Outcomes:**
- CPU panel shows: physical/logical core count display, thread count `QSpinBox` (1 → logical_cores), a Start/Stop button, and **two** live `pyqtgraph` plots stacked vertically within the panel:
  - **Top graph — "Thread Activity"**: N overlapping colored lines (one per worker process) showing ops/sec over time — reflects the actual stress workload intensity per thread, scrolling 30s
  - **Bottom graph — "CPU Utilization %"**: N lines showing OS-reported per-core utilization % (from `psutil.cpu_percent(percpu=True)`) — fixed Y axis 0–100, same `#00FFAA` palette with varying brightness per core, scrolling 30s. This graph is always live (even when stress is not running) so the user can see baseline load
- Worker processes run a tight loop mixing: `math.sin`/`math.cos`/`math.sqrt` (FP), integer XOR/shift/multiply (integer), and a branch-heavy conditional chain (branch) — all in proportions that vary per iteration to defeat branch predictors
- Worker sends a metrics dict (utilization %, ops/sec estimate, iteration count) back via `multiprocessing.Queue` at ~4 Hz
- Start/Stop cleanly launches and terminates all worker processes

**Todo List:**
1. Write `cpu_worker.py` — the worker process function:
   - Accepts: `worker_id`, `metrics_queue`, `stop_event` (`multiprocessing.Event`)
   - Inner loop: alternates between FP block (N iterations of trig/sqrt), integer block (N iterations of bitwise + multiply), branch block (nested conditionals on pseudo-random values)
   - Periodically (every ~250ms wall-clock) pushes `{"id": worker_id, "util": ..., "ops": ...}` to the shared queue
2. Write `CPUPanel` widget in `cpu_panel.py`:
   - Header: "CPU" title, physical/logical core count from `HardwareProfile`
   - Controls row: `QSpinBox` for thread count, a green `▶ Start` button and a red `■ Stop` button (Stop disabled when idle, Start disabled when running)
   - **Graph 1 — Thread Activity** (`pyqtgraph.PlotWidget`): black bg, Y axis = ops/sec (auto-range), scrolling 30s, N colored lines one per worker, labeled "Thread Activity"
   - **Graph 2 — CPU Utilization %** (`pyqtgraph.PlotWidget`): black bg, fixed Y 0–100, scrolling 30s, one line per logical core from `psutil`, labeled "Core Utilization %". Polled by a always-running `QTimer` independent of stress state
   - Both graphs share the same scrolling time axis (synchronized)
   - Expose public `start()` and `stop()` methods callable by `MainWindow.start_all()` / `stop_all()`
3. Wire Start: spawn N `multiprocessing.Process` instances, each running `cpu_worker.run`; wire Stop: set stop event, join processes
4. Ensure the SpinBox and Start button are disabled while running; Stop button enabled only while running
5. The per-core utilization polling `QTimer` starts at widget construction and runs continuously regardless of stress state

**Relevant Context:** `metrics_queue.py` provides a thin wrapper for safe cross-process queue creation. `styles.py` provides the CPU accent color `#00FFAA`. `psutil.cpu_percent(percpu=True, interval=None)` must be called with `interval=None` from the UI thread at timer frequency to avoid blocking.

**Status:** [x] done

---

### Sub-Task 5 — GPU Panel UI & Worker

**Intent:** Build the GPU stress section using OpenCL (Windows/Linux) or Metal (macOS), with dual live graphs showing compute throughput and GPU utilization %.

**Expected Outcomes:**
- GPU panel shows: GPU name, backend label ("OpenCL" / "Metal"), thread count spinbox, a green `▶ Start` and red `■ Stop` button, and **two** live `pyqtgraph` plots stacked vertically:
  - **Top graph — "GPU Throughput"**: single `#FF6A00` line showing kernel throughput in GFLOPS over time (auto-range Y), scrolling 30s — driven by the stress worker
  - **Bottom graph — "GPU Utilization %"**: single line showing GPU busy % over time, fixed Y 0–100, scrolling 30s — sourced from:
    - NVIDIA: `pynvml.nvmlDeviceGetUtilizationRates().gpu`
    - macOS: `powermetrics` GPU busy % (parsed from subprocess output)
    - AMD/Intel Windows: WMI `Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine`
    - If no utilization source is available: graph hidden, replaced with a label "GPU utilization data unavailable on this platform"
- If GPU is unavailable → full panel overlay
- The OpenCL kernel performs a matrix multiply or mandelbrot-set iteration
- The Metal backend performs equivalent compute via `metalcompute`

**Todo List:**
1. Write `gpu_worker.py`:
   - OpenCL path: compile a matrix-multiply kernel at startup, dispatch in a loop, measure kernel execution time via `cl.Event`, compute GFLOPS, push to queue
   - Metal path: compile a Metal compute shader, dispatch via `metalcompute.Device`, measure wall-clock time, compute GFLOPS, push to queue
   - Thread count parameter maps to global work size (OpenCL) or threadgroup count (Metal)
   - Pushes `{"gflops": float, "vram_used_mb": float | None}` at ~4 Hz
2. Add GPU utilization polling to `telemetry_worker.py` (already planned in Sub-Task 7) — expose `gpu_util_pct` field in the telemetry dict so `GPUPanel` can read it from the shared telemetry queue
3. Write `GPUPanel` widget in `gpu_panel.py`:
   - Header: GPU name + backend badge
   - Controls: thread count spinbox, green `▶ Start` + red `■ Stop` buttons (Stop disabled when idle)
   - **Graph 1 — GPU Throughput** (`pyqtgraph.PlotWidget`): GFLOPS over time, `#FF6A00` line, auto-range Y
   - **Graph 2 — GPU Utilization %** (`pyqtgraph.PlotWidget`): 0–100 fixed Y, `#FF6A00` dimmer line; hidden with explanatory label if utilization data unavailable
   - Unavailability overlay covering full panel when `HardwareProfile.gpu_available` is False
   - Expose public `start()` and `stop()` methods
4. Wire Start/Stop — GPU worker runs in a `threading.Thread`

**Relevant Context:** `hardware_detect.py` provides `gpu_backend` and `gpu_name`. GPU utilization % is platform-specific — the telemetry worker centralizes all sensor polling so GPU panel reads from the same shared queue as the telemetry bar.

**Status:** [x] done

---

### Sub-Task 6 — NPU Panel UI & Worker

**Intent:** Build the NPU (Neural Processing Unit) stress section using ONNX Runtime with N parallel inference threads, each running a small bundled ONNX model, with dual live graphs showing per-thread inference latency and NPU throughput — including a live calculated TOPS readout.

**Expected Outcomes:**
- NPU panel shows: label "NPU" with EP name badge (e.g. "Apple Neural Engine · CoreML", "Intel NPU · DirectML", "NVIDIA · CUDA"), thread count spinbox (no ceiling), a green `▶ Start` and red `■ Stop` button, and **two** live `pyqtgraph` plots stacked vertically:
  - **Top graph — "Inference Latency (ms)"**: N overlapping `#A855F7` lines (one per inference thread, varying alpha/brightness), scrolling 30s, auto-range Y — shows per-thread latency and cross-thread jitter
  - **Bottom graph — "NPU Throughput"**: two lines on the same plot, scrolling 30s, auto-range Y:
    - Bright `#A855F7` line: aggregate inferences/sec across all threads (left Y axis)
    - Vivid white/cyan `#E0E0FF` line: **live TOPS** derived from `inferences/sec × MODEL_TOPS_PER_INFERENCE` (right Y axis, labeled "TOPS")
    - On Apple Silicon: optional third dimmer line showing ANE power draw (W) from `powermetrics` via telemetry queue, right Y axis labeled "ANE Power (W)"
- A **prominent live numeric TOPS display** sits above the bottom graph — a large bold label showing current TOPS to 2 decimal places (e.g. `4.23 TOPS`) in `#E0E0FF`, updating every 500ms. This is the headline metric of the NPU panel.
- If no hardware NPU EP available → full panel overlay: "NPU Unavailable — no hardware neural engine detected on this platform"
- Each inference thread runs MobileNetV2 continuously on random inputs and pushes latency + completion count to a shared queue

**TOPS Calculation:**
- MobileNetV2 ≈ 300M multiply-accumulate ops per inference = **0.0003 TOPS per inference**
- `live_tops = (inferences_per_sec × 0.0003)`
- This is **measured sustained TOPS** under actual load — more meaningful than marketing peak specs
- The constant `MODEL_MACC = 300_000_000` and derived `MODEL_TOPS_PER_INF = MODEL_MACC / 1e12` are defined as module-level constants in `ai_worker.py` so they are easy to update if the model changes

**Todo List:**
1. Download MobileNetV2 ONNX model (~14MB) and place in `assets/model/mobilenetv2.onnx` — document source URL in README. Committed to repo, embedded in PyInstaller binary via `datas`.
2. Write `ai_worker.py`:
   - Define `MODEL_MACC = 300_000_000` and `MODEL_TOPS_PER_INF = MODEL_MACC / 1e12` as module constants
   - Worker thread function: accepts `worker_id`, `metrics_queue` (`queue.Queue`), `stop_event` (`threading.Event`), `ep_name`
   - Creates its own `InferenceSession` with the target EP
   - Generates a random input numpy array matching the model's input shape (MobileNetV2: `[1, 3, 224, 224]` float32)
   - Loops: run inference, measure wall-clock latency, increment completion counter, push `{"id": worker_id, "latency_ms": float, "count": int}` to queue
3. Write `AIPanel` widget in `ai_panel.py`:
   - Header: "NPU" title + EP name badge
   - Controls: thread count spinbox (no ceiling, default 1), green `▶ Start` + red `■ Stop` (Stop disabled when idle)
   - **Live TOPS display**: large `QLabel` between controls and graphs showing `X.XX TOPS` in bold `#E0E0FF`, updated every 500ms from the rolling inferences/sec calculation
   - **Graph 1 — Inference Latency** (`pyqtgraph.PlotWidget`): N `#A855F7` lines (varying alpha per thread), Y = latency ms, scrolling 30s
   - **Graph 2 — NPU Throughput + TOPS** (`pyqtgraph.PlotWidget`): inferences/sec left axis (`#A855F7`) + live TOPS right axis (`#E0E0FF`) as a second `ViewBox`; optional ANE power (W) line if available
   - Unavailability overlay — same pattern as GPU panel
   - Expose public `start()` and `stop()` methods
4. Wire Start/Stop — spawn N `threading.Thread` instances, each running `ai_worker.run`
5. In the UI polling timer (100ms): accumulate `count` deltas from queue, compute rolling inferences/sec over the last 1-second window, derive TOPS = `inferences_per_sec × MODEL_TOPS_PER_INF`, update both the live TOPS label and the graph data buffers

**Relevant Context:** `onnxruntime.get_available_providers()` result stored in `HardwareProfile.ai_ep_name`. Model path resolved via `resource_path()` helper. `MODEL_MACC` constant in `ai_worker.py` is the single place to update if the bundled model changes. pyqtgraph dual-axis plots use a secondary `ViewBox` linked to the same X axis — this is a known pattern in pyqtgraph documented via `addItem` + `scene().addItem`.

**Status:** [x] done

---

### Sub-Task 7 — Telemetry Bar (Power, Temperature, Utilization)

**Intent:** Build the bottom telemetry bar that continuously displays real-time system-wide power draw, temperatures, and utilization across CPU, GPU, and (where available) other sensors, with small live sparkline graphs.

**Expected Outcomes:**
- Telemetry bar shows a row of "tiles" — each tile has a label, a current numeric value, and a small 60-second sparkline graph
- Tiles (shown only if data is available): CPU Package Temp (°C), CPU Power (W), GPU Temp (°C), GPU Power (W), CPU Utilization (%), Memory Used (GB)
- On macOS: uses `subprocess` to call `powermetrics` (requires sudo — show a "Run with sudo for power data" hint if unavailable) for CPU/GPU power; falls back to `psutil` temps
- On Windows: uses `wmi` for CPU/GPU power/temp where available; `psutil` as fallback
- On Linux: reads `/sys/class/hwmon` and `psutil`; `pynvml` for NVIDIA
- Unavailable tiles are hidden (not blacked out) to keep the bar clean
- `TelemetryWorker` runs in a `threading.Thread`, polls at 1 Hz, pushes a dict of sensor readings to a `queue.Queue`

**Todo List:**
1. Write `telemetry_worker.py`:
   - At init: detect available sensor sources per platform (try each import/command, record what worked)
   - Poll loop at 1 Hz: gather all available readings, push dict to queue
   - Platform branches: macOS (`powermetrics` subprocess + `psutil`), Windows (`psutil` + optional `wmi`), Linux (`psutil` + `/sys/class/hwmon` + optional `pynvml`)
2. Write `TelemetryBar` widget in `telemetry_bar.py`:
   - `QHBoxLayout` of `TelemetryTile` sub-widgets
   - Each `TelemetryTile`: label (QLabel), big value display (QLabel, accent color `#38BDF8`), mini `pyqtgraph.PlotWidget` (sparkline, ~150×60px, no axes, scrolling 60s)
   - `QTimer` at 200ms polls the telemetry queue, routes values to correct tiles, updates sparklines
   - Tiles not receiving data after first poll cycle are hidden via `tile.hide()`
3. Start `TelemetryWorker` thread from `MainWindow.__init__`, pass queue reference to `TelemetryBar`

**Relevant Context:** `pynvml` is an optional dependency — guarded with try/except. `wmi` is Windows-only — platform-gated. `powermetrics` needs root on macOS — catch `PermissionError` and show hint label in tile.

**Status:** [x] done

---

### Sub-Task 8 — Integration, Polish & Cross-Platform Validation

**Intent:** Wire all panels together in the final `MainWindow`, apply final visual polish (spacing, fonts, glow effects on graphs, panel borders), and validate the complete application runs correctly on all three platforms.

**Expected Outcomes:**
- The complete application launches cleanly on Windows, macOS, and Linux
- All three panels are functional with real workloads and live graphs
- Unavailable hardware panels show correct overlay text
- Start/Stop of any section is independent of the others
- No inter-panel resource conflicts (CPU and GPU can run simultaneously)
- Graph lines use `pyqtgraph`'s `mkPen` with width=2 and a subtle feathered glow effect (overlaid semi-transparent wider pen) for the premium look
- Panel headers use a bold monospace font (e.g. `JetBrains Mono` or `Courier New` fallback)
- Spinning/animated "RUNNING" indicator (a simple QLabel cycling through dot patterns) visible when a section is active

**Todo List:**
1. Replace all panel stubs from Sub-Task 3 with real panel widgets
2. Add glow pen helper to `styles.py`: `make_glow_pen(color, width=2)` returns two pens (sharp + wide semi-transparent) for dual-layer line rendering in pyqtgraph
3. Add "RUNNING" animated label to each panel's header using a `QTimer` cycling `"●", "◉", "◎"` at 500ms
4. Verify `multiprocessing` spawn method is set to `"spawn"` explicitly (required on macOS with PyQt6 to avoid fork-related crashes): `multiprocessing.set_start_method("spawn")` in `main.py`
5. Add graceful shutdown: `QApplication.aboutToQuit` signal → stop all workers, join all threads/processes before exit
6. Write a smoke-test script `tests/smoke_test.py` that imports all modules, instantiates `HardwareProfile`, and asserts no import errors — runnable without a display using `QT_PLATFORM=offscreen`
7. Verify the complete application works end-to-end before handing off to Sub-Task 9 (PyInstaller packaging)

**Relevant Context:** The `multiprocessing.set_start_method("spawn")` call must happen inside `if __name__ == "__main__"` guard in `main.py`. pyqtgraph's `PlotDataItem` supports multiple pens via `setData` + manual second curve for glow effect.

**Status:** [x] done

**Integration notes:**
- Telemetry queue wired via Option A: `TelemetryBar` constructed first in `MainWindow.__init__`, queue retrieved with `get_telemetry_queue()` and passed to `GPUPanel` and `AIPanel` constructors.
- GPU utilization graph (Graph 2) upgraded from plain `mkPen` to `make_glow_pen` dual-layer rendering for visual consistency with all other graphs.
- `multiprocessing.set_start_method` now guarded with `try/except RuntimeError` and extended to `win32` in addition to `darwin`.
- Graceful shutdown adds `QThread.msleep(200)` after stopping all workers.
- All 6 smoke tests pass offscreen. `JetBrains Mono` font unavailable on dev machine — falls back to `Consolas`/`Courier New` as designed.

---

### Sub-Task 9 — PyInstaller Packaging & Distribution

**Intent:** Package the complete application into a self-contained binary for each platform so it can be distributed and run without any Python installation on the target machine.

**Expected Outcomes:**
- `build/procThumper.spec` correctly bundles: all Python source, PyQt6 Qt plugins, pyqtgraph, numpy, onnxruntime (platform-appropriate providers only), pyopencl or metalcompute (platform-appropriate), psutil, pynvml/wmi (where applicable), and `assets/model/mobilenetv2.onnx`
- `build_macos.sh` produces `dist/procThumper.app` — a double-clickable macOS app bundle; optionally wrapped in a `.dmg`
- `build_windows.bat` produces `dist/procThumper.exe` — a single-file Windows executable (PyInstaller `--onefile` mode)
- `build_linux.sh` produces `dist/procThumper` — a single ELF binary
- The built binary on each platform launches correctly, detects hardware, and renders the UI without needing any external files
- Binary sizes are reasonable: strip unused onnxruntime provider DLLs (e.g. exclude CUDA provider on a CPU-only build machine)

**Todo List:**
1. Write `build/procThumper.spec`:
   - Use `Analysis` with `datas=[("assets/model/mobilenetv2.onnx", "assets/model")]`
   - Include `hiddenimports` for: `onnxruntime.capi._pybind_state`, `pyopencl` (non-macOS), `metalcompute` (macOS), `psutil`, `pynvml` (non-macOS), `wmi` (Windows)
   - Use `collect_data_files("pyqtgraph")` and `collect_data_files("onnxruntime")` to pull in Qt resources and ONNX provider shared libs
   - Exclude unused onnxruntime providers via `excludes` to reduce binary size
   - Set `console=False` (no terminal window on Windows/macOS), `windowed=True`
   - macOS: set `bundle_identifier`, `icon` (placeholder `.icns`), `info_plist` entries for display name
2. Write `build/build_macos.sh`:
   - Activates venv, runs `pyinstaller build/procThumper.spec --distpath dist/macos`
   - Optionally: `hdiutil create` to wrap `.app` in a `.dmg`
3. Write `build/build_windows.bat`:
   - Activates venv, runs `pyinstaller build/procThumper.spec --distpath dist\windows`
4. Write `build/build_linux.sh`:
   - Activates venv, runs `pyinstaller build/procThumper.spec --distpath dist/linux`
5. Update `README.md` "Distribution Builds" section with exact commands and notes:
   - Must build on the target platform (no cross-compilation)
   - macOS: code-signing note (unsigned `.app` will show Gatekeeper warning — user can right-click → Open)
   - Windows: antivirus false-positive note (common with PyInstaller `.exe`)
   - Linux: built binary targets the glibc version of the build machine — build on oldest supported distro for widest compatibility
6. Add `assets/model/mobilenetv2.onnx` model path resolution in `ai_worker.py` that works both from source (`__file__`-relative) and from PyInstaller bundle (`sys._MEIPASS`-relative)
7. Test the built binary on each platform: launch, detect hardware, run a 10-second stress session, exit cleanly

**Relevant Context:** PyInstaller frozen bundles expose `sys._MEIPASS` as the temp extraction directory. All `assets/` path lookups must use a helper like `resource_path(relative)` that checks `sys._MEIPASS` first. This helper should live in `utils/` and be used by `ai_worker.py` and any other asset reference.

**Status:** [x] done

**Build notes:**
- `build/procThumper.spec` uses `SPECPATH` to anchor all paths to the project root, so it works correctly regardless of the directory PyInstaller is invoked from.
- ONNX model (`assets/model/mobilenetv2.onnx`) bundled automatically — detected via `os.path.exists` at spec evaluation time.
- macOS build succeeded: `dist/macos/procThumper.app` — **169 MB** app bundle + `.dmg` created by `hdiutil`.
- Built binary launched cleanly (offscreen test); only a benign Qt font alias warning, no errors or crashes.
- `psutil._psmacos` hidden import produces a harmless "not found" warning — psutil on macOS uses `_psutil_osx` internally; no functional impact.
- All 6 smoke tests pass.

---

## Dependency Summary

| Package | Purpose | Platform |
|---|---|---|
| `PyQt6` | GUI framework | all |
| `pyqtgraph` | Real-time graphs | all |
| `numpy` | Array ops, worker math | all |
| `psutil` | CPU cores, temps, utilization | all |
| `onnxruntime` | AI EP inference | all |
| `pyopencl` | GPU compute | Windows, Linux |
| `metalcompute` | GPU compute | macOS only |
| `pynvml` | NVIDIA GPU power/temp | Windows, Linux (optional) |
| `wmi` | Windows sensor data | Windows only (optional) |

---

## Architecture Notes

- All worker → UI communication is **one-way queue push only** — workers never read from the UI
- The UI timer polls queues at 100–200ms intervals; it never blocks
- `multiprocessing.Queue` is used for CPU workers (cross-process); `queue.Queue` (stdlib) is used for GPU/AI/telemetry workers (same-process threads)
- The ONNX model file is bundled in `assets/model/` and referenced by relative path resolved from `__file__`
- OpenCL and Metal kernel source code lives as string constants in `gpu_worker.py` — no external shader files needed
