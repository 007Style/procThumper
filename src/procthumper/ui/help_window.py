"""Help window — full description of how procThumper works."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# ── Help content (rich HTML) ──────────────────────────────────────────────

_HELP_HTML = """
<html>
<head>
<style>
  body {
    background-color: #000000;
    color: #E0E0E0;
    font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;
    font-size: 13px;
    line-height: 1.7;
    margin: 0; padding: 0;
  }
  h1 { color: #00FFAA; font-size: 20px; margin-bottom: 2px; }
  h2 { font-size: 15px; margin-top: 18px; margin-bottom: 4px; }
  h2.cpu  { color: #00FFAA; }
  h2.gpu  { color: #FF6A00; }
  h2.npu  { color: #A855F7; }
  h2.tel  { color: #38BDF8; }
  h2.port { color: #FFDD00; }
  code {
    background: #111111;
    border: 1px solid #222222;
    border-radius: 3px;
    padding: 1px 5px;
    font-size: 12px;
    color: #88FFCC;
  }
  .badge {
    display: inline-block;
    padding: 1px 7px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: bold;
    margin-right: 4px;
  }
  .dim { color: #666666; font-size: 11px; }
  .note {
    border-left: 3px solid #1a1a2e;
    padding-left: 10px;
    color: #9ca3af;
    margin: 6px 0;
  }
  hr { border: none; border-top: 1px solid #1a1a2e; margin: 14px 0; }
  a { color: #38BDF8; text-decoration: none; }
</style>
</head>
<body>

<h1>&#9889; procThumper — How It Works</h1>
<p class="dim">Your friendly neighbourhood hardware torture device.<br>
Runs on Windows, macOS, and Linux — one codebase, one executable, infinite pain for your CPU.</p>

<hr>

<!-- ══════════════════ CPU SECTION ══════════════════ -->
<h2 class="cpu">&#9632;&#9632;&#9632; CPU STRESS ENGINE</h2>

<p>
When you hit <b style="color:#00FFAA">▶ Start</b> in the CPU panel, procThumper forks one
<b>independent OS process</b> per thread using Python's <code>multiprocessing</code> module
with the <code>spawn</code> start method (required for safety on macOS and Windows).
Each worker process runs a tight, <b>GIL-free</b> loop that cycles through three distinct
workload phases — ensuring the CPU can never just coast in a single mode:
</p>

<p>
<b style="color:#00FFAA">Phase 1 — Floating-Point Hell</b><br>
Every iteration computes <code>sin(x) * cos(x) + sqrt(|x| + ε)</code> using a 64-bit
LCG (Linear Congruential Generator) to produce pseudo-random inputs. Trig and square-root
instructions are slow, non-pipelined, and hit the FPU hard. On modern out-of-order cores
this keeps the execution units genuinely busy.
</p>

<p>
<b style="color:#00FFAA">Phase 2 — Integer Blizzard</b><br>
XOR, arithmetic shift, and multiply operations on 16-bit values packed from the same
LCG stream. These are fast per-instruction but the dependency chains between iterations
cause pipeline stalls that defeat branch predictors and keep issue slots saturated.
</p>

<p>
<b style="color:#00FFAA">Phase 3 — Branch Predictor Torture</b><br>
A lookup with four branches (<code>v &lt; 64</code>, <code>&lt; 128</code>, <code>&lt; 192</code>,
else) fed from the pseudo-random stream. The random distribution means the predictor is right
roughly 25% of the time — a worst-case misprediction rate that flushes the pipeline constantly.
</p>

<p>
Every ~250 ms each worker reports its ops/sec count back to the GUI via a
<code>multiprocessing.Queue</code>. The UI displays the result auto-scaled to
<b>OPS → KOPS → MOPS → GOPS → TOPS</b> so the number is always readable.
</p>

<p class="note">
📊 <b>Thread Activity graph</b> shows ops/sec per worker over the last 30 seconds with a
dual-layer glow effect. <b>Core Utilization graph</b> samples <code>psutil.cpu_percent(percpu=True)</code>
every 200 ms to show per-logical-core utilisation independently of the stress workers.
</p>

<hr>

<!-- ══════════════════ GPU SECTION ══════════════════ -->
<h2 class="gpu">&#9632;&#9632;&#9632; GPU COMPUTE ENGINE</h2>

<p>
The GPU panel dispatches parallel compute kernels to your graphics card using the
platform's native backend. procThumper auto-detects and selects the right one:
</p>

<p>
<span class="badge" style="background:#1a0d00; color:#FF6A00; border:1px solid #FF6A00;">macOS</span>
<b style="color:#FF6A00">Metal Compute</b> — uses Apple's <code>metalcompute</code> Python
binding to dispatch a <code>float32</code> matrix-multiply kernel directly to the
Metal GPU command queue. No driver overhead, no translation layer.
</p>

<p>
<span class="badge" style="background:#001a00; color:#00FF88; border:1px solid #00FF88;">Linux</span>
<span class="badge" style="background:#001020; color:#38BDF8; border:1px solid #38BDF8;">Windows</span>
<b style="color:#FF6A00">OpenCL</b> — uses <code>pyopencl</code> to select the first
available GPU platform and run a SGEMM (single-precision general matrix multiply) kernel.
Works with NVIDIA, AMD, and Intel GPUs.
</p>

<p>
The kernel multiplies two <b>1024×1024</b> <code>float32</code> matrices. That's
<code>2 × 1024³ ≈ 2.15 × 10⁹</code> floating-point multiply-accumulate operations per
dispatch, which translates directly into the <b>GFLOPS</b> number you see on the graph.
Multiple concurrent dispatches are sent in the configurable dispatch loop to keep the
GPU command queue saturated.
</p>

<p class="note">
📊 <b>GPU Throughput graph</b> plots sustained GFLOPS over time.
<b>GPU Utilization graph</b> reads from the telemetry subsystem (NVML on NVIDIA, system
metrics on other platforms) — if the platform doesn't expose utilization data, the
graph gracefully shows a "data unavailable" message instead of crashing.
</p>

<hr>

<!-- ══════════════════ NPU / AI SECTION ══════════════════ -->
<h2 class="npu">&#9632;&#9632;&#9632; NPU / AI INFERENCE ENGINE</h2>

<p>
The NPU panel runs real AI inference using <b>ONNX Runtime</b> with a pretrained
<b>MobileNetV2</b> image-classification model bundled with the app. MobileNetV2 was
chosen deliberately: it is a well-known industry benchmark model, small enough to
run at high frequency, but non-trivial enough to stress the neural engine.
</p>

<p>
Each inference processes a <b>1×3×224×224</b> random <code>float32</code> tensor
(simulating a 224×224 RGB image) and produces a 1000-class probability distribution.
ONNX Runtime automatically selects the best execution provider available:
</p>

<p>
<span class="badge" style="background:#1a0022; color:#A855F7; border:1px solid #A855F7;">macOS ANE</span>
<code>CoreMLExecutionProvider</code> — routes ops to Apple's Neural Engine, achieving
genuinely TOPS-class throughput on Apple Silicon.
</p>

<p>
<span class="badge" style="background:#001020; color:#38BDF8; border:1px solid #38BDF8;">CUDA</span>
<code>CUDAExecutionProvider</code> — uses NVIDIA GPU CUDA cores for inference.
</p>

<p>
<span class="badge" style="background:#0d0d0d; color:#888888; border:1px solid #444444;">CPU fallback</span>
<code>CPUExecutionProvider</code> — when no hardware neural engine is available,
ONNX Runtime falls back to highly optimised SIMD CPU execution (AVX2/AVX-512).
Even this path exercises the CPU in a completely different workload profile from
the CPU stress engine above — matrix multiply, activation functions, depth-wise
convolutions.
</p>

<p>
MobileNetV2 requires approximately <b>0.3 GFLOPS per inference</b>. The reported TOPS
figure is <code>inferences/sec × 0.3 × 10⁻³</code> TOPS. Multiple threads run
independent inference sessions, each with its own ONNX Runtime session object,
to maximise hardware utilisation.
</p>

<p class="note">
📊 <b>Inference Latency graph</b> shows per-thread latency in milliseconds — lower is
better. <b>Throughput &amp; TOPS graph</b> plots sustained inferences/sec on the left
axis and derived TOPS on the right axis simultaneously. The large TOPS display at the
top updates in real time.
</p>

<hr>

<!-- ══════════════════ TELEMETRY BAR ══════════════════ -->
<h2 class="tel">&#9632;&#9632;&#9632; TELEMETRY BAR</h2>

<p>
The bar across the bottom of the window is a live system health dashboard that polls
independent of the stress engines, so you can watch your system's vital signs even
when nothing is running:
</p>

<p>
&#9679; <b style="color:#38BDF8">CPU %</b> — overall system CPU utilisation via <code>psutil</code>.<br>
&#9679; <b style="color:#38BDF8">RAM</b> — used / total physical memory.<br>
&#9679; <b style="color:#38BDF8">CPU Temp</b> — reported by <code>psutil.sensors_temperatures()</code>
where available (Linux/Windows; macOS hides this from user-space).<br>
&#9679; <b style="color:#38BDF8">GPU Util</b> — via NVML on NVIDIA GPUs, <code>metal_performance_shaders</code>
on Apple Silicon, or platform GPU counters where accessible.<br>
&#9679; <b style="color:#38BDF8">GPU Temp</b> — GPU junction/die temperature where reported.<br>
&#9679; <b style="color:#38BDF8">GPU VRAM</b> — video memory used / total.
</p>

<p class="note">
The telemetry worker runs in a daemon <b>thread</b> (not a process) so it shares the
same address space as the UI, making it fast and low-overhead. It pushes updates to
a shared <code>queue.Queue</code> which the GPU panel and telemetry bar drain independently.
</p>

<hr>

<!-- ══════════════════ PORTABILITY ══════════════════ -->
<h2 class="port">&#9632;&#9632;&#9632; RUNS EVERYWHERE — SERIOUSLY</h2>

<p>
procThumper was designed from the ground up to be a <b>true cross-platform</b> tool.
One spec file. One codebase. Three platforms.
</p>

<p>
<span class="badge" style="background:#001a00; color:#00FF88; border:1px solid #00FF88;">🐧 Linux</span>
Build with <code>bash build/build_linux.sh</code>. Ships as a single self-contained
executable. GPU via OpenCL (NVIDIA/AMD/Intel). NVML telemetry on NVIDIA cards.
</p>

<p>
<span class="badge" style="background:#001020; color:#38BDF8; border:1px solid #38BDF8;">🪟 Windows</span>
Build with <code>build\build_windows.bat</code>. GPU via OpenCL or CUDA.
NVML + WMI for telemetry. Ships as a standalone <code>.exe</code> — no Python needed.
</p>

<p>
<span class="badge" style="background:#1a0d00; color:#FF6A00; border:1px solid #FF6A00;">🍎 macOS</span>
Build with <code>bash build/build_macos.sh</code>. Ships as a signed <code>.app</code>
bundle inside a <code>.dmg</code>. Metal GPU backend. CoreML / ANE inference.
</p>

<p>
The build system uses <b>PyInstaller 6</b> to freeze all Python dependencies,
<b>Qt libraries</b>, and the <b>MobileNetV2 ONNX model</b> into one portable artifact.
End users need zero dependencies — not even Python.
</p>

<hr>

<p class="dim" style="text-align:center;">
procThumper v1.0.0 &nbsp;·&nbsp; MIT License &nbsp;·&nbsp;
<a href="mailto:daneyand@ibm.com">daneyand@ibm.com</a>
</p>

</body>
</html>
"""


# ── Help dialog ────────────────────────────────────────────────────────────

class HelpWindow(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("procThumper — Help")
        self.resize(720, 640)
        self.setMinimumSize(560, 400)
        self.setStyleSheet("""
            QDialog, QScrollArea, QWidget {
                background-color: #000000;
                color: #E0E0E0;
                font-family: 'JetBrains Mono', 'Consolas', 'Courier New', monospace;
            }
            QScrollBar:vertical {
                background: #0a0a0a;
                width: 8px;
                border-radius: 4px;
            }
            QScrollBar::handle:vertical {
                background: #333333;
                border-radius: 4px;
                min-height: 20px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QPushButton {
                background-color: #111111;
                border: 1px solid #333333;
                border-radius: 4px;
                padding: 6px 24px;
                color: #E0E0E0;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #1a1a1a; border-color: #555555; }
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 12)
        root.setSpacing(8)

        # Scrollable text area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(scroll.Shape.NoFrame)

        content = QLabel()
        content.setTextFormat(Qt.TextFormat.RichText)
        content.setText(_HELP_HTML)
        content.setWordWrap(True)
        content.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        content.setContentsMargins(24, 16, 24, 16)
        content.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        content.setOpenExternalLinks(True)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # Close button
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        btn_row.addSpacing(16)
        root.addLayout(btn_row)
