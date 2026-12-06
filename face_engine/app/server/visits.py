"""Журнал появлений («визитов») и статистика для страницы Face Engine.

Визит — непрерывное присутствие человека перед камерой. Если человек пропал из кадра меньше чем
на VISIT_GAP секунд и вернулся, это тот же визит. Визиты хранятся в той же базе faces.db.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

VISIT_GAP = 60.0        # с: отошёл и вернулся быстрее — тот же визит
VISIT_KEEP_DAYS = 180   # старые визиты удаляются
UNNAMED = -1            # незнакомец, когда запоминание незнакомцев выключено

SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id   INTEGER NOT NULL,
    name        TEXT NOT NULL,
    is_unknown  INTEGER NOT NULL,
    camera      TEXT NOT NULL,
    start       REAL NOT NULL,
    end         REAL NOT NULL,
    night       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS visits_start ON visits (start);
CREATE INDEX IF NOT EXISTS visits_person ON visits (person_id);
"""


class VisitLog:
    def __init__(self, db) -> None:
        self.db = db
        with db._lock:
            db._conn.executescript(SCHEMA)
            db._conn.commit()
        self._open: dict[tuple[str, int], dict] = {}  # (камера, человек) → идущий визит

    def update(self, presence: dict[str, list[dict]], nights: dict[str, bool], now: float | None = None) -> None:
        """Вызывается несколько раз в секунду со списком, кто сейчас в кадре на каждой камере."""
        now = now or time.time()
        for sid, items in presence.items():
            for p in items:
                key = (sid, int(p["person_id"]))
                visit = self._open.get(key)
                if visit is None:
                    visit = self._open[key] = {"start": p.get("first_seen", now), "night": nights.get(sid, False)}
                visit.update(last=p.get("last_seen", now), name=p["name"], is_unknown=bool(p["is_unknown"]))
                visit["night"] = visit["night"] or nights.get(sid, False)
        for key in [k for k, v in self._open.items() if now - v["last"] > VISIT_GAP]:
            self._close(key)

    def _close(self, key: tuple[str, int]) -> None:
        v = self._open.pop(key)
        try:
            with self.db._lock:
                self.db._conn.execute(
                    "INSERT INTO visits (person_id, name, is_unknown, camera, start, end, night) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (key[1], v["name"], int(v["is_unknown"]), key[0], v["start"], v["last"], int(v["night"])),
                )
                self.db._conn.commit()
        except sqlite3.Error:
            logger.exception("Не удалось записать визит")

    def flush(self) -> None:
        """Закрыть все идущие визиты (при остановке дополнения)."""
        for key in list(self._open):
            self._close(key)

    def purge(self) -> None:
        with self.db._lock:
            self.db._conn.execute("DELETE FROM visits WHERE start < ?", (time.time() - VISIT_KEEP_DAYS * 86400,))
            self.db._conn.commit()

    # ---------- статистика ----------

    def _rows(self, since: float) -> list[dict]:
        with self.db._lock:
            rows = self.db._conn.execute(
                "SELECT person_id, name, is_unknown, camera, start, end, night FROM visits WHERE end >= ? ORDER BY start",
                (since,),
            ).fetchall()
        visits = [dict(r) for r in rows]
        for (sid, pid), v in self._open.items():  # идущие сейчас визиты тоже считаем
            visits.append({"person_id": pid, "name": v["name"], "is_unknown": v["is_unknown"], "camera": sid,
                           "start": v["start"], "end": v["last"], "night": v["night"], "ongoing": True})
        # Имя — текущее из базы: unknown_3, которого потом назвали «Петя», в статистике тоже «Петя».
        for v in visits:
            person = self.db.get_by_id(v["person_id"]) if v["person_id"] != UNNAMED else None
            if person is not None:
                v["name"], v["is_unknown"] = person.name, person.is_unknown
            v["is_unknown"] = bool(v["is_unknown"])
            v["night"] = bool(v["night"])
        return [v for v in visits if v["start"] >= since]

    def stats(self, days: int, person_id: int | None = None) -> dict:
        """days=1 — сегодня с полуночи, иначе последние days дней (включая сегодня). Время — местное."""
        now = time.time()
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        start_day = midnight - timedelta(days=max(1, days) - 1)
        visits = self._rows(start_day.timestamp())
        if person_id is not None:
            visits = [v for v in visits if v["person_id"] == person_id]

        by_hour = [0] * 24                      # визитов по часу суток
        hour_people: list[set] = [set() for _ in range(24)]
        day_keys = [(start_day + timedelta(days=i)).date() for i in range(max(1, days))]
        by_day = {d: {"visits": 0, "people": set()} for d in day_keys}
        people: dict[int | str, dict] = {}
        for i, v in enumerate(visits):
            ts = datetime.fromtimestamp(v["start"])
            who = v["person_id"] if v["person_id"] != UNNAMED else f"anon{i}"  # безымянных не различить
            by_hour[ts.hour] += 1
            hour_people[ts.hour].add(who)
            if ts.date() in by_day:
                by_day[ts.date()]["visits"] += 1
                by_day[ts.date()]["people"].add(who)
            if v["person_id"] == UNNAMED:
                continue
            p = people.setdefault(v["person_id"], {
                "person_id": v["person_id"], "name": v["name"], "is_unknown": v["is_unknown"],
                "visits": 0, "seconds": 0.0, "first": v["start"], "last": v["start"],
                "hours": [0] * 24, "cameras": Counter(), "night": 0,
            })
            p["visits"] += 1
            p["seconds"] += max(0.0, v["end"] - v["start"])
            p["last"] = max(p["last"], v["start"])
            p["hours"][ts.hour] += 1
            p["cameras"][v["camera"]] += 1
            p["night"] += int(v["night"])

        persons = []
        for p in people.values():
            p["avg_seconds"] = round(p["seconds"] / p["visits"], 1)
            p["seconds"] = round(p["seconds"])
            p["peak_hour"] = max(range(24), key=lambda h: p["hours"][h])
            p["cameras"] = dict(p["cameras"])
            persons.append(p)
        persons.sort(key=lambda p: (-p["visits"], p["name"].lower()))

        unique = {v["person_id"] if v["person_id"] != UNNAMED else f"anon{i}" for i, v in enumerate(visits)}
        known = {v["person_id"] for v in visits if not v["is_unknown"] and v["person_id"] != UNNAMED}
        recent = sorted(visits, key=lambda v: v["start"], reverse=True)[:50]
        return {
            "days": days,
            "since": start_day.timestamp(),
            "now": now,
            "totals": {
                "visits": len(visits),
                "people": len(unique),
                "known": len(known),
                "strangers": len(unique) - len(known),
                "night_visits": sum(1 for v in visits if v["night"]),
            },
            "by_hour": [{"hour": h, "visits": by_hour[h], "people": len(hour_people[h])} for h in range(24)],
            "by_day": [{"date": d.isoformat(), "visits": by_day[d]["visits"], "people": len(by_day[d]["people"])}
                       for d in day_keys],
            "persons": persons,
            "recent": [{k: v[k] for k in ("person_id", "name", "is_unknown", "camera", "start", "end", "night")}
                       | {"ongoing": bool(v.get("ongoing"))} for v in recent],
        }
