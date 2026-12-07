"""База лиц: SQLite на диске + матрица эмбеддингов в памяти для быстрого поиска.

Люди и временные незнакомцы (unknown_N) хранятся в одной таблице, отличаются флагом.
Фото лежат в <storage>/faces/<person_id>/, поэтому переименование не трогает файлы.
"""

from __future__ import annotations

import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .imgio import imwrite

SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    is_unknown  INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    last_seen   REAL
);
CREATE TABLE IF NOT EXISTS embeddings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id   INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    vector      BLOB NOT NULL,
    quality     REAL NOT NULL DEFAULT 0,
    source      TEXT NOT NULL DEFAULT 'auto',
    image_path  TEXT,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


@dataclass
class Person:
    id: int
    name: str
    is_unknown: bool
    created_at: float
    last_seen: float | None
    n_embeddings: int = 0


@dataclass
class Match:
    person_id: int
    name: str
    is_unknown: bool
    similarity: float


class FaceDatabase:
    def __init__(self, storage_dir: str | Path):
        self.dir = Path(storage_dir)
        self.faces_dir = self.dir / "faces"
        self.faces_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.dir / "faces.db", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        self._persons: dict[int, Person] = {}
        self._matrix = np.zeros((0, 512), np.float32)
        self._owner = np.zeros((0,), np.int64)
        self._reload()

    # ---------- кэш в памяти ----------

    def _reload(self) -> None:
        rows = self._conn.execute(
            "SELECT p.*, COUNT(e.id) AS n FROM persons p LEFT JOIN embeddings e ON e.person_id = p.id GROUP BY p.id"
        ).fetchall()
        self._persons = {
            r["id"]: Person(r["id"], r["name"], bool(r["is_unknown"]), r["created_at"], r["last_seen"], r["n"])
            for r in rows
        }
        emb = self._conn.execute("SELECT person_id, vector FROM embeddings").fetchall()
        if emb:
            self._matrix = np.vstack([np.frombuffer(r["vector"], np.float32) for r in emb])
            self._owner = np.array([r["person_id"] for r in emb], np.int64)
        else:
            self._matrix = np.zeros((0, 512), np.float32)
            self._owner = np.zeros((0,), np.int64)

    # ---------- поиск ----------

    def search(self, vec: np.ndarray, top_k: int = 1) -> list[Match]:
        """Лучшее сходство с каждым человеком (по его самому похожему вектору), по убыванию."""
        with self._lock:
            if len(self._matrix) == 0:
                return []
            sims = self._matrix @ vec.astype(np.float32)
            best: dict[int, float] = {}
            for pid, s in zip(self._owner, sims):
                if s > best.get(int(pid), -2.0):
                    best[int(pid)] = float(s)
            ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)[:top_k]
            return [Match(pid, self._persons[pid].name, self._persons[pid].is_unknown, s) for pid, s in ranked]

    # ---------- люди ----------

    def get(self, name: str) -> Person | None:
        with self._lock:
            return next((p for p in self._persons.values() if p.name == name), None)

    def get_by_id(self, person_id: int) -> Person | None:
        with self._lock:
            return self._persons.get(person_id)

    def list_persons(self, include_unknown: bool = True) -> list[Person]:
        with self._lock:
            people = [p for p in self._persons.values() if include_unknown or not p.is_unknown]
            return sorted(people, key=lambda p: (p.is_unknown, p.name.lower()))

    def add_person(self, name: str, is_unknown: bool = False) -> Person:
        name = name.strip()
        if not name:
            raise ValueError("Имя не может быть пустым")
        with self._lock:
            if self.get(name):
                raise ValueError(f"«{name}» уже есть в базе")
            cur = self._conn.execute(
                "INSERT INTO persons (name, is_unknown, created_at, last_seen) VALUES (?, ?, ?, ?)",
                (name, int(is_unknown), time.time(), time.time()),
            )
            self._conn.commit()
            self._reload()
            return self._persons[cur.lastrowid]

    def new_unknown(self) -> Person:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key = 'unknown_counter'").fetchone()
            n = int(row["value"]) + 1 if row else 1
            while self.get(f"unknown_{n}"):
                n += 1
            self._conn.execute(
                "INSERT INTO meta (key, value) VALUES ('unknown_counter', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (str(n),),
            )
            self._conn.commit()
            return self.add_person(f"unknown_{n}", is_unknown=True)

    def rename(self, old: str, new: str) -> Person:
        new = new.strip()
        with self._lock:
            p = self.get(old)
            if not p:
                raise KeyError(f"«{old}» не найден")
            if self.get(new):
                raise ValueError(f"«{new}» уже есть — используйте merge")
            self._conn.execute("UPDATE persons SET name = ?, is_unknown = 0 WHERE id = ?", (new, p.id))
            self._conn.commit()
            self._reload()
            return self._persons[p.id]

    def merge(self, src: str, dst: str) -> Person:
        """Перенести все векторы и фото src в dst и удалить src."""
        with self._lock:
            a, b = self.get(src), self.get(dst)
            if not a or not b:
                raise KeyError(f"«{src if not a else dst}» не найден")
            src_dir, dst_dir = self.faces_dir / str(a.id), self.faces_dir / str(b.id)
            if src_dir.exists():
                dst_dir.mkdir(parents=True, exist_ok=True)
                for f in src_dir.iterdir():
                    target = dst_dir / f"m{a.id}_{f.name}"
                    shutil.move(str(f), target)
                    self._conn.execute(
                        "UPDATE embeddings SET image_path = ? WHERE image_path = ?", (str(target), str(f))
                    )
                shutil.rmtree(src_dir, ignore_errors=True)
            self._conn.execute("UPDATE embeddings SET person_id = ? WHERE person_id = ?", (b.id, a.id))
            try:  # журнал визитов (его ведёт сервер дополнения) — история переходит к объединённому
                self._conn.execute("UPDATE visits SET person_id = ? WHERE person_id = ?", (b.id, a.id))
            except sqlite3.OperationalError:
                pass
            self._conn.execute("DELETE FROM persons WHERE id = ?", (a.id,))
            self._conn.commit()
            self._reload()
            return self._persons[b.id]

    def delete(self, name: str) -> None:
        with self._lock:
            p = self.get(name)
            if not p:
                raise KeyError(f"«{name}» не найден")
            self._conn.execute("DELETE FROM persons WHERE id = ?", (p.id,))
            self._conn.commit()
            shutil.rmtree(self.faces_dir / str(p.id), ignore_errors=True)
            self._reload()

    def touch(self, person_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE persons SET last_seen = ? WHERE id = ?", (time.time(), person_id))
            self._conn.commit()
            if person_id in self._persons:
                self._persons[person_id].last_seen = time.time()

    def purge_unknowns(self, older_than_days: float) -> list[str]:
        cutoff = time.time() - older_than_days * 86400
        with self._lock:
            old = [p for p in self._persons.values() if p.is_unknown and (p.last_seen or p.created_at) < cutoff]
            for p in old:
                self.delete(p.name)
            return [p.name for p in old]

    # ---------- векторы ----------

    def _save_image(self, person_id: int, image: np.ndarray | None, tag: str) -> str | None:
        if image is None:
            return None
        d = self.faces_dir / str(person_id)
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{tag}_{int(time.time() * 1000)}.jpg"
        imwrite(path, image)
        return str(path)

    def add_embedding(
        self, person_id: int, vec: np.ndarray, quality: float = 0.0, source: str = "auto", image: np.ndarray | None = None
    ) -> None:
        with self._lock:
            image_path = self._save_image(person_id, image, source)
            self._conn.execute(
                "INSERT INTO embeddings (person_id, vector, quality, source, image_path, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (person_id, vec.astype(np.float32).tobytes(), float(quality), source, image_path, time.time()),
            )
            self._conn.commit()
            self._reload()

    def _image_file(self, image_path: str | None) -> Path | None:
        """Файл фото ракурса. В базе путь полный; если папку с данными перенесли — ищем по имени в faces/."""
        if not image_path:
            return None
        path = Path(image_path)
        if path.is_file():
            return path
        moved = self.faces_dir / path.parent.name / path.name
        return moved if moved.is_file() else None

    def list_embeddings(self, person_id: int) -> list[dict]:
        """Ракурсы человека: id, откуда (enroll — добавлено вручную, auto — само), качество, когда, фото."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, source, quality, created_at, image_path FROM embeddings WHERE person_id = ? ORDER BY created_at",
                (person_id,),
            ).fetchall()
        return [{"id": r["id"], "source": r["source"], "quality": round(float(r["quality"]), 3),
                 "created_at": r["created_at"],
                 "has_image": self._image_file(r["image_path"]) is not None} for r in rows]

    def embedding_image(self, embedding_id: int) -> Path | None:
        with self._lock:
            row = self._conn.execute("SELECT image_path FROM embeddings WHERE id = ?", (embedding_id,)).fetchone()
        return self._image_file(row["image_path"]) if row is not None else None

    def delete_embedding(self, embedding_id: int) -> int:
        """Удалить один ракурс (вектор и его фото). Возвращает id человека. Последний ракурс не удаляется:
        без векторов человека нельзя узнать — тогда удаляют человека целиком."""
        with self._lock:
            row = self._conn.execute(
                "SELECT person_id, image_path FROM embeddings WHERE id = ?", (embedding_id,)
            ).fetchone()
            if row is None:
                raise KeyError("Ракурс не найден")
            left = self._conn.execute(
                "SELECT COUNT(*) FROM embeddings WHERE person_id = ?", (row["person_id"],)
            ).fetchone()[0]
            if left <= 1:
                raise ValueError("Это последний ракурс. Чтобы убрать человека, удалите его целиком")
            self._conn.execute("DELETE FROM embeddings WHERE id = ?", (embedding_id,))
            self._conn.commit()
            image = self._image_file(row["image_path"])
            if image is not None:
                image.unlink(missing_ok=True)
            self._reload()
            return int(row["person_id"])

    def try_learn(
        self,
        person_id: int,
        vec: np.ndarray,
        quality: float,
        max_redundancy: float,
        max_count: int,
        image: np.ndarray | None = None,
    ) -> bool:
        """Добавить новый ракурс, если он не дублирует сохранённые. При переполнении
        вытесняет самый избыточный автоматически добавленный вектор (ручные не трогает)."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, vector, source, image_path FROM embeddings WHERE person_id = ?", (person_id,)
            ).fetchall()
            if not rows:
                return False
            mat = np.vstack([np.frombuffer(r["vector"], np.float32) for r in rows])
            if float((mat @ vec).max()) >= max_redundancy:
                return False
            if len(rows) >= max_count:
                auto = [i for i, r in enumerate(rows) if r["source"] == "auto"]
                if not auto:
                    return False
                gram = mat @ mat.T
                np.fill_diagonal(gram, -1)
                victim = max(auto, key=lambda i: gram[i].max())
                self._conn.execute("DELETE FROM embeddings WHERE id = ?", (rows[victim]["id"],))
                if rows[victim]["image_path"]:
                    Path(rows[victim]["image_path"]).unlink(missing_ok=True)
            self.add_embedding(person_id, vec, quality, "auto", image)
            return True

    def stats(self) -> dict:
        with self._lock:
            known = sum(1 for p in self._persons.values() if not p.is_unknown)
            return {
                "persons": known,
                "unknowns": len(self._persons) - known,
                "embeddings": int(len(self._matrix)),
            }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
