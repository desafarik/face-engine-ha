"""Простой трекер по пересечению рамок (IoU) с запасным сопоставлением по расстоянию центров."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

import numpy as np

_ids = itertools.count(1)


@dataclass
class Track:
    bbox: np.ndarray
    last_seen: float
    id: int = field(default_factory=lambda: next(_ids))
    hits: int = 1
    born: float = 0.0  # когда лицо впервые появилось
    identity: Any = None  # состояние распознавания (recognizer.Identity)


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _center_score(a: np.ndarray, b: np.ndarray, reach: float = 1.0) -> float:
    """1 — центры совпадают, 0 — разнесены на reach ширин лица и больше."""
    ca = np.array([(a[0] + a[2]) / 2, (a[1] + a[3]) / 2])
    cb = np.array([(b[0] + b[2]) / 2, (b[1] + b[3]) / 2])
    w = max(a[2] - a[0], b[2] - b[0], 1.0)
    return max(0.0, 1.0 - float(np.linalg.norm(ca - cb)) / (w * reach))


class Tracker:
    def __init__(self, max_age: float = 1.5, iou_threshold: float = 0.3, reach: float = 1.0):
        self.max_age = max_age
        self.iou_threshold = iou_threshold
        self.reach = reach  # на сколько ширин лица человек мог сдвинуться между кадрами
        self.tracks: list[Track] = []

    def update(self, boxes: list[np.ndarray], now: float) -> tuple[list[Track], list[Track]]:
        """Сопоставить рамки трекам. Возвращает (трек для каждой рамки по порядку, удалённые треки)."""
        lost = [t for t in self.tracks if now - t.last_seen > self.max_age]
        self.tracks = [t for t in self.tracks if now - t.last_seen <= self.max_age]

        pairs = []
        for ti, t in enumerate(self.tracks):
            for bi, b in enumerate(boxes):
                iou = _iou(t.bbox, b)
                score = iou if iou >= self.iou_threshold else 0.5 * _center_score(t.bbox, b, self.reach)
                if score > 0.15:
                    pairs.append((score, ti, bi))
        pairs.sort(reverse=True)

        assigned: dict[int, Track] = {}
        used_tracks: set[int] = set()
        for _, ti, bi in pairs:
            if ti in used_tracks or bi in assigned:
                continue
            t = self.tracks[ti]
            t.bbox, t.last_seen, t.hits = boxes[bi], now, t.hits + 1
            assigned[bi] = t
            used_tracks.add(ti)

        result = []
        for bi, b in enumerate(boxes):
            if bi not in assigned:
                t = Track(bbox=b, last_seen=now, born=now)
                self.tracks.append(t)
                assigned[bi] = t
            result.append(assigned[bi])
        return result, lost
