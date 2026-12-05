"""Выравнивание лица по 5 точкам и эмбеддинг ArcFace (ONNX, 512 чисел, L2-нормирован)."""

from __future__ import annotations

import threading

import cv2
import numpy as np
import onnxruntime as ort

# Эталонное положение 5 точек для кропа 112×112, на котором обучен ArcFace.
ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


def _umeyama(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Подобие (поворот + масштаб + сдвиг), переводящее src в dst. Возвращает матрицу 2×3."""
    src = src.astype(np.float64)
    dst = dst.astype(np.float64)
    n, dim = src.shape
    src_mean, dst_mean = src.mean(0), dst.mean(0)
    src_d, dst_d = src - src_mean, dst - dst_mean
    a = dst_d.T @ src_d / n
    d = np.ones(dim)
    if np.linalg.det(a) < 0:
        d[-1] = -1
    u, s, vt = np.linalg.svd(a)
    rot = u @ np.diag(d) @ vt
    var = src_d.var(0).sum()
    scale = (s @ d) / var if var > 0 else 1.0
    m = np.zeros((2, 3))
    m[:, :2] = rot * scale
    m[:, 2] = dst_mean - scale * (rot @ src_mean)
    return m


def norm_crop(img: np.ndarray, kps: np.ndarray, size: int = 112) -> np.ndarray:
    m = _umeyama(kps, ARCFACE_DST * (size / 112.0))
    return cv2.warpAffine(img, m, (size, size), borderValue=0.0)


class ArcFace:
    def __init__(self, session: ort.InferenceSession):
        self.session = session
        self._lock = threading.Lock()
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        self.size = int(inp.shape[2]) if isinstance(inp.shape[2], int) else 112
        self.fixed_batch = isinstance(inp.shape[0], int)

    def embed(self, crops: list[np.ndarray]) -> np.ndarray:
        if not crops:
            return np.zeros((0, 512), np.float32)
        if self.fixed_batch and len(crops) > 1:
            return np.vstack([self.embed([c]) for c in crops])
        blob = cv2.dnn.blobFromImages(crops, 1.0 / 127.5, (self.size, self.size), (127.5, 127.5, 127.5), swapRB=True)
        with self._lock:
            out = self.session.run(None, {self.input_name: blob})[0].astype(np.float32)
        out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-12
        return out
