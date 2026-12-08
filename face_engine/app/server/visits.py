"""Журнал появлений («визитов») и статистика для страницы Face Engine.

Визит — непрерывное присутствие человека перед камерой. Если человек пропал из кадра меньше чем
на VISIT_GAP секунд и вернулся, это тот же визит. Визиты хранятся в той же базе faces.db.

Лицо с надписью «определяю…» тоже считается. Если потом его опознали — это тот же визит этого человека,
а не ещё один. Если так и не опознали — визит записывается как «Не опознан». Несколько не опознанных
лиц подряд на одной камере (не одновременно, с разрывом до 20 с) — один визит. Не опознанное лицо,
мелькнувшее сразу до или сразу после опознанного на той же камере (трекер потерял и снова нашёл
того же человека), отдельным визитом не считается.

У каждого визита есть фото — лучший кадр лица за визит, даже если лицо не годилось для сравнения
(размыто, мелко, в повороте). Фото лежат в <storage>/visit_photos/<uid>.jpg, рядом <uid>_face.jpg —
выровненное лицо 112×112, по нему лицо можно сохранить в базу. Фото хранятся PHOTO_KEEP_DAYS дней.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import threading
import time
import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from face_engine.imgio import imread, imwrite

logger = logging.getLogger(__name__)

VISIT_GAP = 60.0        # с: отошёл и вернулся быстрее — тот же визит
VISIT_KEEP_DAYS = 180   # старые визиты удаляются
UNNAMED = -1            # незнакомец, когда запоминание незнакомцев выключено
PENDING = -2            # лицо так и не опознали («определяю…»)
PENDING_NAME = "Не опознан"
ADJACENT_GAP = 10.0     # с: не опознанное лицо так близко по времени к опознанному — тот же человек
PENDING_MERGE_GAP = 20.0  # с: два не опознанных лица подряд (не одновременно) с таким разрывом — один человек
TRACK_KEEP = 300.0      # с: сколько помнить, какое лицо кем оказалось
PHOTO_KEEP_DAYS = 30    # фото визитов старше — удаляются (сам визит остаётся в статистике)
PHOTO_BETTER = 1.1      # заменять фото визита, только если кадр заметно лучше
_UID = re.compile(r"[0-9a-f]{16}")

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
            cols = {r[1] for r in db._conn.execute("PRAGMA table_info(visits)")}
            if "photo" not in cols:
                db._conn.execute("ALTER TABLE visits ADD COLUMN photo TEXT")
            db._conn.commit()
        self.photo_dir = Path(db.dir) / "visit_photos"
        self.photo_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()  # update — из цикла сервера, stats — из другого потока
        self._open: dict[tuple[str, int], dict] = {}  # (камера, человек) → идущий визит
        self._pending: dict[tuple[str, int], dict] = {}  # (камера, трек) → лицо «определяю…»
        self._resolved: dict[tuple[str, int], dict] = {}  # (камера, трек) → кем оказалось и когда было видно

    def update(self, presence: dict[str, list[dict]], nights: dict[str, bool], now: float | None = None,
               tracks: dict[str, list[dict]] | None = None) -> None:
        """Вызывается несколько раз в секунду: кто сейчас в кадре на каждой камере (presence) и все лица
        с треками, включая ещё не опознанные (tracks: person_id None — «определяю…»)."""
        now = now or time.time()
        with self._lock:
            self._update(presence, nights, now, tracks)

    def _update(self, presence, nights, now, tracks) -> None:
        for sid, items in presence.items():
            for p in items:
                key = (sid, int(p["person_id"]))
                visit = self._open.get(key)
                if visit is None:
                    visit = self._open[key] = {"start": p.get("first_seen", now), "night": nights.get(sid, False)}
                visit.update(last=p.get("last_seen", now), name=p["name"], is_unknown=bool(p["is_unknown"]))
                visit["night"] = visit["night"] or nights.get(sid, False)
        for sid, items in (tracks or {}).items():
            night = nights.get(sid, False)
            for t in items:
                key = (sid, int(t["track"]))
                if t["person_id"] is None:
                    if key in self._resolved:
                        continue
                    v = self._pending.setdefault(key, {"start": t["first_seen"], "night": night})
                    v["last"] = t["last_seen"]
                    v["night"] = v["night"] or night
                    self._offer(v, t.get("photo"))
                    continue
                r = self._resolved.setdefault(key, {"person_id": int(t["person_id"]), "first": t["first_seen"]})
                r["last"] = t["last_seen"]
                own = self._pending.pop(key, None)  # «определяю…» стало именем — это тот же визит
                if own is not None:
                    self._extend(sid, int(t["person_id"]), own)
                visit = self._open.get((sid, int(t["person_id"])))
                if visit is not None:
                    self._offer(visit, t.get("photo"))
        for key in [k for k, v in self._open.items() if now - v["last"] > VISIT_GAP]:
            self._close(key)
        for key in [k for k, v in self._pending.items() if now - v["last"] > VISIT_GAP]:
            self._close_pending(key)
        for key in [k for k, v in self._resolved.items() if now - v["last"] > TRACK_KEEP]:
            del self._resolved[key]

    def _extend(self, sid: str, pid: int, part: dict) -> None:
        """Добавить к визиту человека время, когда его лицо было ещё «определяю…»."""
        visit = self._open.get((sid, pid))
        if visit is None:  # человек ещё не попал в presence — заводим визит сами
            person = self.db.get_by_id(pid) if pid > 0 else None
            visit = self._open[(sid, pid)] = {
                "start": part["start"], "last": part["last"], "night": part["night"],
                "name": person.name if person else "Неизвестный",
                "is_unknown": person.is_unknown if person else True,
            }
        visit["start"] = min(visit["start"], part["start"])
        visit["last"] = max(visit["last"], part["last"])
        visit["night"] = visit["night"] or part["night"]
        self._merge_photo(visit, part)

    # ---------- фото визита ----------

    def photo_path(self, uid: str, face: bool = False) -> Path | None:
        if not _UID.fullmatch(uid or ""):
            return None
        path = self.photo_dir / (f"{uid}_face.jpg" if face else f"{uid}.jpg")
        return path if path.is_file() else None

    def face_crop(self, uid: str) -> np.ndarray | None:
        path = self.photo_path(uid, face=True)
        return imread(path) if path else None

    def _offer(self, visit: dict, photo: dict | None) -> None:
        """Кадр лица трека этого визита: сохранить, если он первый или заметно лучше уже сохранённого."""
        if not photo or visit.get("photo_seq") == photo["seq"]:
            return
        if visit.get("photo") and photo["q"] < visit["photo_q"] * PHOTO_BETTER:
            return
        uid = visit.get("photo") or uuid.uuid4().hex[:16]
        try:
            ok = imwrite(self.photo_dir / f"{uid}.jpg", photo["img"], 90) and \
                imwrite(self.photo_dir / f"{uid}_face.jpg", photo["crop"], 95)
        except OSError:
            logger.exception("Не удалось сохранить фото визита")
            ok = False
        if ok:
            visit.update(photo=uid, photo_q=photo["q"], photo_seq=photo["seq"], photo_usable=photo.get("usable", True))

    def _merge_photo(self, dst: dict, src: dict) -> None:
        """Два куска одного визита: оставить лучшее фото, второе удалить."""
        if not src.get("photo") or src.get("photo") == dst.get("photo"):
            return
        if dst.get("photo") and dst["photo_q"] >= src["photo_q"]:
            self._delete_photo(src["photo"])
            return
        if dst.get("photo"):
            self._delete_photo(dst["photo"])
        for k in ("photo", "photo_q", "photo_seq", "photo_usable"):
            dst[k] = src.get(k)

    def _delete_photo(self, uid: str | None) -> None:
        if not uid:
            return
        for name in (f"{uid}.jpg", f"{uid}_face.jpg"):
            (self.photo_dir / name).unlink(missing_ok=True)

    def _close_pending(self, key: tuple[str, int]) -> None:
        """Лицо так и не опознали. Если рядом по времени на той же камере было опознанное лицо и они не
        были в кадре одновременно — это тот же человек (трекер его потерял), отдельно не считаем."""
        v = self._pending.pop(key)
        # Тот же человек, просто трекер потерял лицо и нашёл снова: присоединить к следующему такому же.
        for (sid, _tid), other in self._pending.items():
            if sid != key[0]:
                continue
            overlap = v["start"] <= other["last"] and other["start"] <= v["last"]
            gap = max(other["start"] - v["last"], v["start"] - other["last"])
            if not overlap and gap <= PENDING_MERGE_GAP:
                other["start"] = min(other["start"], v["start"])
                other["last"] = max(other["last"], v["last"])
                other["night"] = other["night"] or v["night"]
                self._merge_photo(other, v)
                return
        for (sid, _tid), r in self._resolved.items():
            if sid != key[0]:
                continue
            overlap = v["start"] <= r["last"] and r["first"] <= v["last"]
            gap = max(r["first"] - v["last"], v["start"] - r["last"])
            if not overlap and gap <= ADJACENT_GAP:
                visit = self._open.get((sid, r["person_id"]))
                if visit is not None:
                    self._merge_photo(visit, v)
                else:
                    self._delete_photo(v.get("photo"))
                return
        self._write(PENDING, PENDING_NAME, True, key[0], v["start"], v["last"], v["night"], v.get("photo"))

    def _close(self, key: tuple[str, int]) -> None:
        v = self._open.pop(key)
        self._write(key[1], v["name"], v["is_unknown"], key[0], v["start"], v["last"], v["night"], v.get("photo"))

    def _write(self, pid: int, name: str, is_unknown: bool, camera: str, start: float, end: float, night: bool,
               photo: str | None = None) -> None:
        try:
            with self.db._lock:
                self.db._conn.execute(
                    "INSERT INTO visits (person_id, name, is_unknown, camera, start, end, night, photo) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (pid, name, int(is_unknown), camera, start, end, int(night), photo),
                )
                self.db._conn.commit()
        except sqlite3.Error:
            logger.exception("Не удалось записать визит")

    def flush(self) -> None:
        """Закрыть все идущие визиты (при остановке дополнения)."""
        with self._lock:
            for key in list(self._open):
                self._close(key)
            for key in list(self._pending):
                self._close_pending(key)

    def purge(self) -> None:
        """Удалить старые визиты, старые фото визитов и фото, оставшиеся без визита (например, после сбоя)."""
        now = time.time()
        with self.db._lock:
            old = [r[0] for r in self.db._conn.execute(
                "SELECT photo FROM visits WHERE photo IS NOT NULL AND start < ?", (now - PHOTO_KEEP_DAYS * 86400,))]
            self.db._conn.execute("UPDATE visits SET photo = NULL WHERE start < ?", (now - PHOTO_KEEP_DAYS * 86400,))
            self.db._conn.execute("DELETE FROM visits WHERE start < ?", (now - VISIT_KEEP_DAYS * 86400,))
            self.db._conn.commit()
            kept = {r[0] for r in self.db._conn.execute("SELECT photo FROM visits WHERE photo IS NOT NULL")}
        for uid in old:
            self._delete_photo(uid)
        with self._lock:
            kept |= {v.get("photo") for v in (*self._open.values(), *self._pending.values())}
        for f in self.photo_dir.glob("*.jpg"):
            uid = f.stem.removesuffix("_face")
            try:
                if uid not in kept and now - f.stat().st_mtime > 86400:
                    f.unlink()
            except OSError:
                pass

    # ---------- статистика ----------

    def _rows(self, since: float) -> list[dict]:
        with self.db._lock:
            rows = self.db._conn.execute(
                "SELECT person_id, name, is_unknown, camera, start, end, night, photo FROM visits WHERE end >= ? ORDER BY start",
                (since,),
            ).fetchall()
        visits = [dict(r) for r in rows]
        with self._lock:
            for (sid, pid), v in self._open.items():  # идущие сейчас визиты тоже считаем
                visits.append({"person_id": pid, "name": v["name"], "is_unknown": v["is_unknown"], "camera": sid,
                               "start": v["start"], "end": v["last"], "night": v["night"], "ongoing": True,
                               "photo": v.get("photo")})
            for (sid, _tid), v in self._pending.items():
                visits.append({"person_id": PENDING, "name": PENDING_NAME, "is_unknown": True, "camera": sid,
                               "start": v["start"], "end": v["last"], "night": v["night"], "ongoing": True,
                               "photo": v.get("photo")})
        # Имя — текущее из базы: unknown_3, которого потом назвали «Петя», в статистике тоже «Петя».
        for v in visits:
            person = self.db.get_by_id(v["person_id"]) if v["person_id"] > 0 else None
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
            who = v["person_id"] if v["person_id"] > 0 else f"anon{i}"  # безымянных не различить
            by_hour[ts.hour] += 1
            hour_people[ts.hour].add(who)
            if ts.date() in by_day:
                by_day[ts.date()]["visits"] += 1
                by_day[ts.date()]["people"].add(who)
            if v["person_id"] <= 0:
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

        unique = {v["person_id"] if v["person_id"] > 0 else f"anon{i}" for i, v in enumerate(visits)}
        known = {v["person_id"] for v in visits if not v["is_unknown"] and v["person_id"] > 0}
        unidentified = sum(1 for v in visits if v["person_id"] == PENDING)
        recent = sorted(visits, key=lambda v: v["start"], reverse=True)[:50]
        return {
            "days": days,
            "since": start_day.timestamp(),
            "now": now,
            "totals": {
                "visits": len(visits),
                "people": len(unique),
                "known": len(known),
                "strangers": len(unique) - len(known) - unidentified,
                "unidentified": unidentified,
                "night_visits": sum(1 for v in visits if v["night"]),
            },
            "by_hour": [{"hour": h, "visits": by_hour[h], "people": len(hour_people[h])} for h in range(24)],
            "by_day": [{"date": d.isoformat(), "visits": by_day[d]["visits"], "people": len(by_day[d]["people"])}
                       for d in day_keys],
            "persons": persons,
            "recent": [{k: v[k] for k in ("person_id", "name", "is_unknown", "camera", "start", "end", "night")}
                       | {"ongoing": bool(v.get("ongoing")), "pending": v["person_id"] == PENDING,
                          "photo": v.get("photo")} for v in recent],
        }
