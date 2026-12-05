"""События распознавания. Сюда позже подключаются Telegram, MQTT / Home Assistant и т.п."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

logger = logging.getLogger(__name__)


@dataclass
class FaceEvent:
    type: str  # recognized | unknown_new | unknown_seen
    camera: str
    name: str
    person_id: int
    is_unknown: bool
    similarity: float
    snapshot: str | None = None
    night: bool = False  # кадр чёрно-белый (ночью камера на ИК-подсветке)
    timestamp: float = field(default_factory=time.time)


Handler = Callable[[FaceEvent], None]


class EventBus:
    """Рассылает события подписчикам; одно и то же лицо на камере — не чаще раза в cooldown."""

    def __init__(self, cooldown: float = 60.0):
        self.cooldown = cooldown
        self._handlers: list[Handler] = []
        self._last: dict[tuple[str, int], float] = {}
        self._lock = threading.Lock()

    def subscribe(self, handler: Handler) -> None:
        self._handlers.append(handler)

    def should_emit(self, camera: str, person_id: int) -> bool:
        with self._lock:
            return time.time() - self._last.get((camera, person_id), 0.0) >= self.cooldown

    def emit(self, event: FaceEvent, force: bool = False) -> bool:
        key = (event.camera, event.person_id)
        with self._lock:
            if not force and event.timestamp - self._last.get(key, 0.0) < self.cooldown:
                return False
            self._last[key] = event.timestamp
        for h in self._handlers:
            try:
                h(event)
            except Exception:
                logger.exception("Ошибка в обработчике событий %s", getattr(h, "__name__", h))
        return True


def console_handler(event: FaceEvent) -> None:
    labels = {"recognized": "Узнан", "unknown_new": "Новый незнакомец", "unknown_seen": "Снова незнакомец"}
    logger.info(
        "[%s] %s: %s (сходство %.2f)%s",
        event.camera,
        labels.get(event.type, event.type),
        event.name,
        event.similarity,
        f" → {event.snapshot}" if event.snapshot else "",
    )


def jsonl_handler(path: str | Path) -> Handler:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def handle(event: FaceEvent) -> None:
        with lock, open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")

    return handle
