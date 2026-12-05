"""Анализ кадра: детекция → оценка качества → выравнивание → эмбеддинг."""

from __future__ import annotations

import logging
import math
import threading
from dataclasses import dataclass

import cv2
import numpy as np

from .detector import SCRFD
from .embedder import ArcFace, norm_crop
from .models import ensure_models
from .runtime import create_sessions

logger = logging.getLogger(__name__)


@dataclass
class Face:
    bbox: np.ndarray  # x1, y1, x2, y2
    score: float
    kps: np.ndarray  # 5×2
    yaw: float = 0.0
    roll: float = 0.0
    blur: float = 0.0
    quality: float = 0.0  # 0…1, сводная оценка для выбора лучшего кадра
    usable: bool = False  # проходит пороги качества — можно сравнивать
    reason: str = ""  # почему не прошло
    crop: np.ndarray | None = None  # выровненное лицо 112×112
    embedding: np.ndarray | None = None

    @property
    def width(self) -> float:
        return float(self.bbox[2] - self.bbox[0])


def estimate_pose(kps: np.ndarray) -> tuple[float, float]:
    """Грубая оценка поворота головы по 5 точкам: (yaw, roll) в градусах."""
    le, re, nose = kps[0], kps[1], kps[2]
    eye_vec = re - le
    eye_dist = float(np.linalg.norm(eye_vec)) + 1e-6
    roll = math.atan2(float(eye_vec[1]), float(eye_vec[0]))
    off = nose - (le + re) / 2
    x = off[0] * math.cos(-roll) - off[1] * math.sin(-roll)
    # Нос выступает примерно на 0.6 межглазного расстояния → смещение ≈ 0.6·tg(yaw).
    yaw = math.degrees(math.atan((x / eye_dist) / 0.6))
    return yaw, math.degrees(roll)


class FaceAnalyzer:
    def __init__(self, models_cfg: dict, quality_cfg: dict):
        self._det_path, self._rec_path = ensure_models(models_cfg["pack"], models_cfg["dir"])
        self._det_size = int(models_cfg.get("det_size", 640))
        self.q = quality_cfg
        det, rec, self.device = create_sessions(
            self._det_path, self._rec_path, models_cfg.get("device", "auto"), models_cfg.get("gpu_id", "auto")
        )
        self._build(det, rec)
        logger.info("Устройство: %s", self.device)

    def _build(self, det, rec) -> None:
        self.detector = SCRFD(det, det_size=self._det_size)
        self.embedder = ArcFace(rec)
        # Одна блокировка на обе модели: несколько камер не должны запускать нейросети одновременно
        # (DirectML от этого падает, на CPU параллельность всё равно съедается потоками ONNX Runtime).
        self.embedder._lock = self.detector._lock

    def _fallback_to_cpu(self, error: Exception) -> None:
        """Видеокарта отвалилась во время работы — пересоздать модели на процессоре."""
        with self._switch_lock:
            if self.device == "CPU":
                raise error
            logger.warning("Ошибка на видеокарте (%s) — переключаюсь на CPU", error)
            det, rec, self.device = create_sessions(self._det_path, self._rec_path, "cpu")
            self._build(det, rec)

    _switch_lock = threading.Lock()

    def detect(self, frame: np.ndarray) -> list[Face]:
        try:
            dets, kps = self.detector.detect(frame, thresh=0.5)
        except Exception as e:
            self._fallback_to_cpu(e)
            dets, kps = self.detector.detect(frame, thresh=0.5)
        faces = []
        for d, k in zip(dets, kps):
            yaw, roll = estimate_pose(k)
            faces.append(Face(bbox=d[:4].copy(), score=float(d[4]), kps=k, yaw=yaw, roll=roll))
        return faces

    def assess(self, frame: np.ndarray, face: Face, quality: dict | None = None) -> Face:
        """Выровнять лицо и проверить, годится ли оно для сравнения. quality — свои пороги вместо общих
        (например, ночью, когда картинка с ИК-подсветкой мягче)."""
        face.crop = norm_crop(frame, face.kps, self.embedder.size)
        gray = cv2.cvtColor(face.crop, cv2.COLOR_BGR2GRAY)
        face.blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())

        size_q = min(1.0, face.width / 112.0)
        pose_q = max(0.0, math.cos(math.radians(face.yaw)))
        blur_q = min(1.0, face.blur / 100.0)
        face.quality = face.score * size_q * pose_q * (0.5 + 0.5 * blur_q)

        q = quality or self.q
        if face.width < q["min_face_size"]:
            face.reason = "мелкое"
        elif face.score < q["min_det_score"]:
            face.reason = "неуверенная детекция"
        elif abs(face.yaw) > q["max_yaw"]:
            face.reason = "поворот"
        elif face.blur < q["min_blur"]:
            face.reason = "размыто"
        else:
            face.reason = ""
        face.usable = not face.reason
        return face

    def embed(self, faces: list[Face]) -> None:
        todo = [f for f in faces if f.crop is not None]
        if not todo:
            return
        try:
            vecs = self.embedder.embed([f.crop for f in todo])
        except Exception as e:
            self._fallback_to_cpu(e)
            vecs = self.embedder.embed([f.crop for f in todo])
        for f, v in zip(todo, vecs):
            f.embedding = v

    def analyze(self, frame: np.ndarray, only_usable: bool = True, quality: dict | None = None) -> list[Face]:
        faces = self.detect(frame)
        for f in faces:
            self.assess(frame, f, quality)
        self.embed([f for f in faces if f.usable or not only_usable])
        return faces
