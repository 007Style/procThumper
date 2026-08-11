"""GPU stress worker — runs in a ``threading.Thread``.

OpenCL path (Windows/Linux): compiles a matrix-multiply kernel, dispatches
it in a loop, measures wall-clock time, and computes GFLOPS.

Metal path (macOS): compiles a Metal compute shader via ``metalcompute``,
dispatches work, measures wall-clock time, and computes GFLOPS.

Pushes ``{"gflops": float}`` to the metrics queue at approximately 4-10 Hz.
"""

from __future__ import annotations

import queue as stdlib_queue
import threading
import time
from array import array
from typing import Any

# ── OpenCL kernel source (matrix multiply, 1-D thread indexing) ─────────────
OPENCL_KERNEL_SRC = """
__kernel void stress_kernel(
    __global const float* a,
    __global const float* b,
    __global float* c,
    int N)
{
    int id  = get_global_id(0);
    int row = id / N;
    int col = id % N;
    if (row >= N || col >= N) return;
    float sum = 0.0f;
    for (int k = 0; k < N; k++) {
        sum += a[row * N + k] * b[k * N + col];
    }
    c[row * N + col] = sum;
}
"""

# ── Metal shader source (matrix multiply, 1-D thread indexing) ──────────────
METAL_SHADER_SRC = """
#include <metal_stdlib>
using namespace metal;

kernel void stress_kernel(
    device const float* a [[buffer(0)]],
    device const float* b [[buffer(1)]],
    device float* c       [[buffer(2)]],
    constant int& N       [[buffer(3)]],
    uint id [[thread_position_in_grid]])
{
    int row = id / N;
    int col = id % N;
    float sum = 0.0f;
    for (int k = 0; k < N; k++) {
        sum += a[row * N + k] * b[k * N + col];
    }
    c[row * N + col] = sum;
}
"""

# Matrix dimension: 256×256 → ~33 M FLOPs/dispatch, sub-millisecond on GPU
MATRIX_N = 256


# ── Metal runner ─────────────────────────────────────────────────────────────

def _run_metal(
    thread_count: int,
    metrics_queue: stdlib_queue.Queue,
    stop_event: threading.Event,
) -> None:
    try:
        import metalcompute as mc  # type: ignore[import-untyped]
        import numpy as np
    except ImportError as exc:
        metrics_queue.put_nowait({"error": f"metalcompute not available: {exc}"})
        return

    N = MATRIX_N
    dev = mc.Device()

    try:
        fn = dev.kernel(METAL_SHADER_SRC).function("stress_kernel")
    except Exception as exc:  # noqa: BLE001
        metrics_queue.put_nowait({"error": f"Metal kernel compile failed: {exc}"})
        return

    np.random.seed(42)
    a_np = np.random.rand(N * N).astype(np.float32)
    b_np = np.random.rand(N * N).astype(np.float32)
    c_buf = dev.buffer(N * N * 4)          # Metal-managed output buffer
    n_val = array("i", [N])                # int32 scalar constant

    flops_per_dispatch = 2.0 * N ** 3     # multiply-add pairs

    # Warmup dispatch (first call pays compile/JIT overhead)
    try:
        fn(N * N, a_np, b_np, c_buf, n_val)
    except Exception:  # noqa: BLE001
        pass

    while not stop_event.is_set():
        t0 = time.monotonic()

        dispatches = max(1, thread_count)
        for _ in range(dispatches):
            fn(N * N, a_np, b_np, c_buf, n_val)

        elapsed = time.monotonic() - t0
        gflops = (flops_per_dispatch * dispatches / elapsed) / 1e9

        try:
            metrics_queue.put_nowait({"gflops": gflops})
        except Exception:  # noqa: BLE001
            pass

        time.sleep(0.05)


# ── OpenCL runner ─────────────────────────────────────────────────────────────

def _run_opencl(
    thread_count: int,
    metrics_queue: stdlib_queue.Queue,
    stop_event: threading.Event,
) -> None:
    try:
        import numpy as np
        import pyopencl as cl  # type: ignore[import-untyped]
    except ImportError as exc:
        metrics_queue.put_nowait({"error": f"pyopencl not available: {exc}"})
        return

    # Select first available GPU device
    ctx = None
    try:
        for plat in cl.get_platforms():
            devices = plat.get_devices(device_type=cl.device_type.GPU)
            if devices:
                ctx = cl.Context([devices[0]])
                break
    except Exception:  # noqa: BLE001
        pass

    if ctx is None:
        try:
            ctx = cl.create_some_context(interactive=False)
        except Exception as exc:  # noqa: BLE001
            metrics_queue.put_nowait({"error": f"OpenCL context failed: {exc}"})
            return

    cl_queue = cl.CommandQueue(ctx)
    try:
        program = cl.Program(ctx, OPENCL_KERNEL_SRC).build()
    except Exception as exc:  # noqa: BLE001
        metrics_queue.put_nowait({"error": f"OpenCL compile failed: {exc}"})
        return

    N = MATRIX_N
    mf = cl.mem_flags
    np.random.seed(42)
    a_np = np.random.rand(N * N).astype(np.float32)
    b_np = np.random.rand(N * N).astype(np.float32)
    c_np = np.zeros(N * N, dtype=np.float32)

    a_buf = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=a_np)
    b_buf = cl.Buffer(ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=b_np)
    c_buf = cl.Buffer(ctx, mf.WRITE_ONLY, c_np.nbytes)

    flops_per_dispatch = 2.0 * N ** 3

    while not stop_event.is_set():
        t0 = time.monotonic()

        dispatches = max(1, thread_count)
        events = []
        for _ in range(dispatches):
            ev = program.stress_kernel(
                cl_queue, (N * N,), None,
                a_buf, b_buf, c_buf, np.int32(N),
            )
            events.append(ev)
        for ev in events:
            ev.wait()

        elapsed = time.monotonic() - t0
        gflops = (flops_per_dispatch * dispatches / elapsed) / 1e9

        try:
            metrics_queue.put_nowait({"gflops": gflops})
        except Exception:  # noqa: BLE001
            pass

        time.sleep(0.05)


# ── Public entry point ────────────────────────────────────────────────────────

def run(
    backend: str,
    thread_count: int,
    metrics_queue: "stdlib_queue.Queue[dict[str, Any]]",
    stop_event: threading.Event,
) -> None:
    """Entry point called from GPUPanel — dispatches to the correct backend.

    Parameters
    ----------
    backend:
        ``"metal"`` or ``"opencl"``.
    thread_count:
        Number of parallel kernel dispatches per loop iteration.
    metrics_queue:
        Thread-safe queue for pushing ``{"gflops": float}`` dicts to the UI.
    stop_event:
        Set by the UI to signal this worker to exit.
    """
    try:
        if backend == "metal":
            _run_metal(thread_count, metrics_queue, stop_event)
        elif backend == "opencl":
            _run_opencl(thread_count, metrics_queue, stop_event)
        else:
            metrics_queue.put_nowait({"error": f"Unknown backend: {backend!r}"})
    except Exception as exc:  # noqa: BLE001
        try:
            metrics_queue.put_nowait({"error": str(exc)})
        except Exception:  # noqa: BLE001
            pass
