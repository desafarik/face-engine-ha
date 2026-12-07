"""Решение «кто это» для каждого трека: голосование по нескольким кадрам, незнакомцы, дообучение."""

from __future__ import annotations

import logging
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .analyzer import Face
from .database import FaceDatabase
from .events import EventBus, FaceEvent
from .imgio import expand_crop, imwrite
from .tracker import Track

logger = logging.getLogger(__name__)

UNCERTAIN = 0  # сходство между порогами — голос не засчитывается
UNKNOWN = -1  # точно никто из базы
AGG_FRAMES = 5  # «усреднённое лицо» — из стольких лучших кадров трека


@dataclass
class Identity:
    state: str = "pending"  # pending | known | unknown
    person_id: int | None = None
    name: str | None = None
    similarity: float = 0.0
    votes: deque = field(default_factory=lambda: deque(maxlen=7))
    samples: list = field(default_factory=list)  # (quality, embedding, aligned crop) лучших кадров
    best_quality: float = -1.0
    best_snapshot: np.ndarray | None = None
    last_learn: float = 0.0
    last_touch: float = 0.0
    best_match: tuple | None = None  # (id, сходство) самого похожего из базы на последнем кадре — для подписи
    agg_match: tuple | None = None   # то же для «усреднённого лица» по лучшим кадрам трека
    rival: tuple | None = None       # (id, сходство) второго знакомого, слишком близкого к первому
    saved_quality: float = -1.0  # качество кадра, сохранённого как фото незнакомца (snapshot.jpg)
    saved_at: float = 0.0
    frames: int = 0  # сколько кадров трека сравнено с базой


