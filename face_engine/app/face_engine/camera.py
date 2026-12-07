"""Захват видео в отдельном потоке: веб-камера, RTSP или видеофайл. Хранит только свежий кадр."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time

import cv2
import numpy as np

from .config import mask_source

logger = logging.getLogger(__name__)


class Camera(threading.Thread):
    def __init__(self, name: str, source: int | str, rtsp_transport: str = "tcp",
                 width: int | None = None, height: int | None = None, loop_files: bool = True):
        super().__init__(name=f"camera-{name}", daemon=True)
        self.cam_name = name
        self.source = source
        self.rtsp_transport = rtsp_transport
        self.width, self.height = width, height
        self.loop_files = loop_files
        self.connected = False
        self.finished = False  # видеофайл закончился (если loop_files=False)
        self.fps = 0.0
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._cond = threading.Condition()
        self.on_frame = None  # вызывается с каждым новым кадром (буфер кадров конвейера)
        self._stop_event = threading.Event()

    @property
    def is_file(self) -> bool:
        return isinstance(self.source, str) and not self.source.lower().startswith(("rtsp://", "rtmp://", "http://", "https://"))

    def _open(self) -> cv2.VideoCapture:
        if isinstance(self.source, int):
            backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
            cap = cv2.VideoCapture(self.source, backend)
            if self.width and self.height:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        else:
            if str(self.source).lower().startswith("rtsp://"):
                os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{self.rtsp_transport}"
            cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def run(self) -> None:
        delay = 1.0
        file_fps = None
        while not self._stop_event.is_set():
            cap = self._open()
            if not cap.isOpened():
                logger.warning("[%s] Не удалось открыть %s, повтор через %.0f с", self.cam_name, mask_source(self.source), delay)
                self._stop_event.wait(delay)
                delay = min(delay * 2, 30.0)
                continue
            logger.info("[%s] Подключено: %s", self.cam_name, mask_source(self.source))
            self.connected, delay = True, 1.0
            if self.is_file:
                file_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            t0, n = time.time(), 0
            while not self._stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                with self._cond:
                    self._frame, self._seq = frame, self._seq + 1
                    self._cond.notify_all()
                hook = self.on_frame
                if hook is not None:
                    hook(frame)
                n += 1
                if time.time() - t0 >= 2.0:
                    self.fps, t0, n = n / (time.time() - t0), time.time(), 0
                if file_fps:  # видеофайл читаем в реальном темпе, а не мгновенно
                    time.sleep(1.0 / file_fps)
            cap.release()
            self.connected = False
            if self.is_file and not self.loop_files:
                self.finished = True
                with self._cond:
                    self._cond.notify_all()
                return
            if not self._stop_event.is_set() and not self.is_file:
                logger.warning("[%s] Поток прервался, переподключение…", self.cam_name)
                self._stop_event.wait(delay)

    def read(self, after_seq: int = 0, timeout: float = 1.0) -> tuple[int, np.ndarray | None]:
        """Дождаться кадра новее after_seq. Возвращает (seq, кадр) или (after_seq, None) по таймауту."""
        with self._cond:
            self._cond.wait_for(lambda: self._seq > after_seq or self.finished or self._stop_event.is_set(), timeout)
            if self._seq > after_seq and self._frame is not None:
                return self._seq, self._frame
            return after_seq, None

    def stop(self) -> None:
        self._stop_event.set()
        with self._cond:
            self._cond.notify_all()
