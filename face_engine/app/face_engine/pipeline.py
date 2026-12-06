"""Обработка одной камеры в своём потоке: кадр → лица → трекинг → распознавание → разметка."""

from __future__ import annotations

import logging
import threading
import time

import numpy as np

from .analyzer import FaceAnalyzer
from .camera import Camera
from .database import FaceDatabase
from .draw import annotate, placeholder
from .events import EventBus
from .recognizer import Recognizer
from .tracker import Tracker

logger = logging.getLogger(__name__)


class CameraPipeline(threading.Thread):
    def __init__(self, camera: Camera, analyzer: FaceAnalyzer, db: FaceDatabase, events: EventBus, cfg: dict):
        super().__init__(name=f"pipeline-{camera.cam_name}", daemon=True)
        self.camera = camera
        self.analyzer = analyzer
        self.tracker = Tracker(max_age=float(cfg["recognition"]["track_max_age"]))
        self.recognizer = Recognizer(db, events, cfg, camera.cam_name)
        self.period = 1.0 / max(0.1, float(cfg["processing"]["process_fps"]))
        self.draw = bool(cfg["display"]["show_window"])
        self.view: np.ndarray = placeholder(f"{camera.cam_name}: подключение…")
        self.proc_fps = 0.0
        self.last_ms = 0.0
        self.frames_processed = 0
        self._stop_event = threading.Event()

    def run(self) -> None:
        seq, next_t = 0, 0.0
        t0, n = time.time(), 0
        while not self._stop_event.is_set():
            wait = next_t - time.time()
            if wait > 0:
                self._stop_event.wait(wait)
            seq, frame = self.camera.read(seq, timeout=1.0)
            if frame is None:
                if self.camera.finished:
                    break
                if not self.camera.connected:
                    self.view = placeholder(f"{self.camera.cam_name}: нет сигнала, переподключение…")
                continue
            start = time.time()
            try:
                self.view = self.process(frame)
            except Exception:
                logger.exception("[%s] Ошибка обработки кадра", self.camera.cam_name)
                next_t = start + self.period
                continue
            # Интервал берётся после обработки: process() может его поменять (ускоренный режим).
            next_t = start + self.period
            self.last_ms = (time.time() - start) * 1000
            self.frames_processed += 1
            n += 1
            if time.time() - t0 >= 2.0:
                self.proc_fps, t0, n = n / (time.time() - t0), time.time(), 0

    def process(self, frame: np.ndarray) -> np.ndarray:
        now = time.time()
        faces = self.analyzer.analyze(frame)
        tracks, _lost = self.tracker.update([f.bbox for f in faces], now)

        items = []
        for face, track in zip(faces, tracks):
            if face.embedding is not None:
                self.recognizer.observe(track, face, frame, now)
            if self.draw:
                items.append(self._label(face, track))

        if not self.draw:
            return self.view
        header = (f"{self.camera.cam_name} | {self.analyzer.device} | камера {self.camera.fps:.0f} к/с, "
                  f"анализ {self.proc_fps:.1f} к/с, "
                  f"{self.last_ms:.0f} мс | лиц: {len(faces)}")
        return annotate(frame, items, header)

    @staticmethod
    def _label(face, track) -> dict:
        ident = track.identity
        sub = f"поворот {face.yaw:+.0f}°"
        if ident is None or ident.state == "pending":
            text, style = "определяю…", "pending"
        else:
            text = ident.name or "?"
            if ident.similarity > 0:
                text += f"  {ident.similarity:.2f}"
            style = "known" if ident.state == "known" else "unknown"
        if not face.usable:
            sub = f"не сравнивается: {face.reason}"
            if ident is None or ident.state == "pending":
                style = "poor"
        return {"bbox": face.bbox, "text": text, "sub": sub, "style": style}

    def stop(self) -> None:
        self._stop_event.set()
