"""Распознавание для Home Assistant: видеопотоки по запросу, кто сейчас в кадре, события.

Home Assistant присылает список нужных потоков (PUT /api/streams), дополнение запускает и
останавливает их сам. Поток бывает трёх видов:
    server — камера из config.yaml движка (например, веб-камера ноутбука);
    url    — RTSP/HTTP-адрес, который дополнение открывает само;
    push   — кадры присылает Home Assistant (камеры без видеопотока).
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import deque
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from face_engine.analyzer import FaceAnalyzer
from face_engine.camera import Camera
from face_engine.config import mask_source, parse_source
from face_engine.database import FaceDatabase
from face_engine.draw import _font, annotate, placeholder
from face_engine.imgio import expand_crop, imread
from face_engine.events import EventBus, console_handler, jsonl_handler
from face_engine.pipeline import CameraPipeline

from .visits import VisitLog

logger = logging.getLogger(__name__)

SHEET_TILE = 140      # px: размер фото одного человека на общей картинке
SHEET_COLUMNS = 6
SHEET_MAX = 60        # больше людей на одну картинку не помещаем


def natural_key(name: str) -> list:
    """unknown_2 раньше unknown_10: числа в имени сравниваются как числа."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def person_order(p: dict) -> tuple:
    """Порядок людей в списках: сначала знакомые по алфавиту, потом незнакомцы по номеру."""
    return bool(p["is_unknown"]), natural_key(p["name"])


VISIT_PHOTO_SIDE = 360  # фото лица для истории визитов — не больше 360 px по стороне
VISIT_PHOTO_BETTER = 1.1  # заменять фото визита, только если новый кадр лица заметно лучше
PENDING_MIN_HITS = 2  # лицо «определяю…» попадает в статистику, если видно хотя бы на 2 кадрах анализа
UNNAMED = -1  # незнакомец, когда запоминание незнакомцев (unknowns.enabled) выключено
STREAM_ID_RE = re.compile(r"^[a-z0-9_]{1,64}$")
URL_SCHEMES = ("rtsp://", "rtsps://", "rtmp://", "http://", "https://")


class PushSource:
    """Источник кадров, которые присылает Home Assistant. Повторяет интерфейс Camera."""

    is_file = False
    finished = False

    def __init__(self, name: str):
        self.cam_name = name
        self.source = "push"
        self.fps = 0.0
        self._frame: np.ndarray | None = None
        self._seq = 0
        self._last = 0.0
        self._cond = threading.Condition()
        self._stopped = False
        self._t0, self._n = time.time(), 0
        self.on_frame = None  # как у Camera: каждый новый кадр — в буфер конвейера

    @property
    def connected(self) -> bool:
        return time.time() - self._last < 10

    def start(self) -> None:
        pass

    def push(self, frame: np.ndarray) -> None:
        with self._cond:
            self._frame, self._seq, self._last = frame, self._seq + 1, time.time()
            self._cond.notify_all()
        hook = self.on_frame
        if hook is not None:
            hook(frame)
        self._n += 1
        if time.time() - self._t0 >= 5:
            self.fps, self._t0, self._n = self._n / (time.time() - self._t0), time.time(), 0

    def read(self, after_seq: int = 0, timeout: float = 1.0) -> tuple[int, np.ndarray | None]:
        with self._cond:
            self._cond.wait_for(lambda: self._seq > after_seq or self._stopped, timeout)
            if self._seq > after_seq and self._frame is not None:
                return self._seq, self._frame
            return after_seq, None

    def stop(self) -> None:
        self._stopped = True
        with self._cond:
            self._cond.notify_all()


MOTION_WIDTH = 160        # кадр для поиска движения уменьшается до этой ширины — это почти бесплатно
MOTION_PIXEL_DIFF = 25    # насколько должна измениться яркость точки (0–255), чтобы считать её изменившейся
MOTION_MIN_AREA = 0.004   # доля изменившихся точек кадра, с которой считается, что есть движение (0,4 %)
MOTION_HOLD = 4.0         # с: столько анализировать после последнего движения
FACE_HOLD = 5.0           # с: столько анализировать после последнего найденного лица (человек стоит неподвижно)

BURST_MAX_SECONDS = 8.0   # разбирать запись не дольше 8 с на одно лицо (например, человек стоит боком и лицо не годится)
# Разбор записи: пока есть лицо «определяю…», кадры из зоны копятся в очередь и анализируются все по
# порядку, даже если человек уже ушёл, — а не только тот, что успели взять из прямого эфира.
REPLAY_FPS = 5.0          # сколько кадров в секунду класть в очередь
REPLAY_SECONDS = 6.0      # очередь не длиннее 6 с (при 1080p и зоне 70×80 % — около 100 МБ памяти)
PREROLL_SECONDS = 1.0     # пока идёт анализ, держать про запас последнюю секунду: кадры, пришедшие, пока
                          # анализировался первый кадр с лицом, тоже попадут в разбор
TRACK_MEMORY_FRAMES = 3.5  # сколько интервалов анализа лицо помнится без обнаружения (не меньше track_max_age)
NIGHT_COLOR_SHARE = 0.01  # доля «цветных» точек, ниже которой кадр считается чёрно-белым (ИК-подсветка)
NIGHT_SWITCH_AFTER = 10.0 # с: столько кадр должен оставаться ч/б (или цветным), чтобы переключить режим
NIGHT_BLUR_FACTOR = 0.6   # ночью порог резкости мягче: картинка с ИК-подсветкой всегда менее чёткая


def color_level(frame: np.ndarray) -> float:
    """Доля заметно цветных точек кадра. Ровный оттенок всей картинки (у некоторых камер ИК-кадр
    розоватый или зеленоватый) вычитается, поэтому у ч/б картинки результат около нуля даже с оттенком,
    а у дневной — заметно больше, даже если в кадре в основном серые стены."""
    small = cv2.resize(frame, (96, 54), interpolation=cv2.INTER_AREA).astype(np.float32)
    b, g, r = small[..., 0], small[..., 1], small[..., 2]
    bg, gr = b - g, g - r
    chroma = np.abs(bg - np.median(bg)) + np.abs(gr - np.median(gr))
    # Пересвеченные и совсем тёмные точки не учитываем: там оттенок искажается и даёт ложный «цвет».
    valid = (small.max(axis=2) < 240) & (small.min(axis=2) > 15)
    if valid.mean() < 0.05:
        return 0.0
    return float((chroma[valid] > 20).mean())


