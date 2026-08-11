"""AI / NPU inference stress worker — runs in a ``threading.Thread``.

Each thread creates its own ``onnxruntime.InferenceSession`` for the
bundled MobileNetV2 ONNX model, runs inference continuously on random
inputs, and pushes latency + completion-count metrics to a shared queue.

Module-level constants
----------------------
MODEL_MACC
    Multiply-accumulate operations per MobileNetV2 inference (~300 M).
MODEL_TOPS_PER_INF
    TOPS contributed by a single inference (``MODEL_MACC / 1e12``).
"""

from __future__ import annotations

import queue as stdlib_queue
import threading
import time
from typing import Any
import numpy as np

# ---------------------------------------------------------------------------
# Model constants — update here if the bundled ONNX model changes
# ---------------------------------------------------------------------------

#: Multiply-accumulate operations per MobileNetV2 inference
MODEL_MACC: int = 300_000_000

#: TOPS per single inference (used by AIPanel to compute live TOPS)
MODEL_TOPS_PER_INF: float = MODEL_MACC / 1e12

MODEL_INPUT_SHAPE = (1, 3, 224, 224)   # NCHW float32
MODEL_INPUT_NAME = "input"              # MobileNetV2 ONNX input name — verify at runtime


def _get_model_path() -> str:
    from procthumper.utils import resource_path
    return resource_path("assets/model/mobilenetv2.onnx")


def run(
    worker_id: int,
    ep_name: str,
    metrics_queue: stdlib_queue.Queue[dict[str, Any]],
    stop_event: threading.Event,
) -> None:
    """NPU inference worker thread.

    Creates its own InferenceSession, runs continuous inference on random inputs,
    measures per-inference latency, pushes metrics to queue.

    Pushes: {"id": worker_id, "latency_ms": float, "count": int}
    Count is cumulative total inferences completed by this worker.
    """
    try:
        import onnxruntime as ort

        model_path = _get_model_path()

        # Map short ep_name to full provider name
        EP_MAP = {
            "CoreML": "CoreMLExecutionProvider",
            "DirectML": "DirectMLExecutionProvider",
            "CUDA": "CUDAExecutionProvider",
            "ROCM": "ROCMExecutionProvider",
            "CPU": "CPUExecutionProvider",
        }
        providers = [EP_MAP.get(ep_name, "CPUExecutionProvider")]

        # Create session — use IntraOpNumThreads=1 so each thread gets its own execution
        sess_options = ort.SessionOptions()
        sess_options.intra_op_num_threads = 1
        sess_options.inter_op_num_threads = 1
        sess_options.log_severity_level = 3  # suppress ONNX Runtime logs

        session = ort.InferenceSession(model_path, sess_options=sess_options, providers=providers)

        # Get actual input name from model
        input_name = session.get_inputs()[0].name

        # Pre-allocate random input (same tensor reused every inference — maximises throughput)
        rng = np.random.default_rng(seed=worker_id)
        input_data = rng.standard_normal(MODEL_INPUT_SHAPE).astype(np.float32)
        feed = {input_name: input_data}

        total_count = 0
        report_interval = 0.25  # seconds
        last_report = time.monotonic()

        # Warmup — first inference is slow due to JIT/model loading
        session.run(None, feed)

        while not stop_event.is_set():
            t0 = time.monotonic()
            session.run(None, feed)
            latency_ms = (time.monotonic() - t0) * 1000.0
            total_count += 1

            now = time.monotonic()
            if now - last_report >= report_interval:
                try:
                    metrics_queue.put_nowait({
                        "id": worker_id,
                        "latency_ms": latency_ms,
                        "count": total_count
                    })
                except Exception:
                    pass
                last_report = now

    except Exception as e:
        try:
            metrics_queue.put_nowait({"id": worker_id, "error": str(e)})
        except Exception:
            pass
