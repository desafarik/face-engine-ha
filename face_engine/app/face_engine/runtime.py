"""Выбор устройства для ONNX Runtime: видеокарта (CUDA или DirectML), если она есть и быстрее, иначе CPU.

device:  auto — видеокарта, если она заметно быстрее процессора, иначе CPU
         gpu  — видеокарта при любой скорости (если не запустилась — всё равно CPU)
         cpu  — только процессор
gpu_id:  auto — самая производительная видеокарта (дискретная, а не встроенная); число — конкретная
"""

from __future__ import annotations

import contextlib
import io
import logging
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort

logger = logging.getLogger(__name__)

CPU = "CPUExecutionProvider"
GPU_PROVIDERS = [("CUDAExecutionProvider", "CUDA"), ("DmlExecutionProvider", "DirectML")]


def _options(provider: str) -> ort.SessionOptions:
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    # Не держать потоки в активном ожидании между кадрами: на сервере Home Assistant
    # это впустую грузило бы процессор на 100% каждого ядра.
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
    if provider == "DmlExecutionProvider":  # требования DirectML
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    return opts


def _provider_options(provider: str, gpu_id) -> dict:
    if str(gpu_id).lower() != "auto":
        return {"device_id": int(gpu_id)}
    if provider == "DmlExecutionProvider":
        # Без этого DirectML берёт видеокарту №0 — на ноутбуках это обычно встроенная Intel,
        # которая не быстрее процессора и при первом запуске ~30 с компилирует шейдеры.
        return {"performance_preference": "high_performance", "device_filter": "gpu"}
    return {"device_id": 0}


def _session(path: Path, provider: str, options: dict | None = None) -> ort.InferenceSession:
    """Создать сессию строго на указанном устройстве; при неудаче — исключение (без тихого отката)."""
    providers = [(provider, options)] if options else [provider]
    # ONNX Runtime при ошибке сам печатает «EP Error» и откатывается на CPU — глушим и проверяем сами.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        sess = ort.InferenceSession(str(path), sess_options=_options(provider), providers=providers + [CPU])
    if sess.get_providers()[0] != provider:
        raise RuntimeError(f"{provider} {options or ''} недоступен")
    return sess


def _bench(sess: ort.InferenceSession, runs: int = 3) -> float:
    inp = sess.get_inputs()[0]
    shape = [d if isinstance(d, int) and d > 0 else 1 for d in inp.shape]
    if len(shape) == 4 and not isinstance(inp.shape[2], int):  # детектор с динамическим размером входа
        shape[2] = shape[3] = 640
    feed = {inp.name: np.random.rand(*shape).astype(np.float32)}
    sess.run(None, feed)  # прогрев: первый запуск на видеокарте всегда медленный
    t = time.perf_counter()
    for _ in range(runs):
        sess.run(None, feed)
    return (time.perf_counter() - t) / runs * 1000


def create_sessions(det_path: Path, rec_path: Path, device: str = "auto", gpu_id="auto"):
    """Вернуть (сессия детектора, сессия распознавания, подпись устройства)."""
    device = str(device).lower()
    if device != "cpu":
        gpu = next(((p, label) for p, label in GPU_PROVIDERS if p in ort.get_available_providers()), None)
        if gpu is None:
            logger.info("Видеокарта недоступна (нет onnxruntime-directml / onnxruntime-gpu) — работаю на CPU")
        else:
            provider, label = gpu
            opts = _provider_options(provider, gpu_id)
            name = f"{label}" + (f" #{gpu_id}" if str(gpu_id).lower() != "auto" else "")
            try:
                rec = _session(rec_path, provider, opts)
                gpu_ms = _bench(rec)
                use_gpu = device == "gpu"
                if not use_gpu:
                    cpu_ms = _bench(_session(rec_path, CPU))
                    use_gpu = gpu_ms < cpu_ms * 0.7
                    logger.info("Распознавание лица: %s %.0f мс, CPU %.0f мс", name, gpu_ms, cpu_ms)
                if use_gpu:
                    det = _session(det_path, provider, opts)
                    _bench(det, runs=1)
                    return det, rec, f"GPU ({name})"
                logger.info("Видеокарта не быстрее процессора — работаю на CPU")
            except Exception as e:
                logger.warning("Видеокарта не запустилась (%s) — работаю на CPU", e)

    return _session(det_path, CPU), _session(rec_path, CPU), "CPU"