class NightDetector:
    """Ночь = камера перешла на ИК-подсветку и картинка стала чёрно-белой. С задержкой, чтобы не мигало."""

    def __init__(self) -> None:
        self.night = False
        self.level = 0.0
        self._since: float | None = None  # с какого момента кадр противоречит текущему режиму

    def update(self, frame: np.ndarray, now: float) -> bool:
        if frame.ndim != 3 or frame.shape[2] != 3:
            return self.night
        self.level = color_level(frame)
        looks_night = self.level < NIGHT_COLOR_SHARE
        if looks_night == self.night:
            self._since = None
        elif self._since is None:
            self._since = now
        elif now - self._since >= NIGHT_SWITCH_AFTER:
            self.night, self._since = looks_night, None
        return self.night


def parse_zone(raw) -> tuple[float, float, float, float] | None:
    """Зона анализа: [лево, верх, право, низ] в долях кадра (0–1). None — весь кадр."""
    if raw in (None, "", []):
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        raise ValueError("зона — это четыре числа [лево, верх, право, низ] от 0 до 1")
    try:
        x1, y1, x2, y2 = (float(v) for v in raw)
    except (TypeError, ValueError):
        raise ValueError("зона — это четыре числа [лево, верх, право, низ] от 0 до 1") from None
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise ValueError("зона: нужно 0 ≤ лево < право ≤ 1 и 0 ≤ верх < низ ≤ 1")
    if (x2 - x1) * (y2 - y1) < 0.01:
        raise ValueError("зона слишком маленькая (меньше 1 % кадра)")
    if (x1, y1, x2, y2) == (0, 0, 1, 1):
        return None
    return round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)


class MotionGate:
    """Дешёвый детектор движения: разница с плавно обновляемым фоном на уменьшенном сером кадре."""

    def __init__(self) -> None:
        self._bg: np.ndarray | None = None
        self.level = 0.0  # доля изменившихся точек в последнем кадре

    def check(self, frame: np.ndarray) -> bool:
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (MOTION_WIDTH, max(1, int(h * MOTION_WIDTH / w))), interpolation=cv2.INTER_AREA)
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)
        if self._bg is None or self._bg.shape != gray.shape:
            self._bg = gray.astype(np.float32)
            return True
        diff = cv2.absdiff(gray, cv2.convertScaleAbs(self._bg))
        cv2.accumulateWeighted(gray, self._bg, 0.3)
        self.level = float((diff > MOTION_PIXEL_DIFF).mean())
        return self.level >= MOTION_MIN_AREA