class Recognizer:
    def __init__(self, db: FaceDatabase, events: EventBus, cfg: dict, camera: str):
        self.db = db
        self.events = events
        self.camera = camera
        self.r = cfg["recognition"]
        self.learn = cfg["learning"]
        self.unk = cfg["unknowns"]
        self.ev = cfg["events"]
        self.snap_dir = Path(cfg["storage"]["dir"]) / "snapshots"
        self.night = False  # выставляет конвейер камеры: картинка сейчас чёрно-белая (ИК-подсветка)

    def _identity(self, track: Track) -> Identity:
        if track.identity is None:
            track.identity = Identity(votes=deque(maxlen=int(self.r["window"])))
        return track.identity

    def observe(self, track: Track, face: Face, frame: np.ndarray, now: float | None = None) -> Identity:
        """Учесть кадр с лицом, годным для сравнения (face.embedding задан)."""
        now = now or time.time()
        ident = self._identity(track)
        emb = face.embedding

        if face.quality > ident.best_quality:
            ident.best_quality = face.quality
            ident.best_snapshot = expand_crop(frame, face.bbox)
        self._update_photo(ident, now)
        ident.frames += 1
        ident.samples.append((face.quality, emb, face.crop))
        ident.samples = sorted(ident.samples, key=lambda s: s[0], reverse=True)[:10]

        matches = self.db.search(emb, top_k=2)
        ident.best_match = (matches[0].person_id, matches[0].similarity) if matches else None
        vote, sim = self._classify(matches, ident)
        ident.votes.append((vote, sim))

        self._decide(ident, now)
        if ident.state == "pending":
            self._decide_by_average(ident, now)

        if ident.person_id is not None and vote == ident.person_id:
            ident.similarity = 0.7 * ident.similarity + 0.3 * sim if ident.similarity else sim
            self._maybe_learn(ident, face, sim, now)
            if now - ident.last_touch > 10:
                self.db.touch(ident.person_id)
                ident.last_touch = now
        return ident

    def _classify(self, matches: list, ident: Identity) -> tuple[int, float]:
        """Голос кадра: id человека, UNKNOWN или UNCERTAIN. Если два знакомых почти одинаково похожи
        (разница меньше margin) — не голосовать ни за кого: так не путаются похожие люди."""
        if not matches:
            return UNKNOWN, -1.0
        best, sim = matches[0], matches[0].similarity
        if sim >= self.r["known_threshold"]:
            second = matches[1] if len(matches) > 1 else None
            margin = float(self.r.get("margin", 0.0))
            if (second is not None and not best.is_unknown and not second.is_unknown
                    and sim - second.similarity < margin):
                ident.rival = (second.person_id, second.similarity)
                return UNCERTAIN, sim
            ident.rival = None
            return best.person_id, sim
        ident.rival = None
        return (UNKNOWN if sim < self.r["unknown_threshold"] else UNCERTAIN), sim

    def _decide_by_average(self, ident: Identity, now: float) -> None:
        """Пока голосование по отдельным кадрам не решило — сравнить «усреднённое лицо» лучших кадров
        трека. Шум сжатия и размытие на разных кадрах разный и при усреднении гасится, сходство с
        настоящим человеком обычно выше, чем у отдельного кадра."""
        need = int(self.r["confirm_frames"])
        if len(ident.samples) < max(2, need):
            return
        best = [e for _q, e, _c in ident.samples[:AGG_FRAMES]]
        agg = np.mean(best, axis=0)
        agg = (agg / (np.linalg.norm(agg) + 1e-12)).astype(np.float32)
        matches = self.db.search(agg, top_k=2)
        ident.agg_match = (matches[0].person_id, matches[0].similarity) if matches else None
        vote, sim = self._classify(matches, ident)
        if vote == UNKNOWN:
            self._new_unknown(ident, now)
        elif vote != UNCERTAIN:
            self._assign(ident, vote, [sim])
        elif self._stranger_stalemate(ident, matches):
            self._assign(ident, matches[0].person_id, [sim])
            q, emb, crop = ident.samples[0]  # запомнить новый ракурс (например, ночной), чтобы в следующий раз узнать сразу
            if self.unk["enabled"] and self.db.try_learn(matches[0].person_id, emb, q, self.learn["max_redundancy"],
                                                         self.unk["max_embeddings"], crop):
                logger.info("[%s] %s: добавлен новый ракурс (сходство %.2f)", self.camera, ident.name, sim)

    def _stranger_stalemate(self, ident: Identity, matches: list) -> bool:
        """Лицо уже долго «определяю…», а среднее лицо похоже (между порогами) только на незнакомца —
        обычно это тот же незнакомец при другом свете (днём против ночной ИК-картинки). Новый незнакомец
        был бы дублем, поэтому считаем его тем же. Знакомых так не угадываем: путать их хуже."""
        if ident.frames < int(self.r["window"]) or not matches or not matches[0].is_unknown:
            return False
        if matches[0].similarity < self.r["unknown_threshold"]:
            return False
        second = matches[1] if len(matches) > 1 else None
        margin = float(self.r.get("margin", 0.0))
        return second is None or second.is_unknown or matches[0].similarity - second.similarity >= margin

    def _assign(self, ident: Identity, person_id: int, sims: list[float]) -> None:
        person = self.db.get_by_id(person_id)
        if person is None:  # удалён из базы на лету
            return
        ident.person_id, ident.name = person.id, person.name
        ident.similarity = float(np.mean(sims))
        ident.state = "unknown" if person.is_unknown else "known"
        self._emit("unknown_seen" if person.is_unknown else "recognized", ident)

    def _decide(self, ident: Identity, now: float) -> None:
        counts = Counter(v for v, _ in ident.votes if v != UNCERTAIN)
        if not counts:
            return
        vote, n = counts.most_common(1)[0]
        if n < self.r["confirm_frames"]:
            return

        if vote == UNKNOWN:
            if ident.state == "pending":
                self._new_unknown(ident, now)
            return

        if vote == ident.person_id:
            return
        self._assign(ident, vote, [s for v, s in ident.votes if v == vote])

    def _new_unknown(self, ident: Identity, now: float) -> None:
        ident.state = "unknown"
        if not self.unk["enabled"] or not ident.samples:
            ident.name = "Неизвестный"
            return
        person = self.db.new_unknown()
        # Сохраняем до 3 самых несхожих между собой хороших кадров.
        chosen: list[np.ndarray] = []
        for q, emb, crop in ident.samples:
            if all(float(emb @ c) < 0.85 for c in chosen):
                self.db.add_embedding(person.id, emb, q, "auto", crop if not chosen else None)
                chosen.append(emb)
            if len(chosen) >= 3:
                break
        if ident.best_snapshot is not None:
            imwrite(self.db.faces_dir / str(person.id) / "snapshot.jpg", ident.best_snapshot)
            ident.saved_quality, ident.saved_at = ident.best_quality, now
        ident.person_id, ident.name, ident.similarity = person.id, person.name, 0.0
        self._emit("unknown_new", ident, force=True)

    def _update_photo(self, ident: Identity, now: float) -> None:
        """Незнакомец создаётся по первым кадрам, когда человек ещё далеко. Пока он подходит ближе и кадр
        становится заметно лучше — заменить его фото (не чаще раза в 2 с)."""
        if ident.state != "unknown" or ident.person_id is None or ident.saved_quality < 0:
            return
        if ident.best_quality < ident.saved_quality * 1.15 or now - ident.saved_at < 2.0:
            return
        person = self.db.get_by_id(ident.person_id)
        if person is None or not person.is_unknown:
            return
        if imwrite(self.db.faces_dir / str(person.id) / "snapshot.jpg", ident.best_snapshot):
            ident.saved_quality, ident.saved_at = ident.best_quality, now

    def _maybe_learn(self, ident: Identity, face: Face, sim: float, now: float) -> None:
        if not self.learn["enabled"] or now - ident.last_learn < self.learn["interval"]:
            return
        if sim < self.learn["min_similarity"] or face.quality < self.learn["min_quality"]:
            return
        person = self.db.get_by_id(ident.person_id)
        if person is None:
            return
        if person.is_unknown and not self.unk["enabled"]:  # запоминание выключено — незнакомцев не пополняем
            return
        limit = self.unk["max_embeddings"] if person.is_unknown else self.learn["max_per_person"]
        if self.db.try_learn(person.id, face.embedding, face.quality, self.learn["max_redundancy"], limit, face.crop):
            logger.info("[%s] %s: добавлен новый ракурс (сходство %.2f, поворот %+.0f°)",
                        self.camera, person.name, sim, face.yaw)
        ident.last_learn = now

    def _emit(self, kind: str, ident: Identity, force: bool = False) -> None:
        if not force and not self.events.should_emit(self.camera, ident.person_id):
            return
        snapshot = None
        if self.ev.get("save_snapshots") and ident.best_snapshot is not None:
            ts = datetime.now()
            path = self.snap_dir / ts.strftime("%Y-%m-%d") / f"{ts:%H%M%S}_{self.camera}_p{ident.person_id}.jpg"
            if imwrite(path, ident.best_snapshot):
                snapshot = str(path)
        self.events.emit(
            FaceEvent(kind, self.camera, ident.name, ident.person_id, ident.state == "unknown",
                      round(float(ident.similarity), 3), snapshot, self.night),
            force=force,
        )