class StreamPipeline(CameraPipeline):
    """Конвейер движка + учёт, кто сейчас в кадре, и разметка кадра по запросу (а не на каждом кадре)."""

    def __init__(self, camera, analyzer, db, events, cfg):
        super().__init__(camera, analyzer, db, events, cfg)
        self._cfg = cfg  # общий словарь настроек: переключатель «только при движении» действует сразу
        # При редком анализе (на приставке 1 кадр/с) между кадрами проходит секунда и больше: лицо
        # должно «помниться» дольше, а человек успевает сдвинуться дальше. Иначе один кадр без
        # найденного лица сбрасывает голосование, и надпись «определяю…» висит долго.
        self.tracker.max_age = max(self.tracker.max_age, TRACK_MEMORY_FRAMES * self.period)
        self.tracker.reach = max(1.0, 1.0 + self.period)
        self._base_period = self.period
        self._burst_start: dict[int, float] = {}  # id трека → когда лицо появилось неопознанным
        self.burst = False
        self._gate = MotionGate()
        self._night = NightDetector()
        self.night = False
        self.zone: tuple[float, float, float, float] | None = None  # анализировать только эту часть кадра
        self._active_until = 0.0  # анализировать до этого времени (было движение)
        self._woken_until = 0.0   # «разбудили» из Home Assistant (например, звонок в домофон)
        self._last_face = 0.0
        self.analyzing = True
        self.analyze_ms = 0.0
        self.analyze_fps = 0.0  # сколько кадров в секунду реально прошло через нейросети
        self._fps_t0, self._fps_n = time.time(), 0
        self._frame_ts = 0.0  # когда пришёл последний кадр от камеры
        self._present: dict[int, dict] = {}
        self._tracks_log: dict[int, dict] = {}  # трек → кто это (None — ещё «определяю…»), для статистики
        self._track_photos: dict[int, dict] = {}  # трек → лучший кадр его лица (для истории визитов)
        self._photo_seq = 0
        self._present_lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._items: list[dict] = []
        self._n_faces = 0
        self.seq = 0
        self._frame_cond = threading.Condition()
        # Очередь кадров для разбора записи: (когда пришёл, кадр зоны, зона в координатах кадра)
        self._buf: deque = deque(maxlen=int(REPLAY_FPS * REPLAY_SECONDS))
        self._buf_cond = threading.Condition()
        self._recording = False
        self._current_ts = 0.0  # когда пришёл кадр, который сейчас анализируется в прямом эфире
        self._last_kept = 0.0
        self._live: np.ndarray | None = None  # последний кадр от камеры (для показа при разборе)
        self.replay_lag = 0.0  # на сколько секунд разбор отстаёт от прямого эфира
        camera.on_frame = self._on_frame

    def _on_frame(self, frame: np.ndarray) -> None:
        """Вызывается потоком камеры с каждым кадром. Во время разбора — кладёт кадр зоны в очередь."""
        now = time.time()
        self._frame_ts, self._live = now, frame
        if not (self._recording or self.analyzing) or now - self._last_kept < 1.0 / REPLAY_FPS:
            return
        box = self._zone_box(frame)
        crop = frame if box is None else frame[box[1]:box[3], box[0]:box[2]].copy()  # без лишнего кадра целиком
        with self._buf_cond:
            self._buf.append((now, crop, box))
            self._last_kept = now
            if not self._recording:  # запас: только последняя секунда
                while self._buf and now - self._buf[0][0] > PREROLL_SECONDS:
                    self._buf.popleft()
            self._buf_cond.notify_all()

    def _set_recording(self, on: bool) -> None:
        with self._buf_cond:
            if on != self._recording:
                self._recording = on
                if on:  # разбор начинается с кадров, пришедших после уже проанализированного
                    while self._buf and self._buf[0][0] <= self._current_ts:
                        self._buf.popleft()
                else:
                    self._buf.clear()
                    # Разбор отставал от прямого эфира: следующий кадр будет на replay_lag секунд «позже».
                    # Сдвигаем треки, иначе трекер решит, что лица пропали, и заведёт их заново —
                    # одно и то же лицо снова «определяю…», снова разбор и лишний визит.
                    for t in self.tracker.tracks:
                        t.last_seen += self.replay_lag
                    self.replay_lag = 0.0
                self._buf_cond.notify_all()

    def _next_buffered(self, timeout: float):
        """Следующий кадр из очереди; None — разбор закончен (или кадров пока нет)."""
        with self._buf_cond:
            if self._recording and not self._buf:
                self._buf_cond.wait_for(lambda: self._buf or not self._recording or self._stop_event.is_set(), timeout)
            return self._buf.popleft() if self._buf else None

    def run(self) -> None:
        seq, next_t = 0, 0.0
        t0, n = time.time(), 0
        while not self._stop_event.is_set():
            if self._recording:  # разбор записи: кадры по порядку и без пауз
                item = self._next_buffered(timeout=1.0)
                if item is None:
                    if not self.camera.connected:
                        self._set_recording(False)
                    continue
                job = lambda it=item: self.process_buffered(*it)  # noqa: E731
            else:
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
                self._current_ts = time.time()
                job = lambda f=frame: self.process(f)  # noqa: E731
            start = time.time()
            try:
                self.view = job()
            except Exception:
                logger.exception("[%s] Ошибка обработки кадра", self.camera.cam_name)
                self._set_recording(False)
            next_t = start + self.period
            self.last_ms = (time.time() - start) * 1000
            self.frames_processed += 1
            n += 1
            if time.time() - t0 >= 2.0:
                self.proc_fps, t0, n = n / (time.time() - t0), time.time(), 0

    def stop(self) -> None:
        super().stop()
        self._set_recording(False)

    def wake(self, seconds: float) -> None:
        """Анализировать каждый кадр следующие seconds секунд, даже без движения."""
        self._woken_until = max(self._woken_until, time.time() + seconds)

    def _zone_box(self, frame: np.ndarray) -> tuple[int, int, int, int] | None:
        if self.zone is None:
            return None
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = self.zone
        return int(x1 * w), int(y1 * h), max(int(x2 * w), int(x1 * w) + 1), max(int(y2 * h), int(y1 * h) + 1)

    def _quality(self) -> dict | None:
        """Ночью — мягче порог резкости, остальные пороги те же."""
        if not self.night:
            return None
        q = dict(self._cfg["quality"])
        q["min_blur"] = q["min_blur"] * NIGHT_BLUR_FACTOR
        return q

    def _should_analyze(self, frame: np.ndarray, now: float) -> bool:
        if self._gate.check(frame):
            self._active_until = now + MOTION_HOLD
        if not self._cfg["motion"]["only"]:
            return True
        return now < self._active_until or now < self._woken_until or now - self._last_face < FACE_HOLD

    def _count_analysis(self, now: float, analyzed: bool) -> None:
        self._fps_n += int(analyzed)
        if now - self._fps_t0 >= 2.0:
            self.analyze_fps, self._fps_t0, self._fps_n = self._fps_n / (now - self._fps_t0), now, 0

    def process(self, frame: np.ndarray) -> np.ndarray:
        """Кадр из прямого эфира."""
        now = time.time()
        self.night = self._night.update(frame, now)
        self.recognizer.night = self.night
        box = self._zone_box(frame)
        region = frame if box is None else frame[box[1]:box[3], box[0]:box[2]]
        self.analyzing = self._should_analyze(region, now)
        self._count_analysis(now, self.analyzing)
        if not self.analyzing:  # пусто и тихо — нейросети не запускаем, только показываем кадр
            self._set_burst(False)
            with self._frame_cond:
                self._frame, self._items, self._n_faces = frame, [], 0
                self.seq += 1
                self._frame_cond.notify_all()
            return self.view
        return self._analyze(frame, region, box, now)

    def process_buffered(self, ts: float, crop: np.ndarray, box) -> np.ndarray:
        """Кадр из очереди разбора: пришёл ts назад, crop — зона анализа этого кадра."""
        now = time.time()
        self.replay_lag = now - ts
        self.analyzing = True
        self._count_analysis(now, True)
        live = self._live
        if box is not None and live is not None and live.shape[0] >= box[3] and live.shape[1] >= box[2]:
            frame = live.copy()  # для показа: прямой эфир, а в зоне — разбираемый кадр
            frame[box[1]:box[3], box[0]:box[2]] = crop
        else:
            frame, box = crop, None
        return self._analyze(frame, crop, box, ts)

    def _analyze(self, frame: np.ndarray, region: np.ndarray, box, ts: float) -> np.ndarray:
        """ts — когда кадр снят (для трекера и голосования), отметки «в кадре» — по текущему времени."""
        now = time.time()
        started = now
        faces = self.analyzer.analyze(region, quality=self._quality())
        if box is not None:  # координаты из зоны — обратно в координаты всего кадра
            offset = np.array([box[0], box[1]], np.float32)
            for f in faces:
                f.bbox = f.bbox + np.tile(offset, 2)
                f.kps = f.kps + offset
        if faces:
            self._last_face = now
        tracks, _lost = self.tracker.update([f.bbox for f in faces], ts)

        items, seen = [], {}
        for face, track in zip(faces, tracks):
            if face.embedding is not None:
                self.recognizer.observe(track, face, frame, ts)
            items.append(self._label(face, track))
            self._keep_photo(track, face, frame)
            ident = track.identity
            if ident is not None and ident.state in ("known", "unknown"):
                seen[ident.person_id if ident.person_id is not None else UNNAMED] = ident

        with self._present_lock:
            for pid, ident in seen.items():
                # Имя — из базы, а не из трека: переименование (unknown_3 → «Петя») видно сразу.
                person = self.recognizer.db.get_by_id(pid) if pid != UNNAMED else None
                entry = self._present.setdefault(pid, {"person_id": pid, "first_seen": now})
                entry.update(
                    name=person.name if person else (ident.name or "Неизвестный"),
                    is_unknown=person.is_unknown if person else ident.state == "unknown",
                    similarity=round(float(ident.similarity), 3),
                    last_seen=now,
                )
            for track in tracks:
                ident = track.identity
                resolved = ident is not None and ident.state in ("known", "unknown")
                if not resolved and track.hits < PENDING_MIN_HITS:  # мелькнуло на одном кадре — не считаем
                    continue
                pid = (ident.person_id if ident.person_id is not None else UNNAMED) if resolved else None
                # Время кадра (при разборе записи оно отстаёт от текущего), «seen» — когда записано.
                self._tracks_log[track.id] = {"track": track.id, "first_seen": track.born or ts,
                                              "last_seen": ts, "person_id": pid, "seen": now,
                                              "photo": self._track_photos.get(track.id)}
        self.analyze_ms = (time.time() - started) * 1000
        self._update_burst(tracks, ts)
        with self._frame_cond:
            self._frame, self._items, self._n_faces = frame, items, len(faces)
            self.seq += 1
            self._frame_cond.notify_all()
        return self.view

    def _keep_photo(self, track, face, frame: np.ndarray) -> None:
        """Запомнить лучший кадр лица трека — даже если лицо не годится для сравнения (размыто, мелко,
        в повороте): в истории визитов будет видно, кто это был, и его можно сохранить в базу."""
        if face.crop is None:
            return
        best = self._track_photos.get(track.id)
        if best is not None and face.quality < best["q"] * VISIT_PHOTO_BETTER:
            return
        img = expand_crop(frame, face.bbox)
        if img.size == 0:
            return
        side = max(img.shape[:2])
        if side > VISIT_PHOTO_SIDE:
            k = VISIT_PHOTO_SIDE / side
            img = cv2.resize(img, (max(1, int(img.shape[1] * k)), max(1, int(img.shape[0] * k))),
                             interpolation=cv2.INTER_AREA)
        self._photo_seq += 1
        with self._present_lock:
            self._track_photos[track.id] = {"q": float(face.quality), "img": img, "crop": face.crop.copy(),
                                            "usable": bool(face.usable), "reason": face.reason,
                                            "seq": self._photo_seq}

    def _label(self, face, track) -> dict:
        """Как у движка, но у лица «определяю…» под рамкой — почему: на кого похоже и сколько совпадений."""
        item = super()._label(face, track)
        ident = track.identity
        if not face.usable or ident is None or ident.state != "pending" or ident.best_match is None:
            return item
        r = self._cfg["recognition"]
        pid, sim = ident.agg_match or ident.best_match  # «усреднённое лицо», если уже есть
        need = int(r["confirm_frames"])
        if ident.rival is not None:
            a, b = self.recognizer.db.get_by_id(pid), self.recognizer.db.get_by_id(ident.rival[0])
            item["sub"] = (f"похож на двоих: {a.name if a else '?'} {sim:.2f} / "
                           f"{b.name if b else '?'} {ident.rival[1]:.2f}")
        elif sim >= r["known_threshold"]:
            got = sum(1 for v, _ in ident.votes if v == pid)
            person = self.recognizer.db.get_by_id(pid)
            who = person.name if person else "?"
            item["sub"] = f"{who} {sim:.2f}, совпадений {got} из {need}"
        elif sim < r["unknown_threshold"]:
            got = sum(1 for v, _ in ident.votes if v == -1)
            item["sub"] = f"не похож ни на кого {sim:.2f}, {got} из {need}"
        else:
            person = self.recognizer.db.get_by_id(pid)
            who = person.name if person else "?"
            item["sub"] = (f"не уверен: {who} {sim:.2f} "
                           f"(нужно ≥{r['known_threshold']:.2f} или <{r['unknown_threshold']:.2f})")
        return item

    def _fps_text(self) -> str:
        """Камера — сколько кадров приходит (0 или «нет кадров» — камера зависла).
        Анализ — сколько кадров успевают пройти через нейросети (меньше настройки — не хватает процессора)."""
        age = time.time() - self._frame_ts
        if age > 3:
            return f"нет новых кадров {age:.0f} с"
        return f"камера {self.camera.fps:.1f} к/с, анализ {self.analyze_fps:.1f} к/с"

    def zone_preview(self, zone) -> np.ndarray:
        """Последний кадр без разметки лиц — с сеткой и зоной (для настройки зоны в Home Assistant)."""
        with self._frame_cond:
            frame = self._frame
        if frame is None or not self.camera.connected:
            return self.view
        return draw_zone_grid(frame, zone)

    def _update_burst(self, tracks: list, now: float) -> None:
        """Пока есть неопознанное лицо — разбирать запись (не дольше BURST_MAX_SECONDS на лицо). Лицо, которое
        на одном-двух кадрах не нашлось (размыто), ещё «живо» в трекере — разбор не прерывается.
        Когда все лица определены (знакомый или незнакомец) или пропали — прямой эфир с частотой process_fps."""
        alive = {t.id for t in self.tracker.tracks}
        self._burst_start = {tid: ts for tid, ts in self._burst_start.items() if tid in alive}
        burst = False
        for t in self.tracker.tracks:
            if t.identity is None or t.identity.state == "pending":
                started = self._burst_start.setdefault(t.id, now)
                burst = burst or now - started < BURST_MAX_SECONDS
        self._set_burst(burst)

    def _set_burst(self, on: bool) -> None:
        """Есть лицо «определяю…» — разбирать запись (все кадры по порядку), нет — прямой эфир."""
        self.burst = on
        self._set_recording(on)

    def present(self, timeout: float) -> list[dict]:
        """Кто был в кадре за последние timeout секунд."""
        cutoff = time.time() - timeout
        with self._present_lock:
            for pid in [pid for pid, p in self._present.items() if p["last_seen"] < cutoff]:
                del self._present[pid]
            return [dict(p) for p in self._present.values()]

    def track_log(self, timeout: float) -> list[dict]:
        """Лица за последние timeout секунд, включая ещё не опознанные (для журнала визитов)."""
        cutoff = time.time() - timeout
        with self._present_lock:
            for tid in [tid for tid, t in self._tracks_log.items() if t["seen"] < cutoff]:
                del self._tracks_log[tid]
            alive = {t.id for t in self.tracker.tracks} | set(self._tracks_log)
            for tid in [tid for tid in self._track_photos if tid not in alive]:
                del self._track_photos[tid]
            return [{k: v for k, v in t.items() if k != "seen"} for t in self._tracks_log.values()]

    def wait_frame(self, after_seq: int, timeout: float) -> int:
        with self._frame_cond:
            self._frame_cond.wait_for(lambda: self.seq > after_seq or self._stop_event.is_set(), timeout)
            return self.seq

    def render(self) -> np.ndarray:
        """Кадр с рамками и именами (или заглушка, если сигнала нет)."""
        with self._frame_cond:
            frame, items, n = self._frame, self._items, self._n_faces
        if frame is None or not self.camera.connected:
            return self.view
        replay = f" | разбор записи −{self.replay_lag:.1f} с" if self.burst else ""
        state = (f"анализ {self.analyze_ms:.0f} мс | лиц: {n}{replay}" if self.analyzing
                 else "ожидание движения")
        night = " | ночь (ИК)" if self.night else ""
        header = f"{self.camera.cam_name} | {self.analyzer.device} | {state}{night} | {self._fps_text()}"
        box = self._zone_box(frame)
        if box is not None:  # зона анализа — жёлтая рамка, всё вне её затемнено
            shade = (frame * 0.45).astype(np.uint8)
            shade[box[1]:box[3], box[0]:box[2]] = frame[box[1]:box[3], box[0]:box[2]]
            cv2.rectangle(shade, (box[0], box[1]), (box[2] - 1, box[3] - 1), (0, 220, 255),
                          max(1, frame.shape[1] // 640))
            frame = shade
        return annotate(frame, items, header)


def _source_part(spec: dict) -> dict:
    return {k: v for k, v in spec.items() if k != "zone"}


def _zone_text(zone) -> str:
    if not zone:
        return "весь кадр"
    x1, y1, x2, y2 = (round(v * 100) for v in zone)
    return f"{x1}–{x2} % по ширине, {y1}–{y2} % по высоте"


def draw_zone_grid(frame: np.ndarray, zone) -> np.ndarray:
    """Кадр для настройки зоны: сетка через 10 % с подписями и предлагаемая зона (жёлтая рамка)."""
    out = frame.copy()
    h, w = out.shape[:2]
    if zone:
        x1, y1, x2, y2 = int(zone[0] * w), int(zone[1] * h), int(zone[2] * w), int(zone[3] * h)
        shade = (out * 0.45).astype(np.uint8)
        shade[y1:y2, x1:x2] = out[y1:y2, x1:x2]
        out = shade
    scale = max(0.4, w / 1600)
    for i in range(1, 10):
        x, y = w * i // 10, h * i // 10
        cv2.line(out, (x, 0), (x, h), (255, 255, 255), 1)
        cv2.line(out, (0, y), (w, y), (255, 255, 255), 1)
        for text, org in ((str(i * 10), (x + 3, int(18 * scale) + 4)), (str(i * 10), (3, y - 4))):
            cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(out, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, (255, 255, 255), 1, cv2.LINE_AA)
    if zone:
        cv2.rectangle(out, (x1, y1), (max(x1, x2 - 1), max(y1, y2 - 1)), (0, 220, 255), max(2, w // 400))
    return out


@dataclass
class Stream:
    id: str
    spec: dict
    source: Camera | PushSource
    pipeline: StreamPipeline

    def status(self) -> dict:
        return {
            "kind": self.spec["kind"],
            "connected": bool(self.source.connected),
            "camera_fps": round(float(self.source.fps), 1),
            "analysis_fps": round(float(self.pipeline.analyze_fps), 1),
            "frame_ms": round(float(self.pipeline.analyze_ms)),
            "analyzing": bool(self.pipeline.analyzing),
            "night": bool(self.pipeline.night),
            "zone": list(self.pipeline.zone) if self.pipeline.zone else None,
        }


# Пороги, которые можно менять со страницы Face Engine: (раздел cfg, ключ) → (тип, мин, макс).
THRESHOLDS = {
    "known_threshold": ("recognition", float, 0.25, 0.80),    # сходство, с которого «это он»
    "unknown_threshold": ("recognition", float, 0.05, 0.60),  # ниже — точно не из базы (незнакомец)
    "confirm_frames": ("recognition", int, 1, 7),             # сколько совпадений из последних 7 кадров нужно
    "margin": ("recognition", float, 0.0, 0.2),               # отрыв от второго похожего знакомого
    "min_face_size": ("quality", int, 20, 200),               # лицо мельче (px) не сравнивается
    "min_blur": ("quality", float, 0, 200),                   # резкость ниже — «размыто», не сравнивается
    "max_yaw": ("quality", int, 15, 90),                      # поворот головы больше — не сравнивается
}


class FaceService:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        cfg["display"]["show_window"] = False
        self.analyzer = FaceAnalyzer(cfg["models"], cfg["quality"])
        self.db = FaceDatabase(cfg["storage"]["dir"])
        self.events = EventBus(cooldown=float(cfg["events"]["cooldown"]))
        self.events.subscribe(console_handler)
        if cfg["events"].get("log_file"):
            self.events.subscribe(jsonl_handler(cfg["events"]["log_file"]))
        self.streams: dict[str, Stream] = {}
        self._lock = threading.RLock()
        self._data_version = self._db_version()
        self.visits = VisitLog(self.db)
        self._settings_file = Path(cfg["storage"]["dir"]) / "settings.json"
        saved = self._load_settings()
        cfg.setdefault("motion", {"only": True})
        if "remember_unknowns" in saved:
            cfg["unknowns"]["enabled"] = bool(saved["remember_unknowns"])
        if "motion_only" in saved:
            cfg["motion"]["only"] = bool(saved["motion_only"])
        # Значения из настроек дополнения — «по умолчанию» для кнопки сброса на странице.
        self._threshold_defaults = {k: cfg[sec][k] for k, (sec, *_rest) in THRESHOLDS.items()}
        try:
            self._apply_thresholds(saved.get("thresholds") or {})
        except ValueError as e:
            logger.warning("Сохранённые пороги не применены: %s", e)
        purged = self.db.purge_unknowns(cfg["unknowns"]["keep_days"])
        if purged:
            logger.info("Удалены старые незнакомцы: %s", ", ".join(purged))

    # ---------- переключатели (меняются из Home Assistant и переживают перезапуск) ----------

    def _load_settings(self) -> dict:
        try:
            return json.loads(self._settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def thresholds(self) -> dict:
        return {k: self.cfg[sec][k] for k, (sec, *_rest) in THRESHOLDS.items()}

    def _apply_thresholds(self, changes: dict) -> None:
        """Проверить и применить пороги. cfg — общий словарь всех камер: действуют сразу, без перезапуска."""
        new = self.thresholds()
        for key, value in changes.items():
            if key not in THRESHOLDS:
                raise ValueError(f"Неизвестный порог: {key}")
            _sec, kind, lo, hi = THRESHOLDS[key]
            try:
                value = kind(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key}: нужно число") from None
            if not lo <= value <= hi:
                raise ValueError(f"{key}: от {lo} до {hi}")
            new[key] = value
        if new["unknown_threshold"] >= new["known_threshold"]:
            raise ValueError("Порог «незнакомец» должен быть ниже порога «это он»")
        for key, value in new.items():
            self.cfg[THRESHOLDS[key][0]][key] = value

    def settings(self) -> dict:
        return {"remember_unknowns": bool(self.cfg["unknowns"]["enabled"]),
                "motion_only": bool(self.cfg["motion"]["only"]),
                "thresholds": self.thresholds(),
                "threshold_defaults": dict(self._threshold_defaults)}

    def _save_settings(self) -> None:
        saved = {"remember_unknowns": bool(self.cfg["unknowns"]["enabled"]),
                 "motion_only": bool(self.cfg["motion"]["only"])}
        changed = {k: v for k, v in self.thresholds().items() if v != self._threshold_defaults[k]}
        if changed:  # только изменённые: остальные берутся из настроек дополнения
            saved["thresholds"] = changed
        self._settings_file.write_text(json.dumps(saved), encoding="utf-8")

    def update_settings(self, changes: dict) -> dict:
        for key in ("remember_unknowns", "motion_only"):
            if key in changes and not isinstance(changes[key], bool):
                raise ValueError(f"{key} должен быть true или false")
        if "thresholds" in changes:
            wanted = changes["thresholds"]
            if wanted == "default":  # сброс к значениям из настроек дополнения
                wanted = dict(self._threshold_defaults)
            if not isinstance(wanted, dict):
                raise ValueError("thresholds: нужен словарь порогов")
            self._apply_thresholds(wanted)
            logger.info("Пороги: %s", ", ".join(f"{k}={v}" for k, v in self.thresholds().items()))
        # cfg — общий словарь всех камер, изменения действуют сразу.
        if "remember_unknowns" in changes:
            self.cfg["unknowns"]["enabled"] = changes["remember_unknowns"]
            logger.info("Запоминание незнакомцев %s", "включено" if changes["remember_unknowns"] else "выключено")
        if "motion_only" in changes:
            self.cfg["motion"]["only"] = changes["motion_only"]
            logger.info("Анализ %s", "только при движении" if changes["motion_only"] else "каждого кадра")
        self._save_settings()
        return self.settings()

    # ---------- база ----------

    def persons(self, with_photo: bool = True) -> list[dict]:
        """Люди из базы. with_photo=False — без обращения к диску (для частой проверки изменений)."""
        out = []
        for p in self.db.list_persons():
            item = {"id": p.id, "name": p.name, "is_unknown": p.is_unknown,
                    "embeddings": p.n_embeddings, "last_seen": p.last_seen}
            if with_photo:
                photo = self.photo_path(p.id)
                item["photo_ts"] = photo.stat().st_mtime if photo else None
            out.append(item)
        return out

    def persons_sheet(self) -> bytes:
        """Одна картинка с фото всех людей и подписями — чтобы в Home Assistant было видно, кто есть кто."""
        people = sorted(self.persons(with_photo=False), key=person_order)[:SHEET_MAX]
        cols = max(1, min(SHEET_COLUMNS, len(people)))
        rows = max(1, -(-len(people) // cols))
        label_h = 26
        sheet = Image.new("RGB", (cols * SHEET_TILE, rows * (SHEET_TILE + label_h)), (32, 32, 32))
        draw = ImageDraw.Draw(sheet)
        font = _font(15)
        for i, p in enumerate(people):
            x, y = (i % cols) * SHEET_TILE, (i // cols) * (SHEET_TILE + label_h)
            path = self.photo_path(p["id"])
            img = imread(path) if path else None
            if img is not None:
                h, w = img.shape[:2]
                side = min(h, w)  # квадрат из середины, чтобы лицо не сплющивалось
                img = img[(h - side) // 2:(h - side) // 2 + side, (w - side) // 2:(w - side) // 2 + side]
                img = cv2.resize(img, (SHEET_TILE - 4, SHEET_TILE - 4), interpolation=cv2.INTER_AREA)
                sheet.paste(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), (x + 2, y + 2))
            else:
                draw.text((x + 40, y + SHEET_TILE // 2 - 8), "нет фото", font=font, fill=(150, 150, 150))
            name = p["name"]
            while draw.textlength(name, font=font) > SHEET_TILE - 8 and len(name) > 3:
                name = name[:-2] + "…"
            color = (255, 170, 60) if p["is_unknown"] else (120, 220, 100)
            draw.text((x + 4, y + SHEET_TILE + 3), name, font=font, fill=color)
        ok, buf = cv2.imencode(".jpg", cv2.cvtColor(np.asarray(sheet), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes()

    def photo_path(self, person_id: int) -> Path | None:
        """Фото для показа: лучший кадр незнакомца, иначе первое фото из добавленных, иначе последний ракурс."""
        d = self.db.faces_dir / str(person_id)
        if not d.is_dir():
            return None
        snapshot = d / "snapshot.jpg"
        if snapshot.is_file():
            return snapshot
        for pattern, newest in (("enroll_*.jpg", False), ("auto_*.jpg", True)):
            files = sorted(d.glob(pattern), reverse=newest)
            if files:
                return files[0]
        return None

    def _db_version(self) -> int:
        # data_version меняется, когда в базу пишет другое соединение (например, CLI enroll / rename).
        with self.db._lock:
            return self.db._conn.execute("PRAGMA data_version").fetchone()[0]

    def sync_db(self) -> bool:
        """Перечитать базу, если её изменили снаружи (команды face_engine). True — если изменилась."""
        version = self._db_version()
        if version == self._data_version:
            return False
        self._data_version = version
        with self.db._lock:
            self.db._reload()
        logger.info("База изменена извне — перечитана: %s", self.db.stats())
        return True

    def purge(self) -> None:
        self.db.purge_unknowns(self.cfg["unknowns"]["keep_days"])
        self.visits.purge()

    def _person_dict(self, person) -> dict:
        return {"id": person.id, "name": person.name, "is_unknown": person.is_unknown,
                "embeddings": person.n_embeddings, "last_seen": person.last_seen}

    def enroll(self, name: str, images: list[bytes]) -> dict:
        """Добавить человека (или новые фото существующему) по снимкам. На каждом снимке берётся самое крупное лицо.
        Если лицо совпадает с незнакомцем unknown_N — он переименовывается, чтобы не было двух записей."""
        name = name.strip()
        if not name:
            raise ValueError("Имя не может быть пустым")
        samples, skipped, duplicates = [], [], 0
        for i, data in enumerate(images, 1):
            img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                skipped.append(f"снимок {i}: не изображение")
                continue
            faces = self.analyzer.analyze(img, only_usable=False)
            if not faces:
                skipped.append(f"снимок {i}: лицо не найдено")
                continue
            face = max(faces, key=lambda f: f.width)
            if not face.usable:
                skipped.append(f"снимок {i}: {face.reason}")
                continue
            if any(float(face.embedding @ s[0]) >= 0.97 for s in samples):
                duplicates += 1
                continue
            samples.append((face.embedding, face.quality, face.crop))
        if duplicates:
            skipped.append(f"одинаковых снимков: {duplicates} (поворачивайте голову, чтобы ракурсы были разными)")
        if not samples:
            raise ValueError("Ни на одном снимке нет подходящего лица (" + "; ".join(skipped) + ")")
        return self._store_samples(name, samples, skipped)

    def _store_samples(self, name: str, samples: list, skipped: list[str], source: str = "enroll") -> dict:
        """Сохранить лица (эмбеддинг, качество, выровненное лицо) под именем name. Если это незнакомец
        unknown_N — он переименовывается; если лицо уже есть у другого знакомого — ошибка."""
        mean = np.mean([s[0] for s in samples], axis=0)
        mean /= np.linalg.norm(mean)
        existing = self.db.get(name)
        match = self.db.search(mean, top_k=1)
        person, merged_from = existing, None
        if match and match[0].similarity >= self.cfg["recognition"]["known_threshold"] and (
            existing is None or match[0].person_id != existing.id
        ):
            m = match[0]
            if not m.is_unknown:
                raise ValueError(f"Это лицо уже есть в базе как «{m.name}» (сходство {m.similarity:.2f})")
            person = self.db.merge(m.name, name) if existing else self.db.rename(m.name, name)
            merged_from = m.name
        if person is None:
            person = self.db.add_person(name)
        for emb, quality, crop in samples:
            self.db.add_embedding(person.id, emb, quality, source, crop)
        logger.info("Добавлено фото «%s»: %d, пропущено %d%s", name, len(samples), len(skipped),
                    f" (объединён с {merged_from})" if merged_from else "")
        return {"person": self._person_dict(self.db.get_by_id(person.id)), "added": len(samples),
                "skipped": skipped, "merged_from": merged_from}

    def visit_photo(self, uid: str) -> Path | None:
        return self.visits.photo_path(uid)

    def save_visit_face(self, uid: str, name: str, person_id: int | None = None) -> dict:
        """Сохранить лицо с фото визита в базу под именем name. Лицо берётся как есть, даже если оно
        не прошло фильтр качества: человек сам смотрит на фото и решает. person_id — кто был в визите:
        если это незнакомец unknown_N, он переименовывается (вместе со всеми его ракурсами)."""
        name = name.strip()
        if not name:
            raise ValueError("Имя не может быть пустым")
        crop = self.visits.face_crop(uid)
        if crop is None:
            raise KeyError("Фото этого визита уже удалено")
        if crop.shape[:2] != (self.analyzer.embedder.size, self.analyzer.embedder.size):
            crop = cv2.resize(crop, (self.analyzer.embedder.size, self.analyzer.embedder.size))
        emb = self.analyzer.embedder.embed([crop])[0]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        quality = min(1.0, float(cv2.Laplacian(gray, cv2.CV_64F).var()) / 100.0) * 0.5 + 0.25
        stranger = self.db.get_by_id(person_id) if person_id and person_id > 0 else None
        if stranger is not None and stranger.is_unknown:
            renamed = self.rename(stranger.id, name)
            person = self.db.get_by_id(renamed["id"])
            self.db.add_embedding(person.id, emb, quality, "enroll", crop)
            logger.info("Фото визита: %s → «%s»", stranger.name, name)
            return {"person": self._person_dict(self.db.get_by_id(person.id)), "added": 1, "skipped": [],
                    "merged_from": stranger.name}
        return self._store_samples(name, [(emb, quality, crop)], [])

    def rename(self, person_id: int, new_name: str) -> dict:
        """Переименовать. Если имя уже занято — объединить с тем человеком."""
        person = self.db.get_by_id(person_id)
        if person is None:
            raise KeyError("Человек не найден")
        new_name = new_name.strip()
        if not new_name:
            raise ValueError("Имя не может быть пустым")
        target = self.db.get(new_name)
        if target is not None and target.id != person.id:
            result = self.db.merge(person.name, new_name)
        else:
            result = self.db.rename(person.name, new_name) if new_name != person.name else person
        return self._person_dict(result)

    def delete_unknowns(self) -> int:
        """Удалить всех незнакомцев unknown_N вместе с их фото. Возвращает, сколько удалено."""
        unknowns = [p for p in self.db.list_persons() if p.is_unknown]
        for p in unknowns:
            self.db.delete(p.name)
        logger.info("Удалены все незнакомцы: %d", len(unknowns))
        return len(unknowns)

    def merge_duplicate_unknowns(self) -> list[dict]:
        """Найти незнакомцев, которые на самом деле один человек (unknown_5 и unknown_8 в разном свете),
        и объединить их: более поздний вливается в более раннего. Порог строже, чем для узнавания,
        чтобы не склеить двух разных людей. Возвращает список объединений {"from", "to", "similarity"}."""
        threshold = float(self.cfg["unknowns"].get("merge_threshold", 0.5))
        with self.db._lock:
            unknowns = sorted((p for p in self.db.list_persons() if p.is_unknown), key=lambda p: p.id)
            if len(unknowns) < 2:
                return []
            vecs = {p.id: self.db._matrix[self.db._owner == p.id] for p in unknowns}
        # Для каждой пары — лучшее сходство между их ракурсами; объединяем по цепочке (A~B, B~C → A, B, C).
        parent = {p.id: p.id for p in unknowns}

        def root(pid: int) -> int:
            while parent[pid] != pid:
                parent[pid] = parent[parent[pid]]
                pid = parent[pid]
            return pid

        best: dict[int, float] = {}
        for i, a in enumerate(unknowns):
            for b in unknowns[i + 1:]:
                if not len(vecs[a.id]) or not len(vecs[b.id]):
                    continue
                sim = float((vecs[a.id] @ vecs[b.id].T).max())
                if sim >= threshold:
                    ra, rb = root(a.id), root(b.id)
                    if ra != rb:
                        parent[max(ra, rb)] = min(ra, rb)  # оставляем самого раннего (меньший id)
                    best[b.id] = max(best.get(b.id, 0.0), sim)
        names = {p.id: p.name for p in unknowns}
        merged = []
        for p in unknowns:
            target = root(p.id)
            if target == p.id:
                continue
            self.db.merge(names[p.id], names[target])
            merged.append({"from": names[p.id], "to": names[target], "similarity": round(best.get(p.id, threshold), 3)})
        if merged:
            logger.info("Склеены незнакомцы-дубли: %s",
                        ", ".join(f"{m['from']} → {m['to']} ({m['similarity']:.2f})" for m in merged))
        return merged

    def wake(self, sid: str, seconds: float) -> bool:
        stream = self.get(sid)
        if stream is None:
            return False
        stream.pipeline.wake(seconds)
        return True

    def angles(self, person_id: int) -> dict:
        """Ракурсы человека и есть ли у него отдельное главное фото (лучший кадр незнакомца)."""
        if self.db.get_by_id(person_id) is None:
            raise KeyError("Человек не найден")
        main = self.db.faces_dir / str(person_id) / "snapshot.jpg"
        return {"person_id": person_id, "angles": self.db.list_embeddings(person_id),
                "main_photo": main.is_file()}

    def angle_photo(self, embedding_id: int) -> Path | None:
        return self.db.embedding_image(embedding_id)

    def delete_angle(self, embedding_id: int) -> dict:
        person_id = self.db.delete_embedding(embedding_id)
        return self.angles(person_id)

    def delete_main_photo(self, person_id: int) -> dict:
        """Убрать главное фото (snapshot.jpg). Вместо него будет показываться фото одного из ракурсов."""
        if self.db.get_by_id(person_id) is None:
            raise KeyError("Человек не найден")
        (self.db.faces_dir / str(person_id) / "snapshot.jpg").unlink(missing_ok=True)
        return self.angles(person_id)

    def delete(self, person_id: int) -> None:
        person = self.db.get_by_id(person_id)
        if person is None:
            raise KeyError("Человек не найден")
        self.db.delete(person.name)

    # ---------- камеры и потоки ----------

    def server_cameras(self) -> list[dict]:
        """Камеры из config.yaml движка, у которых задан источник. Адреса не отдаём — в них пароли."""
        out = []
        for c in self.cfg["cameras"]:
            src = parse_source(c.get("source"))
            if src is not None:
                out.append({"name": c["name"], "type": "webcam" if isinstance(src, int) else "stream"})
        return out

    def _validate(self, spec: dict) -> dict:
        sid = str(spec.get("id", ""))
        if not STREAM_ID_RE.match(sid):
            raise ValueError(f"Неверный id потока: {sid!r} (только a-z, 0-9, _)")
        try:
            zone = parse_zone(spec.get("zone"))
        except ValueError as e:
            raise ValueError(f"Поток {sid}: {e}") from None
        out = self._validate_source(sid, spec)
        out["zone"] = zone
        return out

    def _validate_source(self, sid: str, spec: dict) -> dict:
        kind = spec.get("kind")
        if kind == "server":
            name = spec.get("camera")
            if not any(c["name"] == name for c in self.server_cameras()):
                raise ValueError(f"Камеры «{name}» нет в config.yaml (или у неё не задан source)")
            return {"id": sid, "kind": kind, "camera": name}
        if kind == "url":
            url = str(spec.get("url", "")).strip()
            if not url.lower().startswith(URL_SCHEMES):
                raise ValueError(f"Поток {sid}: адрес должен начинаться с rtsp://, rtmp:// или http(s)://")
            return {"id": sid, "kind": kind, "url": url, "rtsp_transport": spec.get("rtsp_transport", "tcp")}
        if kind == "push":
            return {"id": sid, "kind": kind}
        raise ValueError(f"Поток {sid}: неизвестный вид {kind!r} (server, url, push)")

    def _make_source(self, spec: dict):
        if spec["kind"] == "push":
            return PushSource(spec["id"])
        if spec["kind"] == "url":
            return Camera(spec["id"], spec["url"], spec["rtsp_transport"])
        c = next(c for c in self.cfg["cameras"] if c["name"] == spec["camera"])
        return Camera(spec["id"], parse_source(c["source"]), c.get("rtsp_transport", "tcp"), c.get("width"), c.get("height"))

    def set_streams(self, specs: list[dict]) -> tuple[dict[str, dict], list[str]]:
        """Привести набор работающих потоков к присланному: лишние остановить, новые запустить.
        Ошибочные описания пропускаются (возвращаются в списке ошибок), остальные применяются."""
        wanted, errors = {}, []
        for raw in specs:
            try:
                spec = self._validate(raw)
            except ValueError as e:
                errors.append(str(e))
                continue
            wanted[spec["id"]] = spec
        with self._lock:
            for sid in list(self.streams):
                if sid not in wanted or _source_part(self.streams[sid].spec) != _source_part(wanted[sid]):
                    self._stop_stream(sid)
                elif self.streams[sid].spec != wanted[sid]:  # поменялась только зона — без переподключения к камере
                    self.streams[sid].spec = wanted[sid]
                    self.streams[sid].pipeline.zone = wanted[sid]["zone"]
                    logger.info("Поток %s: зона анализа %s", sid, _zone_text(wanted[sid]["zone"]))
            for sid, spec in wanted.items():
                if sid not in self.streams:
                    self._start_stream(spec)
            for e in errors:
                logger.warning("Поток не запущен: %s", e)
            return self.streams_status(), errors

    def _start_stream(self, spec: dict) -> None:
        source = self._make_source(spec)
        pipeline = StreamPipeline(source, self.analyzer, self.db, self.events, self.cfg)
        pipeline.zone = spec["zone"]
        self.streams[spec["id"]] = Stream(spec["id"], spec, source, pipeline)
        source.start()
        pipeline.start()
        where = spec.get("camera") or mask_source(spec.get("url", "кадры от Home Assistant"))
        logger.info("Поток %s запущен: %s, зона анализа %s", spec["id"], where, _zone_text(spec["zone"]))

    def _stop_stream(self, sid: str) -> None:
        stream = self.streams.pop(sid)
        stream.pipeline.stop()
        stream.source.stop()
        stream.pipeline.join(timeout=3)
        logger.info("Поток %s остановлен", sid)

    def stop_all(self) -> None:
        with self._lock:
            for sid in list(self.streams):
                self._stop_stream(sid)
        self.visits.flush()

    def get(self, sid: str) -> Stream | None:
        with self._lock:
            return self.streams.get(sid)

    def streams_status(self) -> dict[str, dict]:
        with self._lock:
            return {sid: s.status() for sid, s in self.streams.items()}

    def presence(self, timeout: float) -> dict[str, list[dict]]:
        with self._lock:
            streams = list(self.streams.values())
        return {s.id: s.pipeline.present(timeout) for s in streams}

    def track_logs(self, timeout: float) -> dict[str, list[dict]]:
        with self._lock:
            streams = list(self.streams.values())
        return {s.id: s.pipeline.track_log(timeout) for s in streams}
